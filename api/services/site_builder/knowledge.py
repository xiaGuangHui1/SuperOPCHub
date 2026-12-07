"""建站陪跑 —— 知识读取层。

知识是**复制件**：源头在 `~/.agents/skills/建站/SKILL.md` 与
`~/Public/03-营销/产出/教案/`。改内容请改源头后重新复制，
出处与约定写在 `knowledge/steps.json` 的 `_meta` 里。

每次现读、不缓存：文件极小，且方便改完 JSON 后刷新即生效。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

STEPS_FILE = Path(__file__).resolve().parent / "knowledge" / "steps.json"


def load_steps_document() -> dict[str, Any]:
    """读整个 {_meta, steps} 文档。"""
    try:
        raw = STEPS_FILE.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise RuntimeError(f"步骤知识文件缺失：{STEPS_FILE}") from e
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"步骤知识不是合法 JSON（{STEPS_FILE}）：{e}") from e


def list_steps() -> list[dict[str, Any]]:
    """按 order 排好序的步骤列表。"""
    steps = load_steps_document().get("steps", [])
    return sorted(steps, key=lambda s: s.get("order", 0))


def get_step(step_id: str) -> dict[str, Any] | None:
    """按 id 取一步；没有则返回 None。"""
    return next((s for s in list_steps() if s.get("id") == step_id), None)
