"""MCP server —— 把「找人」做成其他 agent 可以直接调用的工具。

为什么先做 MCP 而不是 A2A：
    A2A 解决的是「agent 之间怎么互相发现和派活」，是身份层；
    MCP 解决的是「怎么被调用」，是接口层。
    现在池子还小，先让别人能调得上最实在；名片（agent.json）等有人真来问再加。

对外的三条规矩（写进工具描述里，调用方看得到）：
    1. 只给事实，不给匹配度分数
    2. 每条结果必须带回原文片段和出处，供调用方核对
    3. 不报价、不承诺工期、不代联系

挂在 FastAPI 的 /mcp 下（streamable HTTP，无状态），见 main.py。
本地自测：
    curl -s -X POST http://127.0.0.1:8000/mcp \
      -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
      -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"0"}}}'
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from services.local_search.query import search

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PROFILES = DATA_DIR / "profiles.json"
FEEDBACK = DATA_DIR / "feedback.jsonl"

mcp = FastMCP(
    "SuperOPCHub",
    instructions=(
        "SuperOPCHub 是一个「搜人」的引擎：帮一个人公司被需要他的人找到。"
        "用 find_people 说一句需求即可，返回的每个人带原文证据与公开联系方式；"
        "只给事实、不给分数；不报价、不承诺工期、不代联系。"
    ),
    stateless_http=True,
    json_response=True,
    streamable_http_path="/",
    # 线上经 nginx 反代，Host 是 hub.moxianbenyuan.com，默认的 DNS rebinding 白名单会拦掉
    #（报 Invalid Host header）。这个服务本来就是公开只读的，关掉这层保护，改用 nginx 限流。
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


def _load_profiles() -> Dict[str, Any]:
    try:
        return json.loads(PROFILES.read_text())
    except Exception:
        return {}


@mcp.tool()
def find_people(need: str, limit: int = 5) -> Dict[str, Any]:
    """按一句人话找能胜任的人。

    Args:
        need: 需求原话，越具体越好。比如「找一个会做小程序的前端」。
        limit: 返回几个人，1–10，默认 5。

    Returns:
        {query, count, people: [{name, host, url, summary, snippet, skills,
         industry, emails, filing}], note}
        people 里没有分数；snippet 是站上的原文片段，用来核对。
    """
    limit = max(1, min(int(limit or 5), 10))
    res = search(need, size=limit)
    items: List[Dict[str, Any]] = []
    for it in (res.get("items") or [])[:limit]:
        items.append({
            "name": it.get("name") or "",
            "host": it.get("host") or "",
            "url": it.get("url") or "",
            "summary": it.get("summary") or "",
            "snippet": it.get("snippet") or "",
            "skills": it.get("skills") or "",
            "industry": it.get("industry") or "",
            "filing": it.get("filing") or "",
            "emails": it.get("emails") or [],
        })
    return {
        "query": need,
        "count": len(items),
        "people": items,
        "note": "只给事实与原文片段，不给匹配度；联系方式来自站上公开页面。",
    }


@mcp.tool()
def get_profile(host: str) -> Dict[str, Any]:
    """取一个人的完整档案（他是谁、能干什么、证据在哪、怎么联系）。

    Args:
        host: 域名，例如 example.com。来自 find_people 的 host 字段。
    """
    key = (host or "").strip().lower().removeprefix("https://").removeprefix("http://").removeprefix("www.").split("/")[0]
    profiles = _load_profiles()
    p = profiles.get(key)
    if not p:
        return {"found": False, "host": key, "note": "档案里没有这个站；可能是还没抓过或已删除。"}
    return {
        "found": True,
        "host": key,
        "summary": p.get("summary") or "",
        "skills": p.get("skills") or [],
        "services": p.get("services") or [],
        "industry": p.get("industry") or "",
        "contacts": p.get("contacts") or {},
        "evidence": (p.get("evidence") or [])[:8],
        "verified_at": p.get("verified_at") or "",
    }


@mcp.tool()
def send_feedback(query: str, host: str, ok: bool, reason: str = "") -> Dict[str, Any]:
    """对一条结果做判断：这个人对不对。用来改进搜索。

    Args:
        query: 当时搜的那句话。
        host: 被判断的域名。
        ok: true=对得上，false=不对。
        reason: 选填，说明哪里不对（召回/排序/标签/抽取）。
    """
    FEEDBACK.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "query": query, "host": host, "ok": bool(ok), "reason": reason, "source": "mcp"}
    with FEEDBACK.open("a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return {"ok": True, "recorded": rec}


#: 给 main.py 挂载用（挂到 /mcp）
streamable_app = mcp.streamable_http_app()
