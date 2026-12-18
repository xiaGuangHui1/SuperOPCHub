"""查询：关键词召回（BM25）+ 结构化过滤 + 原文片段。

对外只需要一个函数 `search()`；HTTP 层（main.py）只做参数校验和序列化。
"""

from __future__ import annotations

import re
from contextlib import closing
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict

from services.evolve.feedback import load_lessons
from services.local_search.tokenize import TOPICS, terms, topics, to_query_or
from services.local_search.indexer import exclusions

DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "local_index.db"

# 允许的过滤值，防止调用方传自由文本把 SQL 搅乱
FILING = {"personal", "company", "unknown"}
AGENT = {"yes", "no", "unknown"}


def _build_expr(q: str, synonyms: dict) -> str:
    """带同义词扩展的 FTS 表达式。

    「私活」→ ("私活" OR "接单" OR "外包")，再与其它词 AND。
    同义词来自 lessons.json —— 那是从用户反馈里学出来的，不是拍脑袋写的。
    """
    for topic in topics(q):
        q = re.sub(TOPICS[topic], " " + topic + " ", q, flags=re.I)
    ts = terms(q)
    if len(topics(q)) == 1 and q.strip() in TOPICS:
        ts = [q.strip()]
    if not ts:
        return ""
    parts = []
    for t in ts:
        alts = [t] if t in TOPICS else [t] + [x for x in (synonyms.get(t) or []) if x]
        if len(alts) > 1:
            parts.append("(" + " OR ".join(f'"{a}"' for a in alts) + ")")
        else:
            parts.append(f'"{t}"')
    return " AND ".join(parts)


