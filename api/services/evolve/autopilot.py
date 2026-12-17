"""Offline, bounded search-policy experiments. No production writes or model execution."""

import argparse
import json
import os
import re
from datetime import datetime
from pathlib import Path

from services.evolve.lab import ZONE
from services.evolve.research import API, digest, save, score


def grams(text):
    from services.local_search.tokenize import STOP

    return {t for t in re.findall(r"(?=([一-鿿]{2}))", text) if t not in STOP} | set(
        re.findall(r"[a-z0-9]{2,}", text.casefold())
    )


def profile(item):
    return " ".join(
        str(item.get(k) or "") for k in ("role", "skills", "summary", "name")
    ).casefold()


def features(demand):
    from services.local_search import query
    from services.local_search.tokenize import DOMAIN_SYNONYMS

    base = query.search(demand, size=8)
    words = grams(demand)
    tokens = {t.casefold() for t in base["tokens"] if len(t) > 1}
    # Recover skill words that were lost at segmentation boundaries.
    extra = sorted(words.intersection(DOMAIN_SYNONYMS) - tokens)
    rewrite = " ".join(extra + sorted(tokens))
    items = {r["host"]: r for r in base["items"]}
    n = len(items)
    for text in dict.fromkeys([demand, rewrite, *extra[:3]]):
        if text:
            for r in query.search(text, size=24)["items"]:
                items.setdefault(r["host"], r)
    signals = []
    for r in items.values():
        body = profile(r)
        skill = (
            str(r.get("skills") or "").casefold()
            + " "
            + str(r.get("role") or "").casefold()
        )
        signals.append(
            [
                len(words & grams(body)),
                sum(t in body for t in tokens),
                len(words & grams(skill)),
            ]
        )
    return n, signals, list(items.values())


def dataset():
    from services.local_search import query

    if not query.DB_PATH.is_file():
        raise FileNotFoundError("缺少本地索引")
    rows = []
    for case in json.loads((API / "evals/cases.json").read_text()):
        n, signals, items = features(case["demand"])
        # Outcome labels never enter retrieval or the policy.
        labels = [
            r.get("role") in case.get("expect_roles", [])
            or any(k.casefold() in profile(r) for k in case.get("expect_keywords", []))
            for r in items
        ]
        rows.append({"id": case["id"], "n": n, "signals": signals, "labels": labels})
    if not any(r["n"] for r in rows):
        raise ValueError("基线无结果，检查索引")
    return rows


BASE = (False, 0, 0)


def rank(n, signals, policy):
    expand, weight, minimum = policy
    ids = list(range(len(signals) if expand else n))

    def evidence(i):
        overlap, terms, skill = signals[i]
        return overlap + terms + weight * skill

    if weight:
        ids.sort(key=lambda i: -evidence(i))
    return [i for i in ids if evidence(i) >= minimum][:8]


def evaluate(rows, policy):
    return score(rows, [rank(r["n"], r["signals"], policy) for r in rows])


def propose(rows, policy):
    expand, weight, minimum = policy
    actions = {}
    for row in rows:
        ids = rank(row["n"], row["signals"], policy)
        if row["id"].startswith("L2-"):
            if ids:
                for m in (1, 2, 3, 4, 6):
                    if m > minimum:
                        actions[expand, weight, m] = "反例误返，增加证据门槛"
        elif not any(row["labels"][i] for i in ids[:3]):
            if not expand and not any(row["labels"][: row["n"]]):
                for w in (1, 2, 4):
                    actions[True, w, minimum] = (
                        "前三未命中且原池缺失，扩大召回并恢复分词遗漏的技能词"
                    )
            else:
                for w in (1, 2, 4):
                    actions[expand, w, minimum] = "前三未命中，改变技能与角色的权重"
    return actions


def changes(old, new):
    return [k for k, v in new["cases"].items() if v and not old["cases"][k]]


def learn(rows):
    current = BASE
    baseline = evaluate(rows, current)
    best = baseline
    history = []
    seen = {BASE}
    for generation in range(1, 6):
        options = []
        for policy, reason in propose(rows, current).items():
            if policy in seen:
                continue
            seen.add(policy)
            result = evaluate(rows, policy)
            gains = changes(best, result)
            losses = changes(result, best)
            record = {
                "generation": generation,
                "policy": policy,
                "reason": reason,
                "gains": gains,
                "losses": losses,
                "adopted": False,
            }
            history.append(record)
            if gains and not losses:
                options.append((record, result))
        if not options:
            break
        choice, best = max(options, key=lambda pair: len(pair[0]["gains"]))
        choice["adopted"] = True
        current = choice["policy"]
    return {
        "policy": current,
        "baseline": baseline,
        "development": best,
        "history": history,
    }


def experiment(rows):
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("重复样本")
    dev = [r for r in rows if int(r["id"].split("-")[1]) % 3]
    test = [r for r in rows if r not in dev]
    for split in (dev, test):
        if {r["id"].split("-")[0] for r in split} != {"L1", "L2"}:
            raise ValueError("两组都需要正反例")
    report = learn(dev)
    before = evaluate(test, BASE)
    after = evaluate(test, report["policy"])
    wins = changes(before, after)
    losses = changes(after, before)
    report.update(
        before=before,
        after=after,
        wins=wins,
        losses=losses,
        status="建议人工复核，未上线" if wins and not losses else "未通过，维持现状",
    )
    return report


def markdown(report):
    lines = [
        "# 自主搜索实验",
        report["status"] + "。仅在本机索引上评测。",
        "## 实验过程",
    ]
    for rec in report["history"]:
        if rec["adopted"]:
            lines.append(
                f"第 {rec['generation']} 轮 · {rec['reason']}。改善 "
                + "、".join(rec["gains"])
            )
    lines.append(
        f"共比较 {len(report['history'])} 个不同候选。每轮须新增命中且原有正确样例无退步。"
    )
    for label, left, right in [
        ("开发集", "baseline", "development"),
        ("固定验证集", "before", "after"),
    ]:
        a, b = report[left], report[right]
        lines.append(
            f"## {label}\n\n正例前三命中 {a['hits']}/{a['positive']} → {b['hits']}/{b['positive']}，反例空返回 {a['empty']}/{a['negative']} → {b['empty']}/{b['negative']}。"
        )
    lines.extend(
        [
            "验证集改善 "
            + ("、".join(report["wins"]) or "无")
            + "，退步 "
            + ("、".join(report["losses"]) or "无"),
            "这是本地召回层的角色或关键词弱标签。反例沿用历史标注，需复核索引变化。固定样例已重复使用，不能证明线上效果。",
        ]
    )
    return "\n\n".join(lines) + "\n"


def run(root, rows):
    raw = json.dumps(rows, sort_keys=True)
    version = digest(
        Path(__file__).read_bytes()
        + Path(__file__).with_name("research.py").read_bytes()
    )
    key = digest((version + raw).encode())
    folder = root / key
    if (folder / "report.json").exists():
        return folder, False
    report = experiment(rows)
    report.update(
        created=datetime.now(ZONE).isoformat(), version=version, fingerprint=key
    )
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    save(folder, "features.json", raw)
    save(folder, "复盘.md", markdown(report))
    save(folder, "report.tmp", json.dumps(report, indent=2, ensure_ascii=False))
    (folder / "report.tmp").replace(folder / "report.json")
    return folder, True


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    os.umask(0o077)
    path, fresh = run(args.out, dataset())
    print(json.dumps({"path": str(path), "fresh": fresh}, ensure_ascii=False))
