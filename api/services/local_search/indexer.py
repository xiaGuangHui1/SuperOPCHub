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


def build() -> int:
    docs = _collect()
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
                d["text"], now,
            )
            for d in docs.values()
        )
        con.executemany(
            """INSERT OR REPLACE INTO docs
               (host,url,name,role,skills,industry,filing,has_agent,status,text,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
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
