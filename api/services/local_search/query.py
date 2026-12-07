"""查询：关键词召回（BM25）+ 结构化过滤 + 原文片段。

对外只需要一个函数 `search()`；HTTP 层（main.py）只做参数校验和序列化。
"""

from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from services.evolve.feedback import load_lessons
from services.local_search.tokenize import terms, to_query, to_query_or

DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "local_index.db"

# 允许的过滤值，防止调用方传自由文本把 SQL 搅乱
FILING = {"personal", "company", "unknown"}
AGENT = {"yes", "no", "unknown"}


def _build_expr(q: str, synonyms: dict) -> str:
    """带同义词扩展的 FTS 表达式。

    「私活」→ ("私活" OR "接单" OR "外包")，再与其它词 AND。
    同义词来自 lessons.json —— 那是从用户反馈里学出来的，不是拍脑袋写的。
    """
    ts = terms(q)
    if not ts:
        return ""
    parts = []
    for t in ts:
        alts = [t] + [x for x in (synonyms.get(t) or []) if x]
        if len(alts) > 1:
            parts.append("(" + " OR ".join(f'"{a}"' for a in alts) + ")")
        else:
            parts.append(f'"{t}"')
    return " AND ".join(parts)


def _snippet(text: str, q: str, width: int = 90) -> str:
    """从原文里截一段，标出命中的词。

    ⚠️ 不用 FTS5 的 snippet()：索引里存的是「空格分隔的词」，
       它会把中文吐成「独立 开发 者」。所以拿原文自己截。
    """
    body = re.sub(r"\s+", " ", text or "").strip()
    if not body:
        return ""
    ts = [t for t in terms(q) if t]
    low = body.lower()
    pos = -1
    hit = ""
    for t in ts:
        p = low.find(t.lower())
        if p >= 0 and (pos < 0 or p < pos):
            pos, hit = p, t
    if pos < 0:
        return body[:width] + ("…" if len(body) > width else "")
    start = max(0, pos - width // 3)
    end = min(len(body), start + width)
    frag = body[start:end]
    if hit:
        frag = re.sub(re.escape(hit), f"【{hit}】", frag, count=1, flags=re.I)
    return ("…" if start > 0 else "") + frag + ("…" if end < len(body) else "")


def search(
    q: str = "",
    industry: str = "",
    filing: str = "",
    has_agent: str = "",
    status: str = "",
    page: int = 1,
    size: int = 10,
) -> Dict[str, Any]:
    """执行一次查询。q 为空时退化为「按过滤条件浏览」。"""
    t0 = time.monotonic()
    page = max(1, int(page or 1))
    size = min(50, max(1, int(size or 10)))

    if not DB_PATH.exists():
        return {"items": [], "total": 0, "took_ms": 0, "note": "索引还没建，先跑 indexer"}

    where: List[str] = []
    args: List[Any] = []

    if industry.strip():
        where.append("d.industry = ?")
        args.append(industry.strip())
    if filing.strip().lower() in FILING and filing.strip().lower() != "unknown":
        where.append("d.filing = ?")
        args.append(filing.strip().lower())
    if has_agent.strip().lower() in AGENT and has_agent.strip().lower() != "unknown":
        where.append("d.has_agent = ?")
        args.append(has_agent.strip().lower())
    if status.strip():
        where.append("d.status = ?")
        args.append(status.strip())

    # ⭐ 自净化：blocked / dead 的站在查询里直接不可见（数据保留，可恢复）
    #    想查它们得显式传 status=blocked|dead
    if not status.strip():
        where.append("d.status NOT IN ('blocked','dead')")

    # ⭐ 自进化：被用户反复否掉的站，直接剔除（lessons.json 里可回滚）
    lessons = load_lessons()
    blocked = lessons.get("blocked_hosts") or []
    if blocked:
        where.append("d.host NOT IN (" + ",".join("?" * len(blocked)) + ")")
        args.extend(blocked)
    synonyms = lessons.get("synonyms") or {}

    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        expr = _build_expr(q, synonyms) if q.strip() else ""
        if expr:
            base = ("SELECT d.*, bm25(docs_fts) AS score "
                    "FROM docs_fts JOIN docs d ON d.rowid = docs_fts.rowid "
                    "WHERE docs_fts MATCH ?")
            fargs = [expr] + args
            clause = (" AND " + " AND ".join(where)) if where else ""
            cnt = con.execute(
                f"SELECT count(*) FROM docs_fts JOIN docs d ON d.rowid = docs_fts.rowid "
                f"WHERE docs_fts MATCH ?{clause}", fargs
            ).fetchone()[0]
            rows = con.execute(
                f"{base}{clause} ORDER BY score LIMIT ? OFFSET ?",
                fargs + [size, (page - 1) * size],
            ).fetchall()
            # 零结果降级：AND 太严就换 OR 再试一次
            if not rows:
                expr_or = to_query_or(q)
                fargs = [expr_or] + args
                cnt = con.execute(
                    f"SELECT count(*) FROM docs_fts JOIN docs d ON d.rowid = docs_fts.rowid "
                    f"WHERE docs_fts MATCH ?{clause}", fargs
                ).fetchone()[0]
                rows = con.execute(
                    f"{base}{clause} ORDER BY score LIMIT ? OFFSET ?",
                    fargs + [size, (page - 1) * size],
                ).fetchall()
        else:
            clause = (" WHERE " + " AND ".join(where)) if where else ""
            cnt = con.execute(f"SELECT count(*) FROM docs d{clause}", args).fetchone()[0]
            rows = con.execute(
                f"SELECT d.*, 0 AS score FROM docs d{clause} "
                f"ORDER BY d.updated_at DESC LIMIT ? OFFSET ?",
                args + [size, (page - 1) * size],
            ).fetchall()
    finally:
        con.close()

    items = []
    for r in rows:
        items.append({
            "host": r["host"],
            "url": r["url"],
            "name": r["name"],
            "role": r["role"],
            "skills": r["skills"],
            "industry": r["industry"],
            "filing": r["filing"],
            "has_agent": r["has_agent"],
            "status": r["status"],
            "snippet": _snippet(r["text"] or "", q),
            "score": round(-float(r["score"]), 3) if r["score"] else None,
        })

    return {
        "items": items,
        "total": cnt,
        "page": page,
        "size": size,
        "took_ms": int((time.monotonic() - t0) * 1000),
        "q": q,
        "tokens": terms(q) if q else [],
    }
