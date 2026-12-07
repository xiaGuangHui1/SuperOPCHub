"""建站陪跑的编排层。

对标 `services/extraction.py` 的薄封装写法：只做「组装 messages → 调 LLM → 兜错」，
业务逻辑在 `prompts.py`，知识在 `knowledge/`。

服务端**无状态**：对话历史由前端放在请求里传进来，后端不落库
（与 `/api/chat-v2` 一致）。只取最近 MAX_HISTORY 条，防止 token 无限膨胀。
"""

from __future__ import annotations

from typing import Any, Sequence

from services.llm import chat_completion
from services.site_builder import prompts

# 服务端只看最近这么多条，更早的由前端自己留着
MAX_HISTORY = 12


def reply_for_step(step: dict[str, Any], messages: Sequence[Any]) -> str:
    """针对「当前这一步」生成教练回复。

    :param step: steps.json 里的一步
    :param messages: 带 .role / .content 的消息对象序列（Pydantic ChatMessage）
    :raises RuntimeError: LLM 返回空内容
    """
    history = [
        {"role": m.role, "content": m.content}
        for m in messages
        if (m.content or "").strip()
    ][-MAX_HISTORY:]

    reply = chat_completion(
        messages=[
            {"role": "system", "content": prompts.build_coach_system(step)},
            *history,
        ],
        temperature=0.4,
        max_tokens=900,
    )

    if not reply.strip():
        raise RuntimeError("LLM 返回了空内容")
    return reply
