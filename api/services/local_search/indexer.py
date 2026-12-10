"""建索引：把手上所有数据灌进一个本地 SQLite（FTS5）。

数据来源（按优先级叠加，同一个 host 以「更厚的那份」为准）：
  1. data/records.json        主池：有 description（虽短）、role、skills
  2. data/seeds.json          种子：有 host、name、industry
  3. data/text/<host>.txt     抓取抽取后的正文（fetch.py 产出，暂时还没有）

产物：data/local_index.db

用法（在 api/ 目录）：
    PYTHONPATH=. .venv/bin/python -m services.local_search.indexer
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable
from urllib.parse import urlparse

from services.local_search.tokenize import to_index_text

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
DB_PATH = DATA_DIR / "local_index.db"
TEXT_DIR = DATA_DIR / "text"

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (
    rowid     INTEGER PRIMARY KEY,
    host      TEXT UNIQUE NOT NULL,
    url       TEXT,
    name      TEXT,
    role      TEXT,
    skills    TEXT,
    industry  TEXT,
    filing    TEXT,        -- personal / company / unknown（备案主体）
    has_agent TEXT,        -- yes / no / unknown（站上有没有 AI 对话入口）
    status    TEXT,        -- unfetched / fetched / profiled / dead
    text      TEXT,        -- 原文（给片段用，不切词）
    summary   TEXT,        -- 档案里的一句话（卡片第一行，和命中片段分开）
    emails    TEXT,        -- 公开邮箱，逗号分隔
    updated_at TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
    tokens,
    tokenize = 'unicode61'
);
"""


def _host(url: str) -> str:
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def _load_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _collect() -> Dict[str, Dict[str, Any]]:
    """把三个数据源合并成 {host: doc}。"""
    docs: Dict[str, Dict[str, Any]] = {}

    # 1) 种子（先铺底：有 host/name/industry）
    for s in (_load_json(DATA_DIR / "seeds.json") or []):
        h = s.get("host") or _host(s.get("url") or "")
        if not h:
            continue
        docs[h] = {
            "host": h,
            "url": s.get("url") or "",
            "name": s.get("name") or "",
            "role": s.get("role") or "",
            "skills": s.get("skills") or "",
            "industry": s.get("industry") or "",
            "filing": "unknown",
            "has_agent": "unknown",
            "status": s.get("status") or "unfetched",
            "text": "",
        }

    # 2) 主池覆盖（description 更有内容）
    for r in (_load_json(DATA_DIR / "records.json") or []):
        h = _host(r.get("url") or "")
        if not h:
            continue
        d = docs.setdefault(h, {
            "host": h, "url": r.get("url") or "", "name": "", "role": "",
            "skills": "", "industry": "", "filing": "unknown",
            "has_agent": "unknown", "status": "unfetched", "text": "",
        })
        d["url"] = d["url"] or (r.get("url") or "")
        d["name"] = d["name"] or (r.get("name") or "")
        d["role"] = (r.get("role") or "") or d["role"]
        d["skills"] = (r.get("skills") or "") or d["skills"]
        desc = (r.get("description") or "").strip()
        if len(desc) > len(d["text"]):
            d["text"] = desc

    # 2.5) 规则打标（tagger 产出）：覆盖 industry / filing / has_agent
    tags = _load_json(DATA_DIR / "tags.json") or {}
    for host, t in tags.items():
        d = docs.get(host)
        if not d:
            continue
        if t.get("filing") in ("personal", "company"):
            d["filing"] = t["filing"]
        if t.get("has_agent") in ("yes", "no"):
            d["has_agent"] = t["has_agent"]
        if t.get("industry"):
            d["industry"] = t["industry"]

    # 2.6) 档案（profiles.json）：摘要 / 服务声明 / 联系方式并入索引文本
    profiles = _load_json(DATA_DIR / "profiles.json") or {}
    for host, pr in profiles.items():
        d = docs.get(host)
        if not d:
            continue
        bits = [pr.get("summary") or ""]
        svc = pr.get("services")
        if isinstance(svc, list):
            bits.extend(svc)
        elif isinstance(svc, str) and svc:
            bits.append(svc)
        bits.extend(pr.get("skills") or [])
        extra = " ".join(b for b in bits if b).strip()
        if extra:
            d["text"] = (extra + "\n" + (d["text"] or "")).strip()
        if pr.get("summary"):
            d["summary"] = pr["summary"]
        if pr.get("industry") and not d.get("industry"):
            d["industry"] = pr["industry"]
        emails = ((pr.get("contacts") or {}).get("emails") or [])
        if emails:
            d["emails"] = emails

    # 3) 抓取文本（有就用，最长的那份保留）
    if TEXT_DIR.exists():
        for f in TEXT_DIR.glob("*.txt"):
            h = f.stem.lower()
            try:
                body = f.read_text(encoding="utf-8", errors="ignore").strip()
            except Exception:
                continue
            if not body:
                continue
            d = docs.setdefault(h, {
                "host": h, "url": f"https://{h}/", "name": "", "role": "",
                "skills": "", "industry": "", "filing": "unknown",
                "has_agent": "unknown", "status": "fetched", "text": "",
            })
            if len(body) > len(d["text"]):
                d["text"] = body
            d["status"] = "fetched"

    return docs


