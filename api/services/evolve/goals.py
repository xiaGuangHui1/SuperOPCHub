"""Goal research: isolated simulations and optional local longitudinal observations."""

import argparse
import json
import os
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from services.evolve.lab import ZONE
from services.evolve.metric_audit import ask, cached
from services.evolve.research import API, save

PROMPT = """你是 SuperOPCHub 的目标研究者。创始人希望需求匹配更精准，减少无效沟通，让合作更高效。产品只帮助找人，不追踪站外活动、不抽佣、不控制交易。你没有改变目标的权限。
输入只有研究问题和观察定义。没有数据，不得编造或比较任何方案的结果。分析相关性、双方愿意继续沟通、实际开始合作的区别。提出可证伪的方向，质疑只追求合作数的副作用。三项假设依次研究初步合适与沟通、沟通与合作、初步合适与每次合作的沟通成本。只返回 JSON，字段 goal 为建议目标，proxy 为最容易被优化歪的指标，guardrail 为保护双方的约束，experiment 为未来的对照实验和停止条件，hypotheses 为三项对象数组，每项 claim、alternative、refute 分别是可证伪假设、混杂解释、什么证据会推翻假设。每个值用150字以内中文。"""
# Counterexamples to optimizing a single stage. Columns share one denominator.
SCENARIOS = [
    {"name": "A", "needs": 100, "fit": 85, "mutual": 25, "started": 8, "minutes": 1500},
    {
        "name": "B",
        "needs": 100,
        "fit": 65,
        "mutual": 50,
        "started": 12,
        "minutes": 1200,
    },
    {
        "name": "C",
        "needs": 100,
        "fit": 70,
        "mutual": 40,
        "started": 15,
        "minutes": 3000,
    },
]
INPUT = {
    "观察单位": "一项需求的首位候选。联系前记录初步合适度，7天内双方明确愿意继续沟通，30天内双方确认开始实质任务。另记需求方为该候选投入的累计沟通分钟。",
    "现状": "角色或关键词命中不代表愿意接单，站外结果未采集。未知不得记作拒绝。",
}
STATES = ("yes", "no", "unknown")
DAYS = {"mutual": 7, "started": 30}


def validate(p):
    keys = ("goal", "proxy", "guardrail", "experiment")

    def check(obj, names):
        if not isinstance(obj, dict) or any(
            not isinstance(obj.get(k), str) or not 0 < len(obj[k].strip()) <= 600
            for k in names
        ):
            raise ValueError("invalid research output")

    check(p, keys)
    if any(
        letter in json.dumps(p, ensure_ascii=False)
        for letter in ("方案A", "方案B", "方案C", "A方案", "B方案", "C方案")
    ):
        raise ValueError("unsupported scenario comparison")
    if not isinstance(p.get("hypotheses"), list) or len(p["hypotheses"]) != 3:
        raise ValueError("three hypotheses required")
    for h in p["hypotheses"]:
        check(h, ("claim", "alternative", "refute"))


def simulate(groups=SCENARIOS):
    for r in groups:
        if (
            r["needs"] <= 0
            or r["minutes"] <= 0
            or any(not 0 <= r[k] <= r["needs"] for k in ("fit", "mutual", "started"))
        ):
            raise ValueError("invalid synthetic group")
    return {
        k: max(
            groups,
            key=lambda r: (
                r[k if k != "per_hour" else "started"]
                / r["minutes" if k == "per_hour" else "needs"]
            ),
        )["name"]
        for k in ("fit", "mutual", "started", "per_hour")
    }


def today():
    return datetime.now(ZONE).date()


