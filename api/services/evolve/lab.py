"""Search receipt, feedback and offline policy replay. No raw search text in SQLite."""

import hashlib
import hmac
import json
import logging
import re
import secrets
import sqlite3
import time
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from services.evolve import governance

DATA = Path(__file__).resolve().parents[2] / "data"
ZONE = timezone(timedelta(hours=8))
BASE = "original"
POLICY = "intent-v1"
logger = logging.getLogger(__name__)


def intent(text):
    value = unicodedata.normalize("NFKC", text).casefold().strip()
    return (
        re.sub(
            r"^(?:帮我找一个|帮我找|我想找|找一个|找|推荐|帮我)\s*",
            "",
            " ".join(value.split()),
        )
        or value
    )


def fingerprint(key, text):
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()


@contextmanager
def database():
    DATA.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATA / "evolution.sqlite", timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
          CREATE TABLE IF NOT EXISTS config(k TEXT PRIMARY KEY,v TEXT);
          INSERT OR IGNORE INTO config VALUES('salt',hex(randomblob(32)));
          CREATE TABLE IF NOT EXISTS runs(
            id TEXT PRIMARY KEY, ts INTEGER, source TEXT, topic TEXT, raw_key TEXT,
            original TEXT, shown TEXT, elapsed INTEGER, steps INTEGER, policy TEXT, failed INTEGER);
          CREATE INDEX IF NOT EXISTS runs_time ON runs(ts);
          CREATE TABLE IF NOT EXISTS votes(
            id TEXT, site TEXT, actor TEXT, ok INTEGER, reason TEXT, ts INTEGER,
            PRIMARY KEY(id,site));
          CREATE TABLE IF NOT EXISTS reports(day TEXT PRIMARY KEY, summary TEXT, rules TEXT);
        """)
        with db:
            yield db


def get(db, key, default=""):
    row = db.execute("SELECT v FROM config WHERE k=?", (key,)).fetchone()
    return row[0] if row else default


def capture(query, source, items, elapsed, steps=0, failed=False):
    if not query.strip():
        return None
    try:
        with database() as db:
            key = get(db, "salt").encode()
            topic = fingerprint(key, intent(query))
            original = [
                fingerprint(key, str(row.get("host") or row.get("id") or ""))
                for row in items
            ]
            active = governance.active(db, get(db, "active", ""), POLICY)
            policy = BASE
            positions = list(range(len(items)))
            if source == "local" and active.get("expires", 0) > time.time():
                penalized = set(active["rules"].get(topic, []))
                positions.sort(key=lambda i: original[i] in penalized)
                policy = active["version"]
            shown = [original[i] for i in positions]
            receipt = secrets.token_hex(16)
            db.execute(
                "INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    receipt,
                    int(time.time()),
                    source,
                    topic,
                    fingerprint(key, query),
                    json.dumps(original),
                    json.dumps(shown),
                    elapsed,
                    steps,
                    policy,
                    int(failed),
                ),
            )
        items[:] = [items[i] for i in positions]
        return receipt
    except (OSError, sqlite3.Error, ValueError, KeyError):
        logger.exception("evolution capture unavailable")
        return None


def feedback(payload):
    if type(payload.get("ok")) is not bool:
        raise ValueError("反馈类型错误")
    for field in ("trace_id", "host", "actor"):
        if (
            not isinstance(payload.get(field), str)
            or not 1 <= len(payload[field]) <= 512
        ):
            raise ValueError("反馈标识不完整")
    receipt = payload["trace_id"]
    reason = "match" if payload["ok"] else payload.get("attribution", "unknown")
    if reason not in ("match", "ranking", "extract", "tag", "unknown") or (
        not payload["ok"] and reason == "match"
    ):
        raise ValueError("反馈原因无效")
    with database() as db:
        key = get(db, "salt").encode()
        site = fingerprint(key, payload["host"])
        actor = fingerprint(key, payload["actor"])
        row = db.execute(
            "SELECT shown FROM runs WHERE id=? AND ts>=?",
            (receipt, int(time.time()) - 86400),
        ).fetchone()
        if not row or site not in json.loads(row[0]):
            raise ValueError("结果已过期或站点不在本次搜索中")
        cursor = db.execute(
            "INSERT OR IGNORE INTO votes VALUES(?,?,?,?,?,?)",
            (receipt, site, actor, payload["ok"], reason, int(time.time())),
        )
        return {"ok": True, "duplicate": cursor.rowcount == 0}


def rules_for(events):
    signals = defaultdict(dict)
    for e in events:
        if e["ok"] or e["reason"] == "ranking":
            signals[e["topic"], e["site"]][e["actor"]] = e["ok"]
    rules = defaultdict(list)
    for (topic, site), actors in signals.items():
        if len(actors) >= 2 and not any(actors.values()):
            rules[topic].append(site)
    return dict(rules)


def proposed(topic, sites, rules):
    down = set(rules.get(topic, []))
    return sorted(sites, key=lambda site: site in down)


def evaluate(events):
    # Keep later searches out of training, including all votes from the same search.
    ordered = sorted(events, key=lambda e: (e["ts"], e["id"]))
    if not ordered:
        return {}, {
            "holdout": 0,
            "baseline": 0,
            "candidate": 0,
            "regressions": 0,
            "changes": 0,
        }
    cutoff = ordered[len(ordered) * 7 // 10]["ts"]
    train = [e for e in ordered if e["ts"] < cutoff and e["voted"] < cutoff]
    rules = rules_for(sorted(train, key=lambda e: e["voted"]))
    trained = {e["actor"] for e in train}
    improved = set()
    seen = set()
    scores = Counter(holdout=0, baseline=0, candidate=0, regressions=0, changes=0)
    for e in ordered:
        pair = (e["actor"], e["topic"], e["site"])
        if (
            e["actor"] in trained
            or e["ts"] < cutoff
            or pair in seen
            or e["reason"] not in ("match", "ranking")
        ):
            continue
        seen.add(pair)
        original = json.loads(e["original"])
        if len(original) <= 3 or not set(original).intersection(
            rules.get(e["topic"], [])
        ):
            continue
        candidate = proposed(e["topic"], original, rules)
        before = (e["site"] in original[:3]) == bool(e["ok"])
        after = (e["site"] in candidate[:3]) == bool(e["ok"])
        if after and not before and not e["ok"]:
            improved.add((e["topic"], e["site"]))
        scores.update(
            holdout=1,
            baseline=int(before),
            candidate=int(after),
            regressions=int(before and not after),
            changes=int(before != after),
        )
    scores["unverified_rules"] = sum(len(sites) for sites in rules.values()) - len(
        improved
    )
    return rules, dict(scores)


def review():
    now = int(time.time())
    day = datetime.now(ZONE).date().isoformat()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM runs WHERE ts<?", (now - 30 * 86400,))
        db.execute("DELETE FROM votes WHERE id NOT IN (SELECT id FROM runs)")
        db.execute(
            "DELETE FROM reports WHERE day<?",
            ((datetime.now(ZONE).date() - timedelta(days=30)).isoformat(),),
        )
        events = db.execute("""SELECT r.*,v.site,v.actor,v.ok,v.reason,v.ts AS voted
          FROM runs r JOIN votes v ON r.id=v.id ORDER BY v.ts,v.rowid""").fetchall()
        rules, scores = evaluate(
            [e for e in events if e["source"] == "local" and e["policy"] == BASE]
        )
        counts = dict(
            db.execute("""SELECT count(*) searches,coalesce(sum(failed),0) errors,
            coalesce(sum(shown='[]' AND NOT failed),0) empty,
            coalesce(round(avg(elapsed)),0) mean_ms FROM runs""").fetchone()
        )
        reasons = dict(Counter(e["reason"] for e in events))
        proposals = []
        if counts["errors"]:
            proposals.append("对失败请求复测，单列错误率。")
        if counts["empty"]:
            proposals.append("抽查零结果，比较查询改写与补充站点后的召回。")
        if reasons.get("extract"):
            proposals.append("补读作品详情页，检查证据完整性。")
        if reasons.get("tag"):
            proposals.append("核对站点类别与标签。")
        if reasons.get("ranking"):
            proposals.append(
                "在同类需求内依据不同浏览器的反馈降低不相关站点的排名，保留其他需求的可见性。"
            )
        if not proposals:
            proposals.append("暂无可归因的失败样本，继续收集反馈。")
        eligible = bool(
            rules
            and scores["holdout"] >= 20
            and scores["candidate"] > scores["baseline"]
            and not scores["regressions"]
            and not scores["unverified_rules"]
        )
        report = dict(
            day=day,
            created=now,
            window_days=30,
            **counts,
            votes=len(events),
            reasons=reasons,
            proposals=proposals,
            replay=scores,
            eligible=eligible,
            topics=len(rules),
        )
        db.execute(
            "INSERT OR REPLACE INTO reports VALUES(?,?,?)",
            (day, json.dumps(report), json.dumps(rules)),
        )
    return report


def latest():
    with database() as db:
        row = db.execute(
            "SELECT summary FROM reports ORDER BY day DESC LIMIT 1"
        ).fetchone()
        active = governance.active(db, get(db, "active", ""), POLICY)
        return {
            "report": json.loads(row[0]) if row else None,
            "policy": active["version"]
            if active.get("expires", 0) > time.time()
            else BASE,
        }


def release_request(day):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        governance.init(db)
        governance.audit(db)
        payload, _ = governance.proposal(db, day, POLICY)
        return governance.canonical(payload)


def audit_log():
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        governance.init(db)
        return governance.audit(db)


def switch(day, signature=None):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        version, error = governance.change(db, day, signature, POLICY)
    if error:
        raise ValueError(error)
    return version


def demo():
    sites = ["青松工作室", "林间设计", "小岛视觉", "点阵创意"]

    def vote(actor):
        return {
            "actor": actor,
            "topic": "标志设计",
            "site": sites[0],
            "ok": False,
            "reason": "ranking",
        }

    a, b = vote("A"), vote("B")
    return [
        {
            "case": label,
            "original": sites,
            "candidate": proposed(topic, sites, rules_for(events)),
        }
        for label, topic, events in [
            ("同一浏览器两次说不相关", "标志设计", [a, a]),
            ("两个浏览器都说不相关", "标志设计", [a, b]),
            ("换个需求，找前端开发", "前端开发", [a, b]),
            ("新增一条符合需求的反馈", "标志设计", [a, b, dict(vote("C"), ok=True)]),
        ]
    ]


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser()
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--request", metavar="YYYY-MM-DD")
    group.add_argument("--activate", metavar="YYYY-MM-DD")
    group.add_argument("--rollback", action="store_true")
    group.add_argument("--audit", action="store_true")
    cli.add_argument("--signature", type=Path)
    args = cli.parse_args()
    if args.signature and not args.activate:
        cli.error("--signature 仅供 --activate")
    if args.activate == "rollback":
        cli.error("请使用 --rollback")
    try:
        if args.request:
            import sys

            sys.stdout.buffer.write(release_request(args.request))
        else:
            if args.activate:
                result = switch(
                    args.activate,
                    args.signature.read_bytes() if args.signature else None,
                )
            elif args.rollback:
                result = switch("rollback")
            elif args.audit:
                result = audit_log()
            else:
                result = review()
            print(json.dumps(result, ensure_ascii=False))
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
