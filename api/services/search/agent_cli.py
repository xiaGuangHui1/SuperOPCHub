"""搜索 Agent 的本地试跑脚本（不经过 API）。

用法：
    # 池内向量召回（默认）
    PYTHONPATH=. .venv/bin/python -m services.search.agent_cli "找一个做小程序的前端"

    # 真·Web 搜索（需要先配搜索 API key）
    PYTHONPATH=. .venv/bin/python -m services.search.agent_cli --web "找一个做小程序的前端"

搜索供应商由环境变量决定：
    SEARCH_PROVIDER=bocha | tavily
    BOCHA_API_KEY=... / TAVILY_API_KEY=...
"""

import sys

from db import records as records_db
from services.search import demand, rank
from services.search.agent import PoolSearcher, run


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--web"]
    use_web = "--web" in sys.argv[1:]
    text = " ".join(args).strip() or "找一个会做小程序的前端，最好接过私活"

    print(f"\n=== 输入 ===\n{text}")

    card = demand.make_demand_card(text)
    print(f"\n=== 需求卡 ===\n要找的人：{card.target}\n关键词：{'、'.join(card.keywords)}")

    if use_web:
        from services.search.websearch import make_searcher

        try:
            searcher = make_searcher()
        except Exception as e:
            print(f"\n❌ 搜索工具初始化失败：{e}")
            return
        print(f"\n=== 搜索源 ===\nWeb 搜索（{type(searcher).__name__}）")
    else:
        searcher = PoolSearcher(records_db.fetch_all())
        print(f"\n=== 搜索源 ===\n池内召回（{len(searcher.records)} 条）")

    hits, trace = run(card, searcher)
    print("\n=== 轨迹 ===")
    for line in trace:
        print(" ", line)
    if not trace:
        print("  （没有任何动作）")

    print(f"\n=== 命中 ===\n{len(hits)} 条")

    if not hits:
        print("  （没有命中任何人）")
        return

    candidates, note = rank.rank_candidates(card, hits[:20])
    print(f"\n=== 候选卡（{len(candidates)} 张）===")
    for c in candidates:
        print(f"\n  [{c.name}] {c.role}")
        print(f"  为什么对上：{c.match_reason}")
        for f in c.facts:
            print(f"    · {f}")
        if c.url:
            print(f"  {c.url}")
    if note:
        print(f"\n  说明：{note}")


if __name__ == "__main__":
    main()
