"""建站陪跑模块。

把一个本机 Claude Code skill（`~/.agents/skills/建站/`）翻译成 web 端能跑的形态：
  - `knowledge/` —— 步骤知识（从 skill + 教案**复制**的快照，只读源头不动）
  - `prompts.py` —— 陪跑教练的 system prompt（只取方法论，剔除私有运维）
  - `coach.py`   —— 编排：复用 `services.llm.chat_completion`
"""
