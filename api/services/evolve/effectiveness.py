"""Private longitudinal review of diagnostic proposals. Never applies a proposal."""

import argparse
import fcntl
import hashlib
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from services.evolve.lab import ZONE
from services.evolve.research import API
from services.evolve.sustain import atomic

LABELS = {
    "open": "待决定",
    "accept": "已采纳",
    "reject": "未采纳",
    "start": "验证中",
    "withdraw": "已撤回",
    "unknown": "证据不足",
    "met": "达到预期",
    "miss": "未达预期",
    "harm": "出现退步",
}
VERDICTS = ("met", "miss", "harm")


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def register(rows, snap):
    day = date.fromisoformat(snap["date"]).isoformat()
    for issue in snap["issues"]:
        # Keep repeated alerts in one episode. Reopening requires an explicit retry.
        method = digest(
            [issue.get("task")]
            + [issue[k] for k in ("title", "plan", "verify", "undo")]
        )[:16]
        row = next((r for r in reversed(rows) if r["method"] == method), None)
        if row is None:
            row = {
                "id": f"E{len(rows) + 1:04}",
                "method": method,
                "days": [],
                "proposal": issue,
                "events": [{"type": "open", "at": snap["stamp"]}],
            }
            rows.append(row)
        if day >= row["events"][0]["at"][:10] and day not in row["days"]:
            row["days"].append(day)
        issue["ref"] = row["id"]


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def assess(rows, events, evidence, now):
    spec, start = events[1:3]
    require(
        evidence["trial"] == start["trial"] and evidence["metric"] == spec["metric"],
        "实验编号或指标不匹配",
    )
    observed = datetime.fromisoformat(evidence["observed"])
    require(
        observed.tzinfo and datetime.fromisoformat(start["at"]) <= observed <= now,
        "结果必须来自实施后，时间需包含时区",
    )
    require(evidence["independent"] is True, "需确认独立样本，禁止模拟或训练集回放")
    cases = evidence["cases"]
    require(isinstance(cases, dict) and cases, "需要匿名配对样本")
    used = {k for row in rows for e in row["events"] for k in e.get("samples", [])}
    samples = {}
    wins = losses = 0
    for key, pair in cases.items():
        require(
            key.strip()
            and isinstance(pair, list)
            and len(pair) == 2
            and all(type(x) is int and x in (0, 1) for x in pair),
            "样本应为原方案与新方案的 0/1 配对",
        )
        token = digest(key.strip())
        require(token not in used, "样本重复")
        used.add(token)
        samples[token] = pair
        wins += pair == [0, 1]
        losses += pair == [1, 0]
    n = len(samples)
    require(n >= spec["minimum"], "样本不足，继续观察或登记未知")
    if losses > spec["max_losses"] or losses > wins:
        result = "harm"
    elif (wins - losses) * 100 >= n * spec["gain"]:
        result = "met"
    else:
        result = "miss"
    return {
        "type": result,
        "samples": samples,
        "wins": wins,
        "losses": losses,
        "observed": evidence["observed"],
        "evidence": digest(evidence),
    }


def change(rows, key, action, now, **args):
    row = next((r for r in rows if r["id"] == key), None)
    require(row, "找不到建议")
    events = row["events"]
    state = events[-1]["type"]
    allowed = {
        "open": ("accept", "reject"),
        "accept": ("start", "withdraw"),
        "start": ("review", "unknown", "withdraw"),
    }
    require(action in allowed.get(state, ("retry",)), "无效状态转换")
    event = {"at": now.isoformat(timespec="seconds"), "type": action}
    require(now >= datetime.fromisoformat(events[-1]["at"]), "事件时间倒序")
    if action == "accept":
        require(
            args["metric"].strip()
            and 1 <= args["gain"] <= 100
            and args["minimum"] > 0
            and args["max_losses"] >= 0
            and 1 <= args["days"] <= 3650,
            "请检查预先登记的指标、门槛和期限",
        )
        event.update(
            {k: args[k] for k in ("metric", "gain", "minimum", "max_losses", "days")}
        )
    elif action == "start":
        trial = args["trial"].strip()
        require(
            trial
            and not any(e.get("trial") == trial for r in rows for e in r["events"]),
            "需提供唯一的实施记录编号",
        )
        event.update(
            trial=trial,
            due=(now.date() + timedelta(days=events[1]["days"])).isoformat(),
        )
    elif action == "review":
        event.update(assess(rows, events, args["evidence"], now))
    else:
        require(args["reason"].strip(), "需要理由")
        event["reason"] = args["reason"]
    if action == "retry":
        require(
            row is next(r for r in reversed(rows) if r["method"] == row["method"]),
            "已有后续实验",
        )
        event.update(type="open", previous=key)
        rows.append(dict(row, id=f"E{len(rows) + 1:04}", days=[], events=[event]))
    else:
        events.append(event)


