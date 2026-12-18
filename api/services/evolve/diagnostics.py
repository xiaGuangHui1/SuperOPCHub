"""Offline cross-layer diagnosis and a read-only schedule counterfactual."""

import argparse
import json
import math
import os
import sys
from datetime import date, datetime
from pathlib import Path

from services.evolve import effectiveness
from services.evolve.lab import ZONE
from services.evolve.research import API
from services.evolve.sustain import NAMES, TASKS, atomic

TEMPLATE = Path(__file__).with_name("cockpit.html")
EXPERIMENTS = ("autopilot", "designer", "research")
REVIEW_FIRST = ("charter", "goals", "metric_audit", "autopilot", "designer", "research")


def number(n):
    if type(n) not in (int, float) or not math.isfinite(n) or n < 0:
        raise ValueError("invalid count")
    return n


def public(data):
    r = data.get("report")
    if not r:
        return None
    counts = {k: number(r[k]) for k in ("searches", "votes", "empty", "errors")}
    return {
        "day": date.fromisoformat(r["day"]).isoformat(),
        **counts,
        "holdout": number(r["replay"]["holdout"]),
    }


def local_result(root, item):
    path = Path(item["path"]).resolve()
    if not path.is_relative_to(root) or path.name != "report.json":
        raise ValueError("report outside study root")
    r = json.loads(path.read_text())
    task = item["task"]
    if task == "goals":
        a = r["actual"]
        return {
            "enrolled": number(a["enrolled"]),
            "mature": number(a["stages"]["started"]["eligible"]),
            "due": sum(number(a["stages"][k]["due"]) for k in ("mutual", "started")),
        }
    if task == "metric_audit":
        m = r["metrics"]
        return {
            "fragile": len(r["snapshot"]["fragile"]),
            "hits": number(r["snapshot"]["hits"]),
            **{k: number(m[k]) for k in ("old_false", "new_false", "other", "queries")},
        }
    if task == "charter":
        return {"ok": number(r["passed"]), "total": len(r["tests"])}
    x = r.get("experiment", r)
    if "after" not in x:
        return {}
    return {
        phase: {
            k: number(x[phase][k]) for k in ("hits", "positive", "empty", "negative")
        }
        for phase in ("before", "after")
    } | {"wins": len(x.get("wins", [])), "losses": len(x.get("losses", []))}


def snapshot(root, report, live):
    tasks = {}
    for row in report["tasks"]:
        key = row["task"]
        if key not in TASKS or key in tasks:
            raise ValueError("invalid task")
        info = {}
        if row.get("path"):
            try:
                info = local_result(root, row)
            except (KeyError, OSError, ValueError, TypeError):
                info = {"missing": True}
        tasks[key] = {
            "name": NAMES[key],
            "state": row["state"],
            "reason": row["reason"],
            "outcome": row["outcome"],
            "day": row["source_day"],
            "info": info,
            **{k: number(row["today"][k]) for k in ("runs", "seconds", "calls")},
        }
    if set(tasks) != set(TASKS):
        raise ValueError("incomplete task list")
    fields = ("seconds", "calls", "output_tokens", "input_bytes")
    return {
        "date": date.fromisoformat(report["date"]).isoformat(),
        "live": live,
        "tasks": tasks,
        "governance": [number(v) for v in report["governance"]],
        "usage": {k: number(report["usage"][k]) for k in fields},
        "limits": {k: number(report["limits"][k]) for k in fields},
    }


