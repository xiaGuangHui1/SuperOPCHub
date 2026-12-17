"""Model-designed scoring and abstention experiments. No model text is executed."""

import argparse
import ast
import json
import math
import operator
import os
import re
from datetime import datetime
from pathlib import Path

from services.evolve import autopilot as auto
from services.evolve.lab import ZONE
from services.evolve.research import API, digest, save, score

NAMES = ("g", "t", "s", "coverage", "ratio", "phrase", "support")
OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
PROMPT = """你是找人搜索实验设计者。请基于开发集设计3个不同机制的可证伪假设，如覆盖度、证据共现、群体一致性。请自主发明打分公式以及拒绝弱证据的规则，避免复写原公式或记忆个案。仅输出 JSON 对象 {"ideas":[{"hypothesis":"中文假设","score":"算术表达式","gate":"算术表达式","risk":"中文失败条件"}]}。
每个候选的 gate>=0 才保留，按 score 降序，平局维持原序。两个公式独立。仅允许变量 g(简介连续双字命中数),t(切词命中数),s(技能双字命中数),coverage(g除以查询双字数),ratio(t除以查询词数),phrase(查询与简介最长连续中文匹配长度，最多6),support(池内有技能重合的比例)，以及0到20的数值、括号、+ - * / 和 min(x,y) max(x,y) abs(x)。禁止其他函数、条件、比较和幂，除数保证非零。每个公式最多160字符。不得使用样本编号、位置或标签。
pos=true 要使前三至少一项 hit=true，pos=false 要没有任何返回。优先减少误返且保住已有正确结果。旧策略按 g+t+2*s 排序并要求至少3分。每组仅展示旧分最高的4项，各项依次为 g,t,s,coverage,ratio,phrase,support,hit，hit 仅为训练标签。输入不含验证集。"""


def formula(text):
    if not isinstance(text, str) or not 0 < len(text) <= 160 or not text.isascii():
        raise ValueError("invalid formula")
    try:
        expr = ast.parse(text.strip(), mode="eval").body
    except SyntaxError as exc:
        raise ValueError("invalid syntax") from exc
    if len(list(ast.walk(expr))) > 80:
        raise ValueError("too complex")

    def build(node):
        if isinstance(node, ast.Name) and node.id in NAMES:
            return operator.itemgetter(node.id)
        if (
            isinstance(node, ast.Constant)
            and type(node.value) in (int, float)
            and 0 <= node.value <= 20
        ):
            return lambda env: node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            child = build(node.operand)
            return lambda env: -child(env)
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            a, b = build(node.left), build(node.right)
            op = OPS[type(node.op)]
            return lambda env: op(a(env), b(env))
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and not node.keywords
        ):
            funcs = {"min": min, "max": max, "abs": abs}
            name = node.func.id
            if name in funcs and len(node.args) == (1 if name == "abs" else 2):
                args = [build(a) for a in node.args]
                return lambda env: funcs[name](*(fn(env) for fn in args))
        raise ValueError("unsupported expression")

    fn = build(expr)

    def checked(env):
        value = fn(env)
        if not math.isfinite(value) or abs(value) > 1e6:
            raise ValueError("out of range")
        return value

    return checked


def dataset():
    from services.local_search import query
    from services.local_search.tokenize import terms

    if not query.DB_PATH.is_file():
        raise FileNotFoundError("missing index")
    rows = []
    for case in json.loads((API / "evals/cases.json").read_text()):
        q = case["demand"]
        n, signals, items = auto.features(q)
        support = sum(s > 0 for g, t, s in signals) / max(1, len(signals))
        ng = max(1, len(auto.grams(q)))
        nt = max(1, len({t.casefold() for t in terms(q) if len(t) > 1}))
        spans = [
            q[i : i + j]
            for j in range(2, 7)
            for i in range(len(q) - j + 1)
            if re.fullmatch("[一-鿿]+", q[i : i + j])
        ]
        features = []
        labels = []
        for (g, t, s), item in zip(signals, items, strict=True):
            body = auto.profile(item)
            phrase = max((len(w) for w in spans if w in body), default=0)
            features.append(
                [g, t, s, round(g / ng, 4), round(t / nt, 4), phrase, round(support, 4)]
            )
            labels.append(
                item.get("role") in case.get("expect_roles", [])
                or any(k.casefold() in body for k in case.get("expect_keywords", []))
            )
        rows.append(
            {
                "id": case["id"],
                "n": n,
                "signals": signals,
                "x": features,
                "labels": labels,
            }
        )
    if not any(r["n"] for r in rows):
        raise ValueError("empty index")
    return rows