def summary(rows, today):
    cards, groups = [], {}
    for row in rows:
        events = row["events"]
        last = events[-1]
        state = last["type"]
        due = last.get("due", "")
        group = groups.setdefault(row["method"], {"met": 0, "miss": 0, "harm": 0})
        if state in VERDICTS:
            group[state] += 1
        cards.append(
            {
                "id": row["id"],
                "title": row["proposal"]["title"],
                "plan": row["proposal"]["plan"],
                "first": events[0]["at"][:10],
                "seen": len(row["days"]),
                "status": LABELS[state],
                "accepted": any(e["type"] == "accept" for e in events),
                "started": any(e["type"] == "start" for e in events),
                "due": due,
                "overdue": bool(due and due <= today),
                "counts": group,
                "verify": row["proposal"]["verify"],
                "result": state if state in VERDICTS else "",
                "n": len(last.get("samples", [])),
                "wins": last.get("wins"),
                "losses": last.get("losses"),
            }
        )
    for card in cards:
        g = card["counts"]
        card["advice"] = (
            "复查退步与撤回条件"
            if g["harm"]
            else "重新检查预期和方法"
            if g["miss"]
            else "保留并独立复验"
            if g["met"]
            else "暂无效果结论"
        )
    return {
        "as_of": today,
        "cards": cards,
        "accepted": sum(c["accepted"] for c in cards),
        "started": sum(c["started"] for c in cards),
        "overdue": sum(c["overdue"] for c in cards),
        "reviewed": sum(bool(c["result"]) for c in cards),
        "met": sum(c["result"] == "met" for c in cards),
    }


def update(root, snap=None, key=None, action=None, **args):
    root = root.expanduser().resolve()
    require(not root.is_relative_to(API.parent.resolve()), "使用仓库外私人目录")
    folder = root / "进化复核"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        now = datetime.now(ZONE)
        path = folder / "记录.json"
        rows = json.loads(path.read_text()) if path.exists() else []
        if snap is not None:
            register(rows, snap)
        if action:
            change(rows, key, action, now, **args)
        data = summary(rows, now.date().isoformat())
        lines = [
            "# 进化复核 · " + now.date().isoformat(),
            f"共 {len(rows)} 项，已采纳 {data['accepted']} 项，已实施 {data['started']} 项，到期待核对 {data['overdue']} 项。",
            f"可判定 {data['reviewed']} 项，达到预期 {data['met']} 项。未知与未实施不计入效果分母。",
        ]
        for c, row in zip(data["cards"], rows):
            lines.extend(
                [
                    f"## {c['id']} · {c['title']} · {c['status']}",
                    c["plan"],
                    row["proposal"]["verify"],
                    c["advice"],
                ]
            )
            for event in row["events"]:
                details = {
                    k: v for k, v in event.items() if k not in ("samples", "at", "type")
                }
                lines.append(
                    event["at"]
                    + " · "
                    + LABELS[event["type"]]
                    + " "
                    + (json.dumps(details, ensure_ascii=False) if details else "")
                )
        atomic(path, json.dumps(rows, ensure_ascii=False, indent=2))
        atomic(folder / "复核.md", "\n\n".join(lines) + "\n")
        return data


def unique_keys(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "证据包含重复字段或样本")
    return result


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path, required=True)
    sub = cli.add_subparsers(dest="action", required=True)
    sub.add_parser("sync")
    for name in ("accept", "start", "review", "reject", "unknown", "withdraw", "retry"):
        parser = sub.add_parser(name)
        parser.add_argument("key")
        if name == "accept":
            parser.add_argument("metric")
            for opt in ("gain", "minimum", "max-losses", "days"):
                parser.add_argument("--" + opt, type=int, required=True)
        elif name == "start":
            parser.add_argument("trial")
        elif name == "review":
            parser.add_argument("file", type=Path)
        else:
            parser.add_argument("reason")
    args = vars(cli.parse_args())
    root = args.pop("out").expanduser().resolve()
    if args["action"] == "sync":
        args = {}
    if "file" in args:
        args["evidence"] = json.loads(
            args.pop("file").read_text(), object_pairs_hook=unique_keys
        )
    files = sorted((root / "系统诊断").glob("*/snapshot.json"))
    snap = json.loads(files[-1].read_text()) if files else None
    data = update(root, snap, **args)
    if snap is not None:
        from services.evolve.diagnostics import render

        snap["effectiveness"] = data
        atomic(root / "SuperOPCHub-驾驶舱.html", render(snap))
    print(root / "进化复核" / "复核.md")


if __name__ == "__main__":
    os.umask(0o077)
    main()
