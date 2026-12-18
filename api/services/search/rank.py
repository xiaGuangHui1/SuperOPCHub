"""精排 —— 从池子里挑出真的相关的人，只给事实，不给分数。

**为什么用 LLM 精排，而不是关键词 / 向量：**

- 关键词打分实测是坏的：`_keyword_match_score` 把 5 个人并列在 60 分，
  还有个地板 15 分 —— **完全不相关的人也有分**（见旧 matching/__init__.py）
- embedding 实测也失败：分数全挤在 0.40-0.64，区分不出来
- 池子只有 25 条，一次全发给 LLM **成本可忽略**
- ⭐ 而且 LLM 能顺手产出「事实」，这正是结果卡要的东西 —— 关键词给不了

**池子 > 500 时**再改成「向量召回 → LLM 精排」（召回只负责缩小范围，
判断仍然交给 LLM）。现在做召回是过早优化。
"""

from typing import Any, Dict, List, Tuple

from models.schemas import CandidateCard, DemandCardOut, EvidenceItem, RankResult
from services.llm import structured_completion
from services.search import prompts

# 每条简介给 LLM 的截断长度。简介是从站上抓的正文（212-1500 字），
# 开头常带导航杂讯；全量 25 条约 3 万字，截到 800 字/条仍够 LLM 判断。
BIO_CHARS = 800


def _format_pool(records: List[Dict[str, Any]]) -> str:
    """把池子拼成给 LLM 看的一份名单。

    ⚠️ **池子里有两种形状的记录，两种都要读：**

       抓来的  →  有 `description`（从他站上抓下来的正文）
       登记的  →  有 `looking_for`（**他自己写的「现在想做什么」**）

    ⚠️ 只读 `description` 的话，**登记进来的人在精排里是空白的** ——
       2026-10-16 实际踩到：第一个验证通过的人，搜索里一个字都读不到、搜不出来。
       （而 `looking_for` 恰恰是第 3 层，最该被读的那个字段。）
    """
    lines = []
    for r in records:
        head = f"[{r.get('id')}] {r.get('name') or '(没写名字)'}"
        role = (r.get("role") or "").strip()
        if role:
            head += f" | 角色：{role}"

        body: List[str] = []

        # ⭐ Agent 读过的「结构化画像」—— 比抓来的正文干净得多，优先用
        profile = (r.get("profile") or "").strip()
        if profile:
            body.append(f"结构化画像：\n{profile[:800]}")

        # ⭐ 他自己写的（第 3 层）—— 登记的人才有
        looking = (r.get("looking_for") or "").strip()
        if looking:
            body.append(f"他自己说现在想做的：{looking}")

        # 从他站上抓的正文 —— 抓来的人才有
        desc = "" if profile else (r.get("description") or "").strip().replace("\n", " ")
        if desc:
            if len(desc) > BIO_CHARS:
                desc = desc[:BIO_CHARS] + "…"
            body.append(f"简介：{desc}")

        if not body:
            body.append("（这条没有任何可读内容）")

        lines.append(head + "\n" + "\n".join(body))

    return "\n\n".join(lines)


def _format_card(card: DemandCardOut) -> str:
    kw = "、".join(card.keywords) if card.keywords else "（无）"
    lines = [f"要找的人：{card.target}", f"关键词：{kw}"]

    def _items(items, label: str, hint: str = "") -> None:
        if not items:
            return
        parts = []
        for c in items:
            flag = "" if getattr(c, "checkable", True) else "（这类信息通常查不到）"
            parts.append(f"{c.value}{flag}")
        lines.append(f"{label}：" + "；".join(parts) + hint)

    if card.service_city:
        lines.append(f"已确认服务城市为{card.service_city}。优先当地可到场者，保留不同画师的独立主页。"
                     "事实中引用服务地点原文。仅有案例地、目录导航或没有服务范围时列为待核实，"
                     "不要把外地服务者当作本地人，也不要把站点、目录或教程当作画师。")
    _items(card.must, "硬条件（必须满足）")
    _items(card.verify, "需要核实")
    _items(card.prefer, "加分项（不满足不算错）")
    _items(card.exclude, "不要")
    if not (card.must or card.verify):
        lines.append("硬条件：（这张卡没有硬条件 —— 按「他能不能接这件事」判断）")
    lines.append(f"他的原话：{card.evidence_from_text}")
    return "\n".join(lines)


