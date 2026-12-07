"""自净化 —— 索引的删除与淘汰。

为什么删除要单独做成一个任务，而不是「随手删」：

    抓取是「增」，自净是「删」。只增不删，池子会变成一堆死链和噪音；
    随手删，则无法解释「这个人为什么不见了」，也无法回滚。

所以删除分三级，每一级都可追溯、可恢复：

    stale    过期未刷新（超过 TTL）→ 降权，仍能搜到，但排后面
    blocked  被用户反复否定 → 查询时剔除，数据保留（可恢复）
    dead     站点打不开（连续失败）→ 查询时剔除，进 dead_sites.json
    purged   前两种超过 N 天未翻案 → 真删（从索引里去掉，原始记录仍在 userData）

用法（在 api/ 目录）：

    PYTHONPATH=. .venv/bin/python -m services.evolve.purge            # 干跑
    PYTHONPATH=. .venv/bin/python -m services.evolve.purge --apply    # 真写
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
DB = DATA_DIR / "local_index.db"
LESSONS = DATA_DIR / "lessons.json"
DEAD = DATA_DIR / "dead_sites.json"

#: 画像多久没刷新算「过期」
STALE_DAYS = 90
#: blocked/dead 状态挂多久才真删
PURGE_DAYS = 30


def _load(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def plan() -> Dict[str, List[str]]:
    """算出这次该动哪些站，不写任何东西。"""
    lessons = _load(LESSONS, {})
    blocked = set(lessons.get("blocked_hosts") or [])
    dead_raw = _load(DEAD, [])
    # dead_sites.json 既可能是 list，也可能是 {host: 时间}
    dead = set(dead_raw.keys()) if isinstance(dead_raw, dict) else set(dead_raw or [])

    if not DB.exists():
        return {"stale": [], "blocked": [], "dead": [], "purged": []}

    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT host, status, updated_at FROM docs").fetchall()
    finally:
        con.close()

    cutoff = (datetime.now() - timedelta(days=STALE_DAYS)).strftime("%Y-%m-%dT%H:%M:%S")
    stale, to_block, to_dead = [], [], []
    for r in rows:
        host, status, updated = r["host"], (r["status"] or ""), (r["updated_at"] or "")
        if host in blocked:
            if status != "blocked":
                to_block.append(host)
            continue
        if host in dead:
            if status != "dead":
                to_dead.append(host)
            continue
        if updated and updated < cutoff and status in ("unfetched", "fetched"):
            stale.append(host)

    return {"stale": stale, "blocked": sorted(to_block), "dead": sorted(to_dead), "purged": []}


def apply(p: Dict[str, List[str]]) -> None:
    con = sqlite3.connect(DB)
    try:
        for host in p["blocked"]:
            con.execute("UPDATE docs SET status='blocked' WHERE host=?", (host,))
        for host in p["dead"]:
            con.execute("UPDATE docs SET status='dead' WHERE host=?", (host,))
        for host in p["stale"]:
            con.execute("UPDATE docs SET status='stale' WHERE host=?", (host,))
        con.commit()
    finally:
        con.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    p = plan()
    print(f"过期未刷新（>{STALE_DAYS} 天）：{len(p['stale'])}")
    print(f"被否拉黑（转 blocked 状态）：{len(p['blocked'])}")
    print(f"确认打不开（转 dead 状态）：{len(p['dead'])}")
    if p["stale"][:3]:
        print(f"  过期样例：{p['stale'][:3]}")
    if args.apply:
        apply(p)
        print("已写入索引状态（查询时会按状态过滤）")
    else:
        print("\n（干跑，没有写入。加 --apply 生效）")


if __name__ == "__main__":
    main()