def _collect_from_pg() -> Dict[str, Dict[str, Any]]:
    """从境内 Postgres 的 person_profiles 读（权威源）。

    索引从这里建，而不是从 JSON —— 否则「改了档案、索引没跟上」就会打架。
    连不上库（比如本地没开隧道）时调用方会回退到文件。
    """
    from db.pg import fetch_person_profiles

    docs: Dict[str, Dict[str, Any]] = {}
    for r in fetch_person_profiles():
        host = r.get("host") or ""
        if not host:
            continue
        services = r.get("services") or []
        skills = r.get("skills") or []
        evidence = r.get("evidence") or []
        quotes = []
        for e in evidence if isinstance(evidence, list) else []:
            if isinstance(e, dict) and e.get("quote"):
                quotes.append(str(e["quote"]))
        text = "\n".join(
            [r.get("summary") or ""] + [str(s) for s in services] + quotes
        ).strip()
        docs[host] = {
            "host": host,
            "url": r.get("url") or "",
            "name": r.get("name") or "",
            "role": "",
            "skills": ", ".join(skills),
            "industry": r.get("industry") or "",
            "filing": (r.get("kind") or "unknown"),
            "has_agent": r.get("has_agent") or "unknown",
            "status": r.get("status") or "seed",
            "text": text,
            "summary": r.get("summary") or "",
            "emails": r.get("emails") or [],
        }
    return docs


def build() -> int:
    # 权威源优先：Postgres 里的 person_profiles；连不上才回退到文件
    try:
        docs = _collect_from_pg()
        if not docs:
            raise RuntimeError("person_profiles 为空")
        print(f"数据源：Postgres person_profiles（{len(docs)} 条）")
    except Exception as e:
        docs = _collect()
        print(f"数据源：本地文件（回退原因：{type(e).__name__}: {str(e)[:60]}）")
    # ⚠️ 删除通道：本人要求删掉的站，永远不再进索引
    removed = _load_json(DATA_DIR / "removed.json") or {}
    if removed:
        docs = {h: d for h, d in docs.items() if h not in removed}
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()  # 全量重建：当前规模几千条，重建比增量安全

    con = sqlite3.connect(DB_PATH)
    try:
        con.executescript(SCHEMA)
        now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        rows: Iterable[tuple] = (
            (
                d["host"], d["url"], d["name"], d["role"], d["skills"],
                d["industry"], d["filing"], d["has_agent"], d["status"],
                d["text"], d.get("summary") or "", ",".join(d.get("emails") or []), now,
            )
            for d in docs.values()
        )
        con.executemany(
            """INSERT OR REPLACE INTO docs
               (host,url,name,role,skills,industry,filing,has_agent,status,text,summary,emails,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            rows,
        )
        # FTS 只存切好的词串；原文留在 docs.text 里给片段用
        cur = con.execute("SELECT rowid, name, role, skills, text FROM docs")
        fts_rows = []
        for rid, name, role, skills, text in cur.fetchall():
            toks = to_index_text(name, role, skills, text)
            if toks:
                fts_rows.append((rid, toks))
        con.executemany("INSERT INTO docs_fts(rowid, tokens) VALUES (?, ?)", fts_rows)
        con.commit()
        n_docs = con.execute("SELECT count(*) FROM docs").fetchone()[0]
        n_fts = con.execute("SELECT count(*) FROM docs_fts").fetchone()[0]
    finally:
        con.close()

    print(f"索引完成：docs {n_docs} 条，fts {n_fts} 条 → {DB_PATH}")
    return n_docs


if __name__ == "__main__":
    build()