def _snippet(text: str, q: str, width: int = 90, summary: str = "") -> str:
    """从原文里截一段，标出命中的词。

    ⚠️ 不用 FTS5 的 snippet()：索引里存的是「空格分隔的词」，
       它会把中文吐成「独立 开发 者」。所以拿原文自己截。

    ⚠️ 索引文本是「摘要 + 正文」拼起来的，摘要那段卡片上已经单独显示了，
       片段里再出现一遍就是重复（实测：同一句话在卡上连着两行）。
       所以先把开头的摘要剪掉再截。
    """
    body = re.sub(r"\s+", " ", text or "").strip()
    summ = re.sub(r"\s+", " ", summary or "").strip()
    if summ and body.startswith(summ):
        body = body[len(summ):].strip()
    elif summ and summ in body:
        body = body.replace(summ, " ", 1).strip()
    if not body:
        return ""
    for topic in topics(q):
        match = re.search(TOPICS[topic], body, re.I)
        if match:
            start = max(0, match.start() - width // 2)
            end = min(len(body), match.end() + width)
            return ("…" if start else "") + body[start:end] + ("…" if end < len(body) else "")
    ts = [t for t in terms(q) if t]
    low = body.lower()
    # ⭐ 优先用开头那段（索引里第一行就是档案摘要）：
    #    之前直接找「第一次命中」，结果经常落在正文里的技术笔记上
    #    （客户看到「…读取密钥…」会问：这算哪门子证据？）
    head = body[:160]
    if any(t.lower() in head.lower() for t in ts):
        return head + ("…" if len(body) > 160 else "")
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
    offset = (page - 1) * size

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
    where.append("d.status NOT IN ('blocked','dead')")
    if status.strip():
        where.append("d.status = ?")
        args.append(status.strip())

    lessons = load_lessons()
    blocked = list(set(lessons.get("blocked_hosts") or []) | exclusions(DB_PATH.parent))
    if blocked:
        where.append("lower(CASE WHEN lower(d.host) LIKE 'www.%' THEN substr(d.host,5) ELSE d.host END)"
                     " NOT IN (" + ",".join("?" * len(blocked)) + ")")
        args.extend(h.lower().removeprefix("www.") for h in blocked)
        if "wallchina.cn" in {h.lower().removeprefix("www.") for h in blocked}:
            where.append("d.host NOT LIKE 'wallchina.cn/%'")
    # 领域同义词（代码内固定的表）打底，再从 lessons.json（反馈学出来的）叠加
    from services.local_search.tokenize import DOMAIN_SYNONYMS
    synonyms = {k: list(v) for k, v in DOMAIN_SYNONYMS.items()}
    for k, v in (lessons.get("synonyms") or {}).items():
        synonyms.setdefault(k, [])
        synonyms[k] = list(dict.fromkeys(synonyms[k] + list(v or [])))

    mural = bool(re.search(r"墙绘|墙体彩绘|手绘墙|墙面彩绘|壁画|墙画", q))
    anchors = topics(q)
    if len(anchors) > 1 and "路演" in anchors:
        anchors.remove("路演")
    expr = _build_expr(q, synonyms) if q.strip() else ""
    with closing(sqlite3.connect(DB_PATH.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        clause = " AND ".join(where)
        if expr:
            sql = ("SELECT d.*, bm25(docs_fts) AS score FROM docs_fts "
                   "JOIN docs d ON d.rowid = docs_fts.rowid WHERE docs_fts MATCH ? AND "
                   + clause + " ORDER BY score, d.rowid")
            rows = con.execute(sql, [expr, *args]).fetchall()
            # Relax supporting terms only. Never replace a topic by generic words.
            if not rows:
                fallback = " OR ".join(f'"{t}"' for t in anchors) or to_query_or(q)
                if fallback and fallback != expr:
                    rows = con.execute(sql, [fallback, *args]).fetchall()
            if mural:
                found = {r["host"] for r in rows}
                profiles = con.execute(
                    "SELECT d.*, 0 AS score FROM docs d WHERE d.status='directory' AND " + clause,
                    args).fetchall()
                rows.extend(r for r in profiles if r["host"] not in found)
        elif q.strip():
            rows = []
        else:
            cnt = con.execute("SELECT count(*) FROM docs d WHERE " + clause, args).fetchone()[0]
            rows = con.execute("SELECT d.*, 0 AS score FROM docs d WHERE " + clause +
                               " ORDER BY d.updated_at DESC,d.rowid LIMIT ? OFFSET ?", [*args,size,offset]).fetchall()

    def content(row):
        cached = row["cached_text"] if "cached_text" in row.keys() else ""
        return (row["text"] or "") + "\n" + (cached or "")

    # ⭐ 相关性收紧：把「只沾了一个通用词」的结果挡掉
    #    规则：查询有两个以上词时，候选必须在 skills/summary/snippet 里
    #    命中至少两个词，或者命中「最长的那个词」（通常是技术词，如 solidity）。
    q_terms = [t for t in terms(q) if len(t) >= 2] if q else []
    key_term = anchors[0] if anchors else max(q_terms, key=len, default="")

    def _relevant(r) -> bool:
        if mural and r["status"] == "directory":
            return True
        if anchors or not q_terms:
            return True
        blob = " ".join(
            str(x or "") for x in (
                r["name"], r["skills"], r["industry"],
                (r["summary"] if "summary" in r.keys() else ""),
                content(r),
            )
        ).lower()
        hits = [t for t in q_terms if t.lower() in blob]
        if key_term and key_term.lower() in blob:
            return True
        return len(hits) >= 2

    filtered = [r for r in rows if _relevant(r)]
    if filtered:
        rows = filtered

    # ⭐ 技能字段优先：skills 里真写了这个技术的人，排在全靠正文提一嘴的人前面。
    #    实测「web3 工程师」会把 Java 开发者排前面，因为他博客里聊过 web3。
    # ⭐ 中文档案优先：GitHub 那批人一半在海外，这是个中文找人产品，
    #    默认先给中文的人（老外不剔除，只排在后面；软偏好，不改命中数）。
    _CJK = re.compile(r"[一-鿿]")

    def _rank_key(r):
        if key_term:
            blob = f"{r['skills'] or ''} {r['industry'] or ''}".lower()
            skill = 0 if key_term.lower() in blob else 1
        else:
            skill = 0
        # ⚠️ GitHub 那批人的兜底摘要本身是中文（「GitHub 用户，主要写 X」），
        #    直接拿 summary 判国籍会让所有老外都被算成中文站 —— 先剥掉它
        summ = (r["summary"] or "") if "summary" in r.keys() else ""
        if summ.startswith("GitHub 用户"):
            summ = ""
        person = f"{r['name'] or ''}{summ}"
        zh = 0 if _CJK.search(person) else 1
        if anchors:
            matched = topics(content(r))
            return (0 if "路演" in q_terms and "路演" in matched else 1, skill, zh)
        return (skill, zh)

    if q.strip():
        cnt = len(rows)
        def local_order(r):
            if not mural or r["status"] != "directory":
                return 1
            location = (r["summary"] or "").partition("所在地为")[2].split("·")[0]
            city = location.strip().removesuffix("市")
            return 0 if city and city in q else 1
        rows = sorted(rows, key=lambda r: (local_order(r), _rank_key(r)))[offset:offset + size]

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
            "summary": (r["summary"] or "") if "summary" in r.keys() else "",
            "snippet": _snippet(
                content(r), q,
                summary=(r["summary"] or "") if "summary" in r.keys() else "",
            ),
            # ⭐ 联系方式上卡：交付卡的价值一半在这里，不能只返回网址
            "emails": [e for e in ((r["emails"] or "").split(",") if "emails" in r.keys() else []) if e],
            "score": round(-float(r["score"]), 3) if r["score"] else None,
            # 抓取/入库时间 —— 卡片上标「来源 + 时间」用（像搜索引擎那样让用户自己判断时效）
            "updated_at": (r["updated_at"] or "") if "updated_at" in r.keys() else "",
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
