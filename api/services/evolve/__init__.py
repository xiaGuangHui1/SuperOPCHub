"""自进化（self-evolving agent）—— 反馈 → 归因 → 沉淀成「可验证的工件」。

为什么不是「让模型自己改提示词」：

    模型改提示词，改完没人能证明它变好了还是变坏了 —— 那是幻觉式进化。
    能自动学的，只有**可验证、可回滚**的东西：

        synonyms        同义词/别名（用户说「私活」，站上写「接单」）
        blocked_hosts   明确不对的站（同一个站被否 2 次以上）
        muted_hosts     暂时降权的站

    需要人拍板的，进 lessons_pending.json，等确认后才生效。

数据流：

    POST /api/feedback        ← 前端「对 / 不对」按钮
        ↓
    data/feedback.jsonl       原始事件，只追加不改
        ↓
    services/evolve/evolve.py 归因 + 生成候选规则
        ↓
    data/lessons.json         已生效的规则（查询时读它）
    data/lessons_pending.json 待人工确认的候选
"""
