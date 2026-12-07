"""把反馈变成规则。

用法（在 api/ 目录）：

    PYTHONPATH=. .venv/bin/python -m services.evolve.evolve           # 干跑，只看会改什么
    PYTHONPATH=. .venv/bin/python -m services.evolve.evolve --apply   # 真写进 lessons.json

自动生效的只有一条（安全、可回滚）：
    同一个站被不同查询否掉 2 次以上 → 进 blocked_hosts

其余（同义词、额外停用词）只生成候选，进 lessons_pending.json 等人确认 ——
因为「私活 = 接单」这种判断错了，会把整批召回带偏，机器自己说了不算。
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List

from services.evolve.feedback import (
    FEEDBACK,
    iter_events,
    load_lessons,
    save_lessons,
    save_pending,
)

#: 一个站被否定多少次、跨多少个不同查询，才认为「它确实不该出现在结果里」
BAD_HOST_THRESHOLD = 2
BAD_HOST_QUERIES = 2


def analyse() -> Dict[str, Any]:
    bad_by_host: Dict[str, set] = defaultdict(set)
    bad_queries: Counter = Counter()
    wanted: List[Dict[str, str]] = []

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
            wanted.append({"query": q, "wanted": e["wanted"], "reason": e.get("reason", "")})

    block = [
        h for h, qs in bad_by_host.items() if len(qs) >= BAD_HOST_QUERIES
    ]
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


def build_pending(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for w in result["wanted"]:
        items.append({
            "type": "synonym",
            "query": w["query"],
            "proposal": f"用户说「{w['wanted']}」但结果不对 —— 可能要把他的话翻译成站上的写法",
            "needs": "人工确认后写进 lessons.json 的 synonyms",
        })
    for q in result["parse_suspects"]:
        items.append({
            "type": "parse",
            "query": q,
            "proposal": "同一句话被否定 3 次以上，可能是分词或理解错了",
            "needs": "人工看一次这句被切成了什么词",
        })
    return items


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真的写入 lessons.json")
    args = ap.parse_args()

    if not FEEDBACK.exists():
        print("还没有反馈数据（data/feedback.jsonl 不存在）。")
        return

    result = analyse()
    lessons = load_lessons()
    current = set(lessons.get("blocked_hosts") or [])
    new_hosts = [h for h in result["block_hosts"] if h not in current]

    print(f"事件 {result['stats']['events']} 条")
    print(f"被否定的站 {result['stats']['bad_hosts']} 个，其中够格拉黑的 {len(new_hosts)} 个")
    for h in new_hosts:
        print(f"  - 拉黑 {h}")
    if result["parse_suspects"]:
        print(f"疑似理解错的查询 {len(result['parse_suspects'])} 条：{result['parse_suspects'][:5]}")

    pending = build_pending(result)
    print(f"待你确认的候选规则 {len(pending)} 条 → lessons_pending.json")

    if not args.apply:
        print("\n（干跑，没有写文件。加 --apply 生效）")
        return

    if new_hosts:
        lessons["blocked_hosts"] = sorted(current | set(new_hosts))
    save_lessons(lessons)
    save_pending(pending)
    print(f"\n已写入：拦黑 {len(lessons['blocked_hosts'])} 个站；候选规则 {len(pending)} 条")


if __name__ == "__main__":
    main()
