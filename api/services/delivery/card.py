"""交付卡：把「找人结果」变成一张能直接发给客户的卡。

为什么要它：
    工具输出的是 JSON，客户看不懂，也不会为 JSON 付钱。
    客户买的是「这三个人的站、原话和联系方式」——一屏能读完的那种东西。

用法（在 api/ 目录）：

    PYTHONPATH=. .venv/bin/python -m services.delivery.card --need "找一个会做小程序的前端" --top 3
    PYTHONPATH=. .venv/bin/python -m services.delivery.card --need "摄影 约拍" --industry 摄影 --kind personal

数据源：
    有 DATABASE_URL → 查 Postgres（权威）；没有 → 回退本地 SQLite + profiles.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
OUT_DIR = DATA_DIR / "delivery"


def _keywords(need: str) -> List[str]:
    from services.local_search.tokenize import terms

    ts = [t for t in terms(need) if len(t) >= 2]
    return ts[:5]


def _from_pg(kw: List[str], industry: str, kind: str, agent: str, top: int) -> List[Dict[str, Any]]:
    from db.pg import search_person_profiles

    return search_person_profiles(kw, industry=industry, kind=kind, has_agent=agent, limit=top)


def _from_local(kw: List[str], industry: str, kind: str, agent: str, top: int) -> List[Dict[str, Any]]:
    """没有数据库时，用本地索引 + profiles.json 拼出同样的结构。"""
    from services.local_search.query import search

    q = " ".join(kw)
    r = search(q, industry=industry, filing=kind, has_agent=agent, size=top)
    profiles = {}
    p = DATA_DIR / "profiles.json"
    if p.exists():
        try:
            profiles = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            profiles = {}
    out = []
    for it in r.get("items", []):
        pr = profiles.get(it["host"], {})
        out.append({
            "name": pr.get("name") or it.get("name") or it["host"],
            "url": pr.get("url") or it.get("url") or "",
            "summary": pr.get("summary") or (it.get("snippet") or "")[:120],
            "evidence": pr.get("evidence") or [],
            "emails": (pr.get("contacts") or {}).get("emails") or [],
            "github": (pr.get("contacts") or {}).get("github") or "",
            "industry": pr.get("industry") or it.get("industry") or "",
            "kind": pr.get("kind") or it.get("filing") or "unknown",
            "last_verified": pr.get("last_verified") or "",
            "confidence": pr.get("confidence") or 0,
        })
    return out


def render(need: str, people: List[Dict[str, Any]], filters: str) -> str:
    today = datetime.now().strftime("%Y-%m-%d")
    lines = [f"# 找人结果：{need}", ""]
    lines.append(f"> 检索日期 {today}　·　条件：{filters or '无'}　·　共 {len(people)} 人")
    lines.append("")
    if not people:
        lines.append("这次没有找到符合的人。建议换个说法，或放宽一个条件（比如去掉地点/预算）。")
        return "\n".join(lines)

    for i, p in enumerate(people, 1):
        name = p.get("name") or "（没写名字）"
        host = re.sub(r"^https?://(www\.)?", "", p.get("url") or "").split("/")[0]
        lines.append(f"## {i}. {name}" + (f" · {host}" if host else ""))
        if p.get("summary"):
            lines.append(f"**一句话**：{p['summary']}")
        ev = p.get("evidence") or []
        # ⭐ 证据要优先放「自述」类：实测很多站的第一条是技术笔记（讲密钥、讲部署），
        #    客户看了会问「这叫证据？」。含自述词的排前面。
        if isinstance(ev, list):
            def _score(e):
                q = (e.get("quote") if isinstance(e, dict) else str(e)) or ""
                keys = ("我是", "我叫", "我做", "我在", "关于我", "独立开发者",
                        "自由职业", "接单", "承接", "提供", "服务")
                return 0 if any(k in q for k in keys) else 1
            ev = sorted(ev, key=_score)
        if ev:
            lines.append("**证据（站上原文）**")
            for e in ev[:3]:
                quote = (e.get("quote") if isinstance(e, dict) else str(e)) or ""
                quote = re.sub(r"\s+", " ", quote).strip()
                if len(quote) > 110:
                    quote = quote[:110] + "…"
                src = (e.get("source") if isinstance(e, dict) else "") or p.get("url") or ""
                lines.append(f"- 「{quote}」" + (f"（来源：{src}）" if src else ""))
        contact = []
        if p.get("emails"):
            contact.extend(p["emails"][:2])
        if p.get("github"):
            contact.append(f"github.com/{p['github']}")
        if p.get("url"):
            contact.append(p["url"])
        lines.append(f"**联系**：{'　'.join(contact) if contact else '站上没有公开联系方式'}")
        meta = [f"核验 {p['last_verified']}" if p.get("last_verified") else "未核验"]
        if p.get("industry"):
            meta.append(f"行业 {p['industry']}")
        if p.get("kind") in ("personal", "company"):
            meta.append("个人" if p["kind"] == "personal" else "公司")
        lines.append(f"**备注**：{'　·　'.join(meta)}")
        lines.append("")

    lines.append("---")
    lines.append("以上是站上能读到的原文和联系方式，没有做评价，也没有排序偏好。")
    lines.append("如果要我帮你在这些人里排个优先，说一声。")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--need", required=True, help="客户的原话，越具体越好")
    ap.add_argument("--top", type=int, default=3)
    ap.add_argument("--industry", default="")
    ap.add_argument("--kind", default="", help="personal / company")
    ap.add_argument("--agent", default="", help="yes / no")
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args()

    kw = _keywords(args.need)
    if not kw:
        raise SystemExit("这句需求里没有可检索的词，换个说法试试")

    source = "Postgres"
    try:
        people = _from_pg(kw, args.industry, args.kind, args.agent, args.top)
    except Exception:
        source = "本地索引"
        people = _from_local(kw, args.industry, args.kind, args.agent, args.top)

    filters = "　".join(x for x in [
        f"行业={args.industry}" if args.industry else "",
        f"类型={args.kind}" if args.kind else "",
        f"有Agent={args.agent}" if args.agent else "",
    ] if x)

    print(f"[数据源 {source}] 关键词：{kw}　找到 {len(people)} 人\n")
    text = render(args.need, people, filters)
    print(text)

    if not args.no_save:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^\w一-鿿]+", "-", args.need)[:40].strip("-")
        path = OUT_DIR / f"{datetime.now():%Y-%m-%d}-{slug or 'card'}.md"
        path.write_text(text, encoding="utf-8")
        print(f"\n已保存：{path}")


if __name__ == "__main__":
    main()
