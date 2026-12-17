"""旧版反馈只生成待复核建议，线上排序由 lab 管理。"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from typing import Any

from services.evolve.feedback import (
    FEEDBACK,
    iter_events,
    load_lessons,
    save_pending,
)

#: 一个站被否定多少次、跨多少个不同查询，才认为「它确实不该出现在结果里」
BAD_HOST_THRESHOLD = 2
BAD_HOST_QUERIES = 2


def analyse() -> dict[str, Any]:
    bad_by_host: dict[str, set] = defaultdict(set)
    bad_queries: Counter = Counter()
    wanted: list[dict[str, str]] = []

    for e in iter_events():
        if e.get("ok"):
            continue
        q = (e.get("query") or "").strip()
        h = (e.get("host") or "").strip()
        if q:
            bad_queries[q] += 1
        if h and q:
            bad_by_host[h].add(q)
        if e.get("wanted"):
            wanted.append(
                {"query": q, "wanted": e["wanted"], "reason": e.get("reason", "")}
            )

    block = [h for h, qs in bad_by_host.items() if len(qs) >= BAD_HOST_QUERIES]
    # 同一句话被否定 3 次以上，说明是「理解错了」，不是「这次运气不好」
    parse_suspects = [q for q, n in bad_queries.most_common() if n >= 3]

    return {
        "block_hosts": sorted(block),
        "parse_suspects": parse_suspects,
        "wanted": wanted[-50:],
        "stats": {
            "events": sum(1 for _ in iter_events()),
            "bad_hosts": len(bad_by_host),
            "bad_queries": len(bad_queries),
        },
    }


def build_pending(result: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for w in result["wanted"]:
        items.append(
            {
                "type": "synonym",
                "query": w["query"],
                "proposal": f"用户说「{w['wanted']}」但结果不对 —— 可能要把他的话翻译成站上的写法",
                "needs": "人工确认后写进 lessons.json 的 synonyms",
            }
        )
    for q in result["parse_suspects"]:
        items.append(
            {
                "type": "parse",
                "query": q,
                "proposal": "同一句话被否定 3 次以上，可能是分词或理解错了",
                "needs": "人工看一次这句被切成了什么词",
            }
        )
    return items


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="仅保存候选建议")
    args = ap.parse_args()

    if not FEEDBACK.exists():
        print("还没有反馈数据（data/feedback.jsonl 不存在）。")
        return

    result = analyse()
    lessons = load_lessons()
    current = set(lessons.get("blocked_hosts") or [])
    new_hosts = [h for h in result["block_hosts"] if h not in current]

    print(f"事件 {result['stats']['events']} 条")
    print(
        f"被否定的站 {result['stats']['bad_hosts']} 个，其中待复核的 {len(new_hosts)} 个"
    )
    for h in new_hosts:
        print(f"  - 复核 {h}")
    if result["parse_suspects"]:
        print(
            f"疑似理解错的查询 {len(result['parse_suspects'])} 条：{result['parse_suspects'][:5]}"
        )

    pending = build_pending(result) + [
        {"type": "review_host", "host": h} for h in new_hosts
    ]
    print(f"待你确认的候选规则 {len(pending)} 条 → lessons_pending.json")

    if not args.apply:
        print("\n（干跑，没有写文件。加 --apply 生效）")
        return

    save_pending(pending)
    print(f"已保存 {len(pending)} 条候选，线上规则未变。")


if __name__ == "__main__":
    main()
