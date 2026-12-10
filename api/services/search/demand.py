"""需求卡 —— 把用户的一句话（可能还带一个网址）变成一张「我要找什么样的人」的卡。

设计稿：~/私人/思考/项目/SuperOPCHub-搜索设计-v1.md

⭐ 关键设计：卡上的「依据」，**用户说的话由代码回填、不让 LLM 生成** —— 这样它永远是真的。
   （从站里摘的 `signals` 只能由 LLM 摘，所以那条 prompt 上写死了"只写读到的"。）

⚠️ 读站失败**不是错误**，是要降级：退回"只用他说的话"，并把失败原因摊在卡上给用户看。
   实测读站成功率只有 ~56%，这条路会经常走 —— 不能吞掉原因。
"""

from models.schemas import DemandCard, DemandCardFromSite, DemandCardOut, SiteEvidence
from services.llm import structured_completion
from services.search import prompts, readsite

MAX_INPUT_CHARS = 2000


def _structured(messages, model, base_tokens: int = 2000):
    """结构化输出 + 截断自动重试。

    ⚠️ DeepSeek 在 max_tokens 用尽时不会报"超长"，而是返回半截 JSON，
       instructor 抛 "The output is incomplete due to a max_tokens length limit"。
       复盘：默认值 1024 是给一句话需求的，用户输入一大段就直接截断。
       这里把基础额度提到 2000，撞上截断再翻倍重试一次。
    """
    try:
        return structured_completion(
            messages=messages,
            response_model=model,
            temperature=0.2,
            max_tokens=base_tokens,
            max_retries=1,
        )
    except Exception as e:
        if "max_tokens" in str(e).lower():
            return structured_completion(
                messages=messages,
                response_model=model,
                temperature=0.2,
                max_tokens=base_tokens * 2,
                max_retries=1,
            )
        raise


def _from_text_only(typed: str) -> DemandCardOut:
    """只用他说的话出一张卡。"""
    card = _structured(
        [
            {"role": "system", "content": prompts.DEMAND_CARD_SYSTEM},
            {"role": "user", "content": typed},
        ],
        DemandCard,
        base_tokens=2000,
    )
    return DemandCardOut(
        target=(card.target or "").strip(),
        keywords=[k.strip() for k in (card.keywords or []) if k.strip()][:6],
        # ⚠️ 不可验证的约束不许当硬条件：站上永远查不到的（"能长期合作""靠谱"），
        #    放进 must 会让所有候选都变成"证据不足"。降级到 verify，只做提示。
        must=[c for c in (card.must or []) if getattr(c, "checkable", True)],
        verify=[c for c in (card.must or []) if not getattr(c, "checkable", True)]
        + list(card.verify or []),
        prefer=card.prefer or [],
        exclude=card.exclude or [],
        ask=[a.strip() for a in (card.ask or []) if a.strip()][:2],
        search_hints=[h.strip() for h in (card.search_hints or []) if h.strip()][:4],
        evidence_from_text=typed,  # ⭐ 代码回填，不是 LLM 写的
    )


def make_demand_card(text: str) -> DemandCardOut:
    """一句话（可带网址）→ 需求卡。

    ⚠️ 这一步**不落库** —— 用户确认之前，什么都不存。
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("输入不能为空")
    text = text[:MAX_INPUT_CHARS]

    url = readsite.find_url(text)
    if not url:
        return _from_text_only(text)

    # 他粘了网址：把网址从原话里摘掉，剩下的才是"他真正说的"
    typed = readsite.strip_url(text, url)
    read = readsite.read_site(url)

    # ── 读不到 → 降级，但把原因摊开 ──────────────────────
    if not read.ok:
        if not typed:
            # 只贴了个读不到的网址，没别的话可说 —— 直说，别硬编一张卡
            return DemandCardOut(
                target="没读出来 —— 换个地址，或者直接说你要找谁",
                keywords=[],
                evidence_from_text="",
                evidence_from_site=SiteEvidence(url=url, read_ok=False, error=read.error),
            )
        card = _from_text_only(typed)
        card.evidence_from_site = SiteEvidence(url=url, read_ok=False, error=read.error)
        return card

    # ── 读到了 → 让它判断这站是谁的，再出卡 ──────────────
    payload = (
        f"用户说的话：\n{typed or '（他什么都没说，只贴了这个网址）'}\n\n"
        f"网址：{read.url}\n标题：{read.title or '（无标题）'}\n\n"
        f"站上读到的正文（可能夹着导航、页脚之类的杂讯，"
        f"你要从里面读出这个人实际做过什么）：\n{read.text}"
    )
    result = _structured(
        [
            {"role": "system", "content": prompts.DEMAND_CARD_FROM_SITE_SYSTEM},
            {"role": "user", "content": payload},
        ],
        DemandCardFromSite,
        base_tokens=2400,
    )

    return DemandCardOut(
        target=(result.target or "").strip(),
        keywords=[k.strip() for k in (result.keywords or []) if k.strip()][:6],
        # 同上：不可验证的约束降级到 verify
        must=[c for c in (result.must or []) if getattr(c, "checkable", True)],
        verify=[c for c in (result.must or []) if not getattr(c, "checkable", True)]
        + list(result.verify or []),
        prefer=result.prefer or [],
        exclude=result.exclude or [],
        ask=[a.strip() for a in (result.ask or []) if a.strip()][:2],
        search_hints=[h.strip() for h in (result.search_hints or []) if h.strip()][:4],
        evidence_from_text=typed,
        evidence_from_site=SiteEvidence(
            url=read.url,
            title=read.title,
            reading=(result.reading or "").strip(),
            signals=[s.strip() for s in (result.signals or []) if s.strip()][:4],
            read_ok=True,
        ),
    )