def connect(root):
    db = sqlite3.connect(root / "observations.sqlite")
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS observations(
    token TEXT PRIMARY KEY, enrolled TEXT NOT NULL, fit TEXT NOT NULL,
    mutual TEXT, started TEXT, minutes INTEGER)""")
    return db


def enroll(db, fit, day):
    if fit not in STATES:
        raise ValueError("invalid fit")
    token = secrets.token_hex(12)
    with db:
        db.execute(
            "INSERT INTO observations(token,enrolled,fit) VALUES(?,?,?)",
            (token, day.isoformat(), fit),
        )
    return token


def follow(db, token, stage, value, day, minutes=None):
    if stage not in DAYS or value not in STATES:
        raise ValueError("invalid observation")
    if minutes is not None and (
        stage != "started" or type(minutes) is not int or not 0 <= minutes <= 43200
    ):
        raise ValueError("minutes must be a 30-day total")
    with db:
        row = db.execute(
            "SELECT enrolled FROM observations WHERE token=?", (token,)
        ).fetchone()
        if not row or (day - datetime.fromisoformat(row[0]).date()).days < DAYS[stage]:
            raise ValueError("记录不存在或尚未到回访时间")
        sql = (
            "UPDATE observations SET mutual=? WHERE token=? AND mutual IS NULL"
            if stage == "mutual"
            else "UPDATE observations SET started=?,minutes=? WHERE token=? AND started IS NULL"
        )
        values = (value, token) if stage == "mutual" else (value, minutes, token)
        if db.execute(sql, values).rowcount != 1:
            raise ValueError("该阶段已登记")


def count(rows, stage):
    yes = sum(r[stage] == "yes" for r in rows)
    no = sum(r[stage] == "no" for r in rows)
    n = len(rows)
    missing = n - yes - no
    return {
        "eligible": n,
        "yes": yes,
        "no": no,
        "unknown": missing,
        "known_rate": yes / (yes + no) if yes + no else None,
        "bounds": [yes / n, (yes + missing) / n] if n else None,
    }


def analyze(rows, day):
    def mature(r, stage):
        return (day - datetime.fromisoformat(r["enrolled"]).date()).days >= DAYS[stage]

    cohort = {k: [r for r in rows if mature(r, k)] for k in DAYS}
    report = {"enrolled": len(rows), "stages": {}, "relations": []}
    for k, pool in cohort.items():
        report["stages"][k] = {
            **count(pool, k),
            "waiting": len(rows) - len(pool),
            "due": sum(r[k] is None for r in pool),
        }
    for source, target in (
        ("fit", "mutual"),
        ("mutual", "started"),
        ("fit", "started"),
    ):
        pool = cohort[target]
        groups = {
            v: count([r for r in pool if (r[source] or "unknown") == v], target)
            for v in STATES
        }
        a, b = groups["yes"]["bounds"], groups["no"]["bounds"]
        delta = [a[0] - b[1], a[1] - b[0]] if a and b else None
        report["relations"].append(
            {"from": source, "to": target, "groups": groups, "gap_bounds": delta}
        )
    complete = [
        r
        for r in cohort["started"]
        if r["minutes"] is not None and r["started"] in ("yes", "no")
    ]

    def burden(group):
        minutes = sum(r["minutes"] for r in group)
        started = sum(r["started"] == "yes" for r in group)
        return {
            "complete": len(group),
            "minutes": minutes,
            "starts": started,
            "minutes_per_start": minutes / started if started else None,
        }

    report["burden"] = burden(complete)
    report["by_fit"] = {
        state: burden([r for r in complete if r["fit"] == state]) for state in STATES
    }
    return report


def possible_links(n, source, target):
    # Extreme 2x2 tables with identical marginal totals.
    if not 0 < source < n or not 0 <= target <= n:
        raise ValueError("invalid margins")
    return [
        {"both": k, "given_yes": k / source, "given_no": (target - k) / (n - source)}
        for k in (max(0, source + target - n), min(source, target))
    ]


NAMES = {
    "fit": "初看合适",
    "mutual": "7 天内双方愿继续沟通",
    "started": "30 天内开始合作",
}


def markdown(report):
    p = report["proposal"]
    actual = report["actual"]
    lines = [
        "# SuperOPCHub 目标研究 · " + report["date"],
        "## 真实观察",
        f"本地自愿登记 {actual['enrolled']} 项。未收集站外聊天、人员身份或交易信息。",
    ]
    if not actual["enrolled"]:
        lines.append(
            "目前没有可关联的真实记录。无法判断更高的匹配率是否对应更多有效沟通或合作。"
        )
    for stage, r in actual["stages"].items():
        lines.append(
            f"{NAMES[stage]} · 到期 {r['eligible']}，是 {r['yes']}，否 {r['no']}，未知 {r['unknown']}，未到期 {r['waiting']}。"
        )
    for rel in actual["relations"]:
        gap = rel["gap_bounds"]
        value = (
            f"{100 * gap[0]:.1f} 至 {100 * gap[1]:.1f} 个百分点"
            if gap
            else "缺乏可比较的两组"
        )
        lines.append(NAMES[rel["from"]] + " → " + NAMES[rel["to"]] + " · " + value)
    b = actual["burden"]
    if b["complete"]:
        value = f"{b['minutes_per_start']:.1f} 分钟" if b["starts"] else "无法计算"
        lines.append(
            f"有完整耗时和结果的 {b['complete']} 项共用 {b['minutes']} 分钟，按实际开始合作数摊分为 {value}。"
        )
        for label, state in zip(
            ("初看合适", "初看不合适", "初看未知"), STATES, strict=True
        ):
            entry = actual["by_fit"][state]
            rate = entry["minutes_per_start"]
            value = "缺少完整记录或没有合作" if rate is None else f"{rate:.1f} 分钟"
            lines.append(
                f"{label} · 完整记录 {entry['complete']} 项，开始合作 {entry['starts']} 项，分摊耗时 {value}。"
            )
    lines.extend(
        [
            "差值比较前一阶段明确为是和明确为否的组。后一阶段未知值按最不利和最有利两种情况计算。这是缺失值范围，不是置信区间。自愿登记有选择偏差，不能推出因果关系。",
            "## 模型提出的目标（待人审核）",
            p["goal"],
            "容易误导的指标 · " + p["proxy"],
            "保护双方 · " + p["guardrail"],
            "## 目标冲突实验（全部数字为虚构）",
            "| 方案 | 需求数 | 初看合适 | 双方愿聊 | 开始合作 | 沟通分钟 | 每次合作分摊分钟 |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for x in SCENARIOS:
        lines.append(
            f"| {x['name']} | {x['needs']} | {x['fit']} | {x['mutual']} | {x['started']} | {x['minutes']} | {x['minutes'] / x['started']:.1f} |"
        )
    w = report["winners"]
    lines.extend(
        [
            f"只看初筛选 {w['fit']}，只看双方愿聊选 {w['mutual']}，只看合作率选 {w['started']}，按单位沟通时间内的合作数选 {w['per_hour']}。这些情景用于揭示目标冲突，不预测业务效果。",
            "## 相同总数可以隐藏相反的关系（模拟）",
            "假设 100 个需求中 60 个初看合适，50 个双方愿聊。",
        ]
    )
    for x in report["links"]:
        lines.append(
            f"若二者重合 {x['both']} 个，初看合适组的愿聊率是 {x['given_yes']:.1%}，初看不合适组是 {x['given_no']:.1%}。"
        )
    lines.append("所以要追踪同一次需求和同一候选。记录站点点击不能替代双方意愿。")
    for i, h in enumerate(p["hypotheses"], 1):
        lines.extend(
            [
                f"## 假设 {i} · " + h["claim"],
                "替代解释 · " + h["alternative"],
                "反证办法 · " + h["refute"],
            ]
        )
    lines.extend(
        [
            "## 模型建议的后续实验（尚未执行）",
            p["experiment"],
            "## 首轮观察约定",
            "每项需求仅记录首次搜索的首位候选，联系前登记初步判断，不因后来换人而改写。首位候选不存在的需求留在原检索覆盖统计里，不纳入本组。",
            "第 7 天核对双方是否明确愿意继续沟通，第 30 天核对是否已经开始具体协作任务。各阶段独立记录，仅有单方意愿、未得到答复或无可靠证据均记未知。已明确拒绝才算沟通意愿为否。沟通时间为该需求方前 30 天为此候选投入的累计分钟，可省略。",
            "只登记自愿提供且允许研究使用的结果，不主动联系任何人。不得将未知记作不合作，不根据拒绝合作降低个人排名。",
        ]
    )
    return "\n\n".join(lines).replace("|\n\n|", "|\n|") + "\n"


def research(root, db, call=ask):
    response, new = cached(root / "cache", PROMPT, INPUT, call, validate)
    day = today()
    observed = analyze(
        db.execute(
            "SELECT enrolled,fit,mutual,started,minutes FROM observations"
        ).fetchall(),
        day,
    )
    report = {
        "date": day.isoformat(),
        "model": response["model"],
        "proposal": response["data"],
        "actual": observed,
        "synthetic": SCENARIOS,
        "winners": simulate(),
        "links": possible_links(100, 60, 50),
        "status": "review_only",
    }
    folder = root / day.isoformat()
    folder.mkdir(exist_ok=True)
    save(folder, "report.json", json.dumps(report, ensure_ascii=False, indent=2))
    save(folder, "复盘.md", markdown(report))
    return {"path": str(folder), "new_call": new}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("research")
    subs.add_parser("due")
    start = subs.add_parser("enroll")
    start.add_argument("fit", choices=STATES)
    start.add_argument("--consent", action="store_true", required=True)
    update = subs.add_parser("follow")
    update.add_argument("token")
    update.add_argument("stage", choices=DAYS)
    update.add_argument("value", choices=STATES)
    update.add_argument("--minutes", type=int)
    subs.add_parser("withdraw").add_argument("token")
    args = parser.parse_args()
    os.umask(0o077)
    root = args.out.expanduser().resolve()
    if root.is_relative_to(API.parent.resolve()):
        parser.error("请选择源码仓库外的私人目录")
    root.mkdir(exist_ok=True, parents=True)
    with closing(connect(root)) as db:
        day = today()
        if args.action == "research":
            print(json.dumps(research(root, db), ensure_ascii=False))
        elif args.action == "enroll":
            print(enroll(db, args.fit, day))
        elif args.action == "follow":
            follow(db, args.token, args.stage, args.value, day, args.minutes)
            print("已记录")
        elif args.action == "withdraw":
            with db:
                if (
                    db.execute(
                        "DELETE FROM observations WHERE token=?", (args.token,)
                    ).rowcount
                    != 1
                ):
                    parser.error("未找到记录")
            print("记录已撤回，下次统计排除。历史汇总未回写。")
        else:
            for r in db.execute("SELECT * FROM observations"):
                age = (day - datetime.fromisoformat(r["enrolled"]).date()).days
                for k, d in DAYS.items():
                    if r[k] is None and age >= d:
                        print(r["token"], k, age)


if __name__ == "__main__":
    main()
