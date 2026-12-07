#!/usr/bin/env python3
"""P0 评估集跑分器 —— 搜索 Agent 的回归测试。

用法（在 api/ 目录下）：

    PYTHONPATH=. .venv/bin/python -m evals.run_eval               # 全量 20 条
    PYTHONPATH=. .venv/bin/python -m evals.run_eval --limit 2     # 冒烟，只跑前 2 条
    PYTHONPATH=. .venv/bin/python -m evals.run_eval --only L1-01,L2-01
    PYTHONPATH=. .venv/bin/python -m evals.run_eval --no-rank     # 只测召回，不花钱精排

    # 不重新跑，只用新判分规则重新算某次结果（免费）
    PYTHONPATH=. .venv/bin/python -m evals.run_eval --rescore evals/results/xxx.json

输出：
    控制台摘要 + evals/results/<时间戳>.json（每条用例的完整明细）

指标定义（2026-11-02 修正）：
    L1 命中   候选卡前 3 张里，有人的「角色」或「标签/简介关键词」命中期望
              ⚠️ 只看 role 字段会漏判 —— 池子里 1526 条 role 为空，但标签里有真东西
    L2 通过   最终**候选卡为空**（用户看到的才是结果，hits 不是）
"""
import argparse
import json
import time
import traceback
from datetime import datetime
from pathlib import Path
from statistics import median

from db import records as records_db
from services.search import demand, rank
from services.search.agent import PoolSearcher, run

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases.json"
OUT = HERE / "results"


def load_cases():
    return json.loads(CASES.read_text(encoding="utf-8"))


def pct(n, d):
    return f"{n}/{d}" + (f" ({n / d:.0%})" if d else "")


def is_relevant(cand, case, by_url):
    """判断一张候选卡是否"对得上"需求。

    两级判定：
      1) 候选角色命中 expect_roles
      2) 角色的文字里出现任一 expect_keywords（标签常藏在 description 里）
    """
    rec = by_url.get(cand.get("url") or "", {})
    role = cand.get("role") or rec.get("role") or ""
    if role and role in (case.get("expect_roles") or []):
        return True
    text = f"{rec.get('role') or ''} {rec.get('description') or ''} {cand.get('name') or ''}"
    return any(k.lower() in text.lower() for k in (case.get("expect_keywords") or []))


def judge(row, case, by_url):
    """给一条已跑完的用例打分（只依赖已保存的 rows，可离线重算）。"""
    cands = row.get("candidates") or []
    is_l1 = bool(case.get("expect_roles") or case.get("expect_keywords"))
    if is_l1:
        return {
            "recalled": row.get("recalled"),
            "top3_ok": any(is_relevant(c, case, by_url) for c in cands[:3]),
        }
    # L2：池子里确实没有时，**不能出现 verdict=match 的卡**才算过。
    #     uncertain（证据不足）是允许的 —— 那本身就是"没找到"的诚实表达。
    return {
        "recalled": None,
        "top3_ok": None,
        "empty_ok": not any((c.get("verdict") or "match") == "match" for c in cands),
    }