def rank_candidates(
    card: DemandCardOut,
    records: List[Dict[str, Any]],
    top_k: int = 5,
) -> Tuple[List[CandidateCard], str]:
    """需求卡 + 候选池 → (候选卡列表, 说明)。

    返回的候选卡**没有分数** —— 只带 facts 和 match_reason。这是故意的。
    """
    if not records:
        return [], "池子里还没有人。"

    result = structured_completion(
        messages=[
            {"role": "system", "content": prompts.RANK_SYSTEM},
            {
                "role": "user",
                "content": f"【需求卡】\n{_format_card(card)}\n\n【候选人名单】\n{_format_pool(records)}",
            },
        ],
        response_model=RankResult,
        temperature=0.1,
        max_retries=1,
    )

    by_id = {r.get("id"): r for r in records}
    candidates: List[CandidateCard] = []
    for item in (result.ranked or [])[: top_k * 2]:
        r = by_id.get(item.id)
        if r is None:
            # LLM 编了一个池子里不存在的 id → 直接丢掉，不许它凭空造人
            continue

        verdict = item.verdict or "match"
        # 规则兜底：**硬条件**里只要有一条 no，就是 reject —— 不完全信模型自报的 verdict。
        # （加分项/待核实的 no 不算数，所以按 must 的原文去比对）
        #
        # ⚠️ 但「站上没提」不是 no。模型经常把 unknown 误标成 no，
        #    再被这里一枪打死 —— 所以 evidence 明显是"查不到"时按 unknown 处理。
        must_texts = [(c.value or "").strip() for c in (card.must or [])]

        def _is_must_check(ck) -> bool:
            t = (ck.constraint or "").strip()
            return any(m and (m in t or t in m) for m in must_texts)

        def _is_absence(evidence: str) -> bool:
            e = evidence or ""
            return any(
                k in e
                for k in (
                    "未提及", "没提", "没写", "未写", "没有提到",
                    "未说明", "未注明", "查不到", "未找到", "无法判断", "看不出来",
                )
            )

        if any(
            (ck.status or "") == "no"
            and _is_must_check(ck)
            and not _is_absence(ck.evidence or "")
            for ck in (item.checks or [])
        ):
            verdict = "reject"
        if verdict == "reject":
            continue          # 有反证的人不上卡
        url = r.get("url") or ""
        facts = [f.strip() for f in (item.facts or []) if f.strip()][:3]
        area_gap = ""
        if card.service_city and "area_clue" in r:
            clue = r["area_clue"]
            if not clue:
                verdict = "uncertain"
                area_gap = f"需确认是否能到{card.service_city}现场服务"
            elif clue not in facts:
                facts = [clue] + facts[:2]
        contact = [e for e in (r.get("emails") or []) if e][:2]
        pages = int(r.get("pages_read") or 0)

        # ⭐ 证据卡：facts 本来就是站上原句，这里补上「出处」，
        #    再把手上的联系方式也当成一条证据 —— 用户点链接就能自己核对。
        evidence = [EvidenceItem(quote=f, source_url=url, kind="原文") for f in facts]
        if contact:
            evidence.append(
                EvidenceItem(
                    quote="公开联系方式：" + "、".join(contact),
                    source_url=url,
                    kind="联系方式",
                )
            )

        # 证据强度用规则算，不让模型打分（假精度）：
        #   强 = 读了 2 页以上 + 有联系方式
        #   中 = 读过至少 1 页，且有 2 条以上原文或联系方式
        #   弱 = 其余
        if pages >= 2 and contact:
            strength = "强"
        elif pages >= 1 and (len(facts) >= 2 or contact):
            strength = "中"
        else:
            strength = "弱"

        candidates.append(
            CandidateCard(
                id=item.id,
                name=r.get("name") or "",
                role=r.get("role") or "",
                url=url,
                facts=facts,
                match_reason=(item.match_reason or "").strip(),
                kind=(item.kind or "").strip(),
                contact=contact,
                verdict=verdict,
                checks=item.checks or [],
                gaps=([area_gap] if area_gap else []) + [g.strip() for g in (item.gaps or []) if g.strip()][:3],
                evidence=evidence,
                pages_read=pages,
                evidence_strength=strength,
            )
        )

    # 先给"符合"，再给"证据不足"；同档里证据厚的排前面 ——
    # 用户先看到的应该是"能自己核对得最多"的那张卡
    _srank = {"强": 0, "中": 1, "弱": 2}
    candidates.sort(
        key=lambda c: (0 if c.verdict == "match" else 1, _srank.get(c.evidence_strength, 3))
    )
    return candidates[:top_k], (result.note or "").strip()