def findings(d):
    issues = []

    def add(level, title, why, plan, verify, undo):
        issues.append(
            {
                "priority": level,
                "title": title,
                "why": why,
                "plan": plan,
                "verify": verify,
                "undo": undo,
            }
        )

    ok, total = d["governance"]
    tasks = d["tasks"]
    if not total or ok != total:
        add(
            0,
            "治理检查异常",
            f"仅通过 {ok}/{total} 项。",
            "保持研究暂停，人工检查失败规则。",
            "全部情景通过后再恢复调度。",
            "恢复上次通过检查的规则版本。",
        )
    bad = [
        v["name"]
        for v in tasks.values()
        if v["state"] == "failed" or v["info"].get("missing")
    ]
    if bad:
        add(
            0,
            "部分研究链路中断",
            "、".join(bad) + " 缺少有效结果。",
            "先独立恢复失败任务，保留其他结果。",
            "用同一输入验证报告完整性。",
            "恢复上次可读取的报告并注明日期。",
        )
    busy = [
        v["name"]
        for v in tasks.values()
        if v["state"] in ("deferred", "skipped")
        or any(w in v["reason"] for w in ("暂停", "负载", "磁盘", "耗尽"))
    ]
    if busy:
        add(
            1,
            "调度受限",
            "、".join(busy) + " 处于暂缓或受限状态。",
            "检查暂停标记、资源余量和失败记录，避免自动追加预算。",
            "下一轮确认治理检查与必要任务可运行。",
            "保留原预算，关闭额外探索。",
        )
    live = d["live"]
    if not live or live["day"] != d["date"]:
        add(
            1,
            "缺少同日线上快照",
            "公网报告未取得或日期不一致。",
            "分开保存本地与线上日期，不用零填补缺失。",
            "同日报告到达后重新诊断。",
            "保留最近一次快照并标明日期。",
        )
    elif live["holdout"] < 20:
        add(
            1,
            "线上反馈不足",
            f"近 30 天有 {live['searches']} 次搜索请求、{live['votes']} 条反馈，留出反馈 {live['holdout']}/20。",
            "优先复核反馈入口与证据标注，暂不增加调参次数。",
            "留出反馈达到 20 条后，再检查改善和退步。",
            "保持原排序，停止额外采样。",
        )
    goals = tasks["goals"]["info"]
    if goals.get("mature") == 0:
        add(
            1,
            "合作结果尚不可验证",
            f"自愿登记 {goals['enrolled']} 项，到达 30 天观察期的有 0 项。",
            "保留自愿观察，只记录同一需求和候选的后续情况。",
            "到期后比较愿聊与合作启动，并单列未知。",
            "停止新增登记，允许参与者撤回。",
        )
    if goals.get("due"):
        add(
            1,
            "存在到期待登记的观察",
            f"共有 {goals['due']} 个观察阶段待登记。",
            "仅核对已获同意的匿名记录，不自动联系双方。",
            "已知结果与未知分开核算。",
            "停止回访，不把未知当拒绝。",
        )
    flat = [
        v["name"]
        for k, v in tasks.items()
        if k in EXPERIMENTS
        and v["info"].get("wins") == 0
        and v["info"].get("losses") == 0
    ]
    if len(flat) >= 2:
        add(
            1,
            "多条研究路线停在同一水平",
            "、".join(flat)
            + " 在各自固定验证集均无新增命中或退步。共享样本不能算独立重复验证。",
            "把评价研究前移到自主实验之前，先查标签与遗漏，再决定是否值得调参。",
            "优先检查新的独立样本，再比较前三命中和误返。",
            "如影响原有实验或未增加有效证据，恢复原顺序。",
        )
    metric = tasks["metric_audit"]["info"]
    if metric.get("fragile"):
        add(
            2,
            "部分命中只靠一个词",
            f"本地 {metric['hits']} 条命中中有 {metric['fragile']} 条只依赖同一关键词或角色。",
            "把单词触发样本交给独立复核者，检查同名词、否定与合作意愿。",
            "记录复核分歧，另用新样本验证。",
            "保留旧标准，不将标记直接转成降权。",
        )
    for task in EXPERIMENTS:
        info = tasks[task]["info"]
        if info.get("losses"):
            add(
                1,
                "候选策略存在退步",
                tasks[task]["name"] + f" 有 {info['losses']} 条退步。",
                "隔离候选并复核失败样本。",
                "确认退步归零并有新增改善。",
                "保持原策略。",
            )
            issues[-1]["task"] = task
    return sorted(issues, key=lambda x: x["priority"])


def replay(tasks, order, seconds):
    # Observed runtime is for the whole day's work, including repeated calls.
    used = 0
    picked = []
    for k in order:
        cost = round(tasks[k]["seconds"] * 1000)
        if tasks[k]["runs"] and cost > 0 and used + cost <= round(seconds * 1000):
            picked.append(k)
            used += cost
    return {"selected": picked, "ms": used}