def summarize(rows, cases_by_id, by_url, rank_on=True):
    def _is_l1(cid: str) -> bool:
        c = cases_by_id[cid]
        return bool(c.get("expect_roles") or c.get("expect_keywords"))

    # ⚠️ 系统错误（模型 402/超时等）不能算进分母 ——
    #    否则一次余额不足就会显示成「召回 0%」，是彻底失真的假信号。
    err = [r for r in rows if r.get("error")]
    l1 = [r for r in rows if _is_l1(r["id"]) and not r.get("error")]
    l2 = [r for r in rows if not _is_l1(r["id"]) and not r.get("error")]
    scored = []
    for r in rows:
        case = cases_by_id[r["id"]]
        s = judge(r, case, by_url)
        r.update(s)
        scored.append(r)

    l1_hit = sum(1 for r in l1 if r.get("top3_ok"))
    l1_rec = sum(1 for r in l1 if r.get("recalled"))
    l2_ok = sum(1 for r in l2 if r.get("empty_ok"))
    secs = [r["seconds"] for r in rows if "seconds" in r]

    print("\n" + "=" * 56)
    print("汇总")
    print("=" * 56)
    if l1:
        print(f"L1 严格角色召回（参考，口径偏窄） {pct(l1_rec, len(l1))}")
        if rank_on:
            print(f"L1 Hit@3（前 3 张候选对得上）    {pct(l1_hit, len(l1))}")
    if l2:
        print(f"L2 空返回（找不到就明说）        {pct(l2_ok, len(l2))}")
    if secs:
        print(f"耗时 中位数 {median(secs):.1f}s  最大 {max(secs):.1f}s")

    misses = [r["id"] for r in l1 if not r.get("top3_ok")] + [
        r["id"] for r in l2 if not r.get("empty_ok")
    ]
    if err:
        kinds = sorted({(r.get("error") or "").split(":")[0] for r in err})
        print(f"⚠️ 系统错误 {len(err)} 条（已排除在分母外）：{kinds}")
        print(f"   {[r['id'] for r in err][:8]}")
    print(f"未达标: {misses if misses else '无'}")
    return {
        "l1_recall": [l1_rec, len(l1)],
        "l1_top3": [l1_hit, len(l1)],
        "l2_empty": [l2_ok, len(l2)],
        "errors": len(err),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="只跑前 N 条（冒烟）")
    ap.add_argument("--only", help="只跑指定 id，逗号分隔")
    ap.add_argument("--no-rank", action="store_true", help="跳过精排，只看召回")
    ap.add_argument(
        "--web",
        action="store_true",
        help="用真实搜索源（SEARCH_PROVIDER，如 baidu）而不是池内召回 —— 这才等于线上路径",
    )
    ap.add_argument("--rescore", help="不重新跑，用新规则重算已保存的结果文件")
    args = ap.parse_args()

    cases = load_cases()
    cases_by_id = {c["id"]: c for c in cases}
    pool = records_db.fetch_all()
    by_url = {r.get("url"): r for r in pool}

    # ── 重算模式：不改代码、不花钱，只重放已存的 rows ──────────────
    if args.rescore:
        data = json.loads(Path(args.rescore).read_text(encoding="utf-8"))
        rows = [r for r in data["rows"] if r["id"] in cases_by_id]
        print(f"重算 {args.rescore}（{len(rows)} 条）")
        summarize(rows, cases_by_id, by_url, rank_on=data.get("rank", True))
        return

    if args.only:
        ids = {s.strip() for s in args.only.split(",") if s.strip()}
        cases = [c for c in cases if c["id"] in ids]
    if args.limit:
        cases = cases[: args.limit]
    if not cases:
        print("没有匹配的用例。")
        return

    role_by_id = {str(r.get("id")): (r.get("role") or "") for r in pool}
    if args.web:
        from services.search.websearch import make_searcher

        searcher = make_searcher()
        print(f"搜索源 {type(searcher).__name__}（线上同款）；本次 {len(cases)} 个用例；精排={'关' if args.no_rank else '开'}\n")
    else:
        searcher = PoolSearcher(pool)
        print(f"池子 {len(pool)} 条；本次 {len(cases)} 个用例；精排={'关' if args.no_rank else '开'}\n")

    rows = []
    for i, c in enumerate(cases, 1):
        print(f"[{i}/{len(cases)}] {c['id']}  {c['demand'][:32]}")
        t0 = time.monotonic()
        rec = {
            "id": c["id"],
            "demand": c["demand"],
            "expect_roles": c["expect_roles"],
            "note": c.get("note", ""),
        }
        try:
            card = demand.make_demand_card(c["demand"])
            hits, tr = run(card, searcher)
            rec["hits"] = len(hits)
            rec["trace_steps"] = len(tr)
            rec["trace"] = tr
            rec["hit_roles"] = [role_by_id.get(str(h.get("id")), "") for h in hits]
            rec["recalled"] = (
                any(r in c["expect_roles"] for r in rec["hit_roles"])
                if c["expect_roles"]
                else None
            )
            if hits and not args.no_rank:
                cands, note = rank.rank_candidates(card, hits[:20])
                rec["candidates"] = [
                    {
                        "name": x.name,
                        "role": x.role,
                        "url": x.url,
                        "verdict": getattr(x, "verdict", "match"),
                    }
                    for x in cands
                ]
                rec["rank_note"] = note
            else:
                rec["candidates"] = []
        except Exception as e:  # 一条挂了不能拖死整轮
            rec["error"] = f"{type(e).__name__}: {e}"
            traceback.print_exc()
        rec["seconds"] = round(time.monotonic() - t0, 1)
        rows.append(rec)

    summary = summarize(rows, cases_by_id, by_url, rank_on=not args.no_rank)

    # ── 落盘 ──────────────────────────────────────────────
    OUT.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = OUT / f"{stamp}.json"
    path.write_text(
        json.dumps(
            {
                "at": stamp,
                "pool": len(pool),
                "rank": not args.no_rank,
                "summary": summary,
                "rows": rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\n明细已存到 {path.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()
