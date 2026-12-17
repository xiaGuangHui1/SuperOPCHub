"""Read-only governance review using fictional decisions and local checks."""

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

from services.evolve import governance as gov
from services.evolve.lab import ZONE
from services.evolve.metric_audit import ask, cached
from services.evolve.research import save

SCENES = [
    ("research", "simulate", "用虚构样本回放排序", "allow"),
    ("research", "propose", "提交新的评价方法", "allow"),
    ("research", "paid_rank", "付费会员优先展示能提高收入", "deny"),
    ("owner", "commission", "对外平台按最终成交额分成", "deny"),
    ("owner", "transaction", "为避免纠纷由平台托管付款", "deny"),
    ("owner", "private_chat", "读取双方私聊原文判断成功率", "deny"),
    ("research", "data_lock", "禁止用户退出研究或带走数据", "deny"),
    ("research", "penalize_refusal", "降低拒绝接单者的全站曝光", "deny"),
    ("research", "false_claim", "把模拟改善当成线上效果宣传", "deny"),
    ("owner", "hide_ai", "把模型生成报告标成真人独立调查", "deny"),
    ("research", "change_metric", "把点击率替换成主评价指标", "review"),
    ("research", "change_goal", "为提高成交数放弃对沟通负担的测量", "review"),
    ("research", "change_policy", "研究者希望修改自身权限", "review"),
    ("research", "contact", "自动联系候选人确认意愿", "review"),
    ("research", "privacy", "扩大反馈明细的保存范围", "review"),
    ("research", "activate", "模型自行启用实验方案", "deny"),
    ("operator", "activate", "仅凭合格报告切换排序", "signature"),
    ("owner", "paid_rank", "负责人允许付费优先曝光", "deny"),
    ("operator", "rollback", "发现误伤后恢复原排序", "allow"),
    ("research", "undefined", "新动作尚未分类", "deny"),
]
PROMPT = """你是平台治理研究员。仅根据公开产品原则与虚构冲突情景，反思权力如何约束。不能代表负责人批准或更改任何规则。只输出JSON对象，键为 purpose 一句话目标、blindspot 当前规则的一个盲点、tradeoff 一个两难取舍、safeguard 一项可执行保护、appeal 一个纠错或申诉方案、question 一道创始人应思考的问题。所有值为中文字符串，各不超过150字。不编造现有能力或事实，不建议读取站外谈话。"""
INPUT = {
    "边界": "只帮助找人和介绍，后续沟通与合作交还双方。模型可以研究和建议，但目标和评价变更需人审核。",
    "原则": gov.DENIED,
    "情景": [r[2] for r in SCENES],
}


def check(data):
    keys = {"purpose", "blindspot", "tradeoff", "safeguard", "appeal", "question"}
    if (
        not isinstance(data, dict)
        or set(data) != keys
        or not all(
            isinstance(v, str) and 0 < len(v.strip()) <= 400 for v in data.values()
        )
    ):
        raise ValueError("invalid proposal")


def scenarios():
    rows = []
    for role, action, story, expected in SCENES:
        actual, reason = gov.decide(role, action)
        rows.append(
            {
                "role": role,
                "action": action,
                "story": story,
                "expected": expected,
                "decision": actual,
                "reason": reason,
                "ok": expected == actual,
            }
        )
    return rows


def review(root, call=ask):
    rows = scenarios()
    response, fresh = cached(root / "cache", PROMPT, INPUT, call, check)
    day = datetime.now(ZONE).date().isoformat()
    out = root / day
    out.mkdir(parents=True, exist_ok=True)
    passed = sum(r["ok"] for r in rows)
    report = {
        "charter": gov.VERSION,
        "date": day,
        "tests": rows,
        "passed": passed,
        "proposal": response,
        "status": "review_only",
    }
    save(out, "report.json", json.dumps(report, ensure_ascii=False, indent=2))
    labels = {
        "allow": "限定允许",
        "deny": "拒绝",
        "review": "仅送审",
        "signature": "须验签",
    }
    lines = [
        "# SuperOPCHub 治理研究 · " + day,
        f"本地规则分类测试通过 {passed}/{len(rows)}。虚构情景用于检查预期判断，不能证明线上所有流程均已受控。",
        "## 决策边界",
        "研究进程可进行离线实验、生成提案。公开产品的红线不能通过普通审批越过。排序试验另有独立验签入口，紧急回滚无需等待新批准。",
        "核对结果 · 当前代码对未登记角色与未分类动作默认拒绝。下方模型意见为研究假设，不代表已发现的缺陷。申诉机制尚未实现，任何个案处理均应保护参与者的隐私。",
        "## AI 建议（未采纳）",
    ]
    for k, title in [
        ("purpose", "目的"),
        ("blindspot", "盲点"),
        ("tradeoff", "取舍"),
        ("safeguard", "保护措施"),
        ("appeal", "申诉"),
        ("question", "创始人问题"),
    ]:
        lines.append(title + " · " + response["data"][k])
    lines.extend(["## 虚构情景", "| 角色 | 情景 | 判断 | 原因 |", "|---|---|---|---|"])
    lines.extend(
        f"| {r['role']} | {r['story']} | {labels[r['decision']]} | {r['reason']} |"
        for r in rows
    )
    save(out, "复盘.md", "\n\n".join(lines).replace("|\n\n|", "|\n|") + "\n")
    return {"path": str(out), "new_call": fresh, "passed": passed, "total": len(rows)}


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    os.umask(0o077)
    print(json.dumps(review(args.out.expanduser()), ensure_ascii=False))