def split(rows):
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate cases")
    dev = [r for r in rows if int(r["id"].split("-")[1]) % 3]
    test = [r for r in rows if r not in dev]
    for group in (dev, test):
        if {r["id"].split("-")[0] for r in group} != {"L1", "L2"}:
            raise ValueError("incomplete split")
    return dev, test


def brief(dev):
    output = []
    for r in dev:
        ids = auto.rank(r["n"], r["signals"], (True, 2, 0))[:4]
        output.append(
            {
                "pos": r["id"].startswith("L1-"),
                "examples": [r["x"][i] + [r["labels"][i]] for i in ids],
            }
        )
    return output


def request(data):
    from config import config

    from services.llm import get_client

    response = (
        get_client()
        .with_options(max_retries=0, timeout=75)
        .chat.completions.create(
            model=config.LLM_MODEL,
            messages=[
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": json.dumps(data)},
            ],
            temperature=0.4,
            max_tokens=1800,
            response_format={"type": "json_object"},
        )
    )
    return {
        "model": response.model,
        "ideas": json.loads(response.choices[0].message.content)["ideas"],
    }


def assess(rows, idea):
    if (
        not isinstance(idea, dict)
        or set(idea) != {"hypothesis", "score", "gate", "risk"}
        or not all(isinstance(v, str) and 0 < len(v) <= 500 for v in idea.values())
    ):
        raise ValueError("bad proposal")
    gate, rank = formula(idea["gate"]), formula(idea["score"])
    orders = []
    for r in rows:
        order = []
        for i, values in enumerate(r["x"]):
            env = dict(zip(NAMES, values, strict=True))
            val = rank(env)
            if gate(env) >= 0:
                order.append((-val, i))
        orders.append([i for _, i in sorted(order)[:8]])
    return score(rows, orders)


def select(dev, ideas):
    if not isinstance(ideas, list) or not 1 <= len(ideas) <= 6:
        raise ValueError("proposal count")
    prior = auto.learn(dev)["policy"]
    baseline = auto.evaluate(dev, prior)
    results = []
    for i, idea in enumerate(ideas):
        try:
            candidate = assess(dev, idea)
            gains = auto.changes(baseline, candidate)
            losses = auto.changes(candidate, baseline)
            results.append(
                {"index": i, "result": candidate, "wins": gains, "losses": losses}
            )
        except (ValueError, ArithmeticError, TypeError) as exc:
            results.append({"index": i, "rejected": type(exc).__name__})
    valid = [r for r in results if "result" in r]
    best = (
        min(valid, key=lambda r: (len(r["losses"]), -len(r["wins"]))) if valid else None
    )
    return {
        "prior": prior,
        "baseline": baseline,
        "results": results,
        "selected": best["index"] if best else None,
        "dev_pass": bool(best and best["wins"] and not best["losses"]),
    }


def pack(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)


def freeze(folder, name, value):
    content = pack(value)
    path = folder / name
    if path.exists():
        if path.read_text() != content:
            raise ValueError("frozen artifact differs")
    else:
        save(folder, name, content)
    return digest(content.encode())


def validate(test, decision, ideas):
    old = auto.evaluate(test, decision["prior"])
    original = auto.evaluate(test, auto.BASE)
    result = {"before": old, "original": original, "status": "未通过，保持线上排序"}
    if decision["selected"] is None:
        return result
    try:
        new = assess(test, ideas[decision["selected"]])
    except (ValueError, ArithmeticError, TypeError):
        result["status"] = "验证时计算异常，拒绝"
        return result
    wins = auto.changes(old, new)
    losses = auto.changes(new, old)
    result.update(after=new, wins=wins, losses=losses)
    if decision["dev_pass"] and wins and not losses and not auto.changes(new, original):
        result["status"] = "仅建议人工复核，未上线"
    return result


