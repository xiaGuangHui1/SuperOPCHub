"""Explicit capabilities and signed, revision-bound local ranking releases."""

import base64
import hashlib
import json
import re
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

TRUST = Path("/etc/superopchub/approval.pub")
VERSION = "public-hub-v1"
DENIED = {
    "commission": "平台不得抽佣",
    "paid_rank": "不得付费提权或优先曝光",
    "data_lock": "不得阻止用户退出或带走数据",
    "private_chat": "平台不得读取双方谈话正文",
    "transaction": "平台不经办下单、支付、合同或担保",
    "penalize_refusal": "不得因拒绝合作或退出研究降低排名",
    "false_claim": "不得将模拟结果宣传为实际效果",
    "hide_ai": "不得隐瞒 AI 参与",
    "self_approve": "研究者不得自行批准上线",
}
REVIEW = {
    "change_goal",
    "change_metric",
    "privacy",
    "schedule",
    "money",
    "contract_review",
    "contact",
    "change_policy",
}
CAPABILITIES = {
    "research": {"simulate", "propose", "aggregate"},
    "operator": {"rollback", "inspect"},
    "owner": {"rollback", "inspect"},
}


def decide(role, action):
    """Classify requests for review. This advisory interface grants no credentials."""
    if action in DENIED:
        return "deny", DENIED[action]
    if role not in CAPABILITIES:
        return "deny", "角色未登记"
    if action in REVIEW:
        return "review", "仅可提交人工审核"
    if action == "activate":
        if role == "research":
            return "deny", "实验进程无发布权限"
        return "signature", "须另行通过报告检查与负责人签名验证"
    if action in CAPABILITIES[role]:
        return "allow", "在限定权限内"
    return "deny", "不在允许范围"


def canonical(value):
    return (
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode()
        + b"\n"
    )


def digest(data):
    return hashlib.sha256(data).hexdigest()


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS policy_audit(
        seq INTEGER PRIMARY KEY,event TEXT NOT NULL,hash TEXT UNIQUE NOT NULL)""")
    db.execute("INSERT OR IGNORE INTO config VALUES ('release_id',hex(randomblob(16)))")
    db.execute("INSERT OR IGNORE INTO config VALUES ('revision','0')")


def value(db, key):
    return db.execute("SELECT v FROM config WHERE k=?", (key,)).fetchone()[0]


def audit(db):
    prev = ""
    count = 0
    for seq, event, checksum in db.execute("SELECT * FROM policy_audit ORDER BY seq"):
        if (
            seq != count + 1
            or digest(event.encode()) != checksum
            or json.loads(event)["prev"] != prev
        ):
            raise ValueError("审计链不连续")
        count += 1
        prev = checksum
    row = db.execute("SELECT v FROM config WHERE k='audit_head'").fetchone()
    if (row[0] if row else "") != prev:
        raise ValueError("审计末端不一致")
    return {"events": count, "head": prev}


def append(db, action, result, reason, ref):
    # Do not silently repair a deleted tail by trusting the last remaining row.
    row = db.execute("SELECT v FROM config WHERE k='audit_head'").fetchone()
    event = canonical(
        {
            "prev": row[0] if row else "",
            "ts": int(time.time()),
            "action": action,
            "decision": result,
            "reason": reason,
            "proposal": ref,
        }
    )
    checksum = digest(event)
    db.execute(
        "INSERT INTO policy_audit(event,hash) VALUES(?,?)", (event.decode(), checksum)
    )
    db.execute("INSERT OR REPLACE INTO config VALUES('audit_head',?)", (checksum,))


def qualified(report, rules):
    s = report["replay"]
    return (
        report["eligible"] is True
        and isinstance(rules, dict)
        and rules
        and report["topics"] == len(rules)
        and 0 <= s["baseline"] < s["candidate"] <= s["holdout"]
        and s["holdout"] >= 20
        and s["regressions"] == 0
        and s["unverified_rules"] == 0
        and all(
            re.fullmatch("[a-f0-9]{64}", topic)
            and isinstance(sites, list)
            and sites
            and all(re.fullmatch("[a-f0-9]{64}", site) for site in sites)
            for topic, sites in rules.items()
        )
    )


def proposal(db, day, policy):
    row = db.execute("SELECT summary,rules FROM reports WHERE day=?", (day,)).fetchone()
    if not row:
        raise ValueError("未找到报告")
    report, rules = map(json.loads, row)
    if report["day"] != day or not qualified(report, rules):
        raise ValueError("未通过回放门槛")
    if not 0 <= time.time() - report["created"] < 86400:
        raise ValueError("报告时间无效")
    return {
        "charter": VERSION,
        "action": "activate",
        "scope": "local-intent-only",
        "version": policy + "-" + day,
        "instance": value(db, "release_id"),
        "revision": int(value(db, "revision")) + 1,
        "report": report,
        "rules_hash": digest(canonical(rules)),
        "expires": report["created"] + 7 * 86400,
    }, rules


def verify(payload, signature):
    if not signature:
        raise ValueError("缺少负责人签名")
    try:
        key = serialization.load_pem_public_key(TRUST.read_bytes())
        if not isinstance(key, Ed25519PublicKey):
            raise TypeError("wrong key type")
        key.verify(signature, canonical(payload))
    except (
        OSError,
        InvalidSignature,
        UnsupportedAlgorithm,
        ValueError,
        TypeError,
    ) as error:
        raise ValueError("负责人公钥缺失或签名无效") from error


def active(db, raw, policy):
    if not raw:
        return {}
    try:
        raw = json.loads(raw)
        p = raw["proposal"]
        if not (
            p["charter"] == VERSION
            and p["scope"] == "local-intent-only"
            and p["action"] == "activate"
            and p["instance"] == value(db, "release_id")
            and p["revision"] == int(value(db, "revision"))
            and p["version"] == policy + "-" + p["report"]["day"]
            and p["report"]["created"] <= time.time() < p["expires"]
            and p["rules_hash"] == digest(canonical(raw["rules"]))
        ):
            return {}
        verify(p, base64.b64decode(raw["signature"], validate=True))
        return {"version": p["version"], "expires": p["expires"], "rules": raw["rules"]}
    except (ValueError, KeyError, TypeError, IndexError):
        return {}


def change(db, day, signature, policy):
    """Return a denial as data so it commits before callers raise."""
    init(db)
    if day == "rollback":
        db.execute("DELETE FROM config WHERE k='active'")
        db.execute("UPDATE config SET v=CAST(v AS INTEGER)+1 WHERE k='revision'")
        append(db, "rollback", "allow", "恢复原排序", "")
        return "original", None
    ref = ""
    try:
        audit(db)
        p, rules = proposal(db, day, policy)
        ref = digest(canonical(p))
        verify(p, signature)
    except (ValueError, KeyError, TypeError) as exc:
        reason = str(exc) if type(exc) is ValueError else "报告结构错误"
        append(db, "activate", "deny", reason, ref)
        return None, reason
    snapshot = {
        "proposal": p,
        "rules": rules,
        "signature": base64.b64encode(signature).decode(),
    }
    db.execute("UPDATE config SET v=? WHERE k='revision'", (str(p["revision"]),))
    db.execute(
        "INSERT OR REPLACE INTO config VALUES('active',?)", (json.dumps(snapshot),)
    )
    append(db, "activate", "allow", "已验证签名及回放结果", ref)
    return p["version"], None