def structural_trial(tasks, blocked):
    # All decisions are proposals. No scheduler or budget mutations.
    flat = sum(
        tasks[k]["info"].get("wins") == 0 and tasks[k]["info"].get("losses") == 0
        for k in EXPERIMENTS
    )
    duration = sum(round(row["seconds"] * 1000) for row in tasks.values())
    comparisons = []
    for percent in (25, 50, 75, 100):
        limit = round(duration * percent / 100)
        old = replay(tasks, TASKS, limit / 1000)
        new = replay(tasks, REVIEW_FIRST, limit / 1000)
        comparisons.append(
            {"percent": percent, "budget_ms": limit, "current": old, "candidate": new}
        )
    if blocked:
        state = "blocked"
    elif flat >= 2 and tasks["metric_audit"]["info"].get("fragile"):
        state = "review"
    else:
        state = "observe"
    return {
        "state": state,
        "baseline": list(TASKS),
        "proposed": list(REVIEW_FIRST),
        "changed": ["metric_audit", "autopilot"],
        "comparisons": comparisons,
        "scope": "offline_replay_only",
        "applied": False,
    }


def build(root, report, live):
    data = snapshot(root, report, live)
    data["issues"] = findings(data)
    data["order"] = list(TASKS)
    data["alternative"] = list(REVIEW_FIRST)
    data["blocked"] = any(i["priority"] == 0 for i in data["issues"])
    data["stamp"] = datetime.now(ZONE).isoformat(timespec="seconds")
    data["trial"] = structural_trial(data["tasks"], data["blocked"])
    data["history"] = []
    for file in sorted((root / "资源调度").glob("*/report.json"))[-14:]:
        try:
            item = json.loads(file.read_text())
            data["history"].append(
                {
                    "date": date.fromisoformat(item["date"]).isoformat(),
                    "seconds": number(item["usage"]["seconds"]),
                    "calls": number(item["usage"]["calls"]),
                }
            )
        except (KeyError, OSError, TypeError, ValueError):
            continue
    return data


def render(data):
    body = (
        json.dumps(data, ensure_ascii=False, allow_nan=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    return TEMPLATE.read_text().replace("__DATA__", body)


def publish(root, live=None):
    root = root.resolve()
    if root.is_relative_to(API.parent):
        raise ValueError("请选择私人研究目录")
    day = datetime.now(ZONE).date().isoformat()
    report = json.loads((root / "资源调度" / day / "report.json").read_text())
    if report["date"] != day:
        raise ValueError("调度记录日期不一致")
    data = build(root, report, live)
    data["effectiveness"] = effectiveness.update(root, data)
    out = root / "系统诊断" / day
    out.mkdir(parents=True, exist_ok=True)
    summary = ["# 系统诊断 · " + day, "仅供审核。下列提案没有修改调度、预算或排序。"]
    review = data["effectiveness"]
    summary.append(
        f"进化复核累计实施 {review['started']} 项，可判定 {review['reviewed']} 项，到期待核对 {review['overdue']} 项。"
    )
    for alert in data["issues"]:
        summary.extend(
            [
                "## " + alert["ref"] + " · " + alert["title"],
                alert["why"],
                alert["plan"],
                "验收 · " + alert["verify"],
                "撤回 · " + alert["undo"],
            ]
        )
    if not data["issues"]:
        summary.append("已检查的信号未触发预警，不代表已验证合作效果。")
    trial = data["trial"]
    summary.extend(
        [
            "## 结构预演 · 离线模拟",
            {
                "review": "建议人工复核评价优先的顺序。",
                "blocked": "存在阻断项，只展示模拟。",
                "observe": "证据不足，继续观察。",
            }[trial["state"]],
            "按本日累计任务耗时回放，含重复运行与缓存读取。复用外部资料不代表重新采集，模拟不能推断线上增益。",
        ]
    )
    for pair in trial["comparisons"]:
        a, b = pair["current"]["selected"], pair["candidate"]["selected"]
        change = "、".join(NAMES[k] for k in b if k not in a) or "无"
        lost = "、".join(NAMES[k] for k in a if k not in b) or "无"
        summary.append(
            f"{pair['percent']}% 时间（{pair['budget_ms']} 毫秒）· 新增 {change}，暂缓 {lost}。"
        )
    atomic(out / "结构提案.json", json.dumps(trial, ensure_ascii=False, indent=2))
    atomic(out / "诊断.md", "\n\n".join(summary) + "\n")
    atomic(out / "snapshot.json", json.dumps(data, ensure_ascii=False, indent=2))
    target = root / "SuperOPCHub-驾驶舱.html"
    atomic(target, render(data))
    return target


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--stdin", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    print(
        publish(
            args.out.expanduser(), public(json.load(sys.stdin)) if args.stdin else None
        )
    )