def summary(report):
    decision = report["selection"]
    lines = [
        "# AI 排序实验",
        report["status"],
        "模型 " + report["model"],
        "## 开发集候选",
    ]
    for row in decision["results"]:
        i = row["index"]
        if "rejected" in row:
            lines.append(f"候选 {i + 1} 未通过表达式检查")
            continue
        if i == report["first_count"]:
            lines.append("## 根据开发集退步修订")
        idea = report["ideas"][i]
        label = "（选入验证）" if i == decision["selected"] else ""
        lines.extend(
            [
                f"### 候选 {i + 1}{label}",
                idea["hypothesis"],
                f"排序 `{idea['score']}`，保留条件 `{idea['gate']} >= 0`",
                "风险假设 " + idea["risk"],
                "改善 "
                + ("、".join(row["wins"]) or "无")
                + "，退步 "
                + ("、".join(row["losses"]) or "无"),
            ]
        )
    lines.append("## 固定验证集")
    for key, title in [
        ("original", "原始检索"),
        ("before", "上轮策略"),
        ("after", "模型方案"),
    ]:
        if key in report:
            a = report[key]
            lines.append(
                f"{title} · 正例前三命中 {a['hits']}/{a['positive']}，反例空返回 {a['empty']}/{a['negative']}"
            )
    lines.append(
        "先冻结开发集选择再验证。历史样本已重复使用，仅作回归检查。命中关键词不能证明接单意愿或实际合作。"
    )
    return "\n\n".join(lines) + "\n"


def feedback(dev, decision, ideas):
    examples = brief(dev)
    baseline = decision["baseline"]["cases"]
    stats = []
    for r in decision["results"]:
        if "result" not in r:
            continue
        idea = ideas[r["index"]]
        stats.append(
            {
                "score": idea["score"],
                "gate": idea["gate"],
                "regressions": [
                    ex
                    for row, ex in zip(dev, examples, strict=True)
                    if row["id"] in r["losses"]
                ],
            }
        )
    return {
        "task": "首轮未通过。根据退步样例修订三个不同机制，优先保住稀疏技能证据，减少反例误返。检查文字与实际公式一致，拒绝死记具体数值组合。",
        "first_round": stats,
        "previously_correct": [
            ex for row, ex in zip(dev, examples, strict=True) if baseline[row["id"]]
        ],
        "still_wrong": [
            ex for row, ex in zip(dev, examples, strict=True) if not baseline[row["id"]]
        ],
    }


def batch(folder, name, data, proposer):
    path = folder / name
    fresh = not path.exists()
    if fresh:
        response = proposer(data)
    else:
        response = json.loads(path.read_text())
    if (
        not isinstance(response, dict)
        or set(response) != {"ideas", "model"}
        or not isinstance(response["model"], str)
        or not isinstance(response["ideas"], list)
        or not 1 <= len(response["ideas"]) <= 3
    ):
        raise ValueError("invalid batch")
    freeze(folder, name, response)
    return response, fresh


def run(root, rows, proposer=request):
    dev, test = split(rows)
    key = digest(pack([PROMPT, dev]).encode())
    folder = root / key
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = brief(dev)
    freeze(folder, "input.json", {"prompt": PROMPT, "data": data})
    response, fresh = batch(folder, "proposals.json", data, proposer)
    ideas = response["ideas"]
    first_count = len(ideas)
    decision = select(dev, ideas)
    folder = folder / "bounded-review"
    folder.mkdir(exist_ok=True)
    if not decision["dev_pass"]:
        critique = feedback(dev, decision, ideas)
        freeze(folder, "revision-input.json", critique)
        revision, new = batch(folder, "revision.json", critique, proposer)
        fresh = fresh or new
        ideas = ideas + revision["ideas"]
        response = {
            "ideas": ideas,
            "model": " → ".join([response["model"], revision["model"]]),
        }
        decision = select(dev, ideas)
    signature = freeze(
        folder,
        "selection.json",
        {"decision": decision, "proposal_hash": digest(pack(response).encode())},
    )
    out = folder / digest(pack(test).encode())
    out.mkdir(exist_ok=True)
    if (out / "report.json").exists():
        existing = json.loads((out / "report.json").read_text())
        if existing["signature"] != signature:
            raise ValueError("selection mismatch")
        return out, False
    freeze(out, "features.json", rows)
    report = validate(test, decision, ideas)
    report.update(
        selection=decision,
        first_count=first_count,
        signature=signature,
        created=datetime.now(ZONE).isoformat(),
        **response,
    )
    save(out, "复盘.md", summary(report))
    freeze(out, "report.json", report)
    return out, fresh


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        path, fresh = run(args.out, dataset())
        print(
            json.dumps({"path": str(path), "new_proposals": fresh}, ensure_ascii=False)
        )
    except (ValueError, ArithmeticError, TypeError, OSError, KeyError) as exc:
        raise SystemExit("研究中断 " + type(exc).__name__) from None
