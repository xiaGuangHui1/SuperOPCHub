"""Persistent daily limits for the supervised, offline research jobs."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from services.evolve.lab import ZONE

DEFAULTS = {
    "seconds": 360,
    "calls": 4,
    "output_tokens": 12000,
    "input_bytes": 100000,
    "min_free_mb": 1024,
    "max_load_percent": 85,
    "max_failures": 2,
    "pause_after_flat": 3,
    "cooldown_days": 7,
    "budget_fen": None,
    "reserve_fen_per_call": None,
}


class Deferred(RuntimeError):
    pass


def limits(root):
    src = root / "limits.json"
    custom = json.loads(src.read_text()) if src.exists() else {}
    if not isinstance(custom, dict) or set(custom) - set(DEFAULTS):
        raise ValueError("预算配置字段错误")
    conf = DEFAULTS | custom
    for k, v in conf.items():
        if v is None and DEFAULTS[k] is None:
            continue
        if type(v) is not int or not 0 <= v <= 1000000000:
            raise ValueError("预算必须为非负整数")
    if not all(1 <= conf[k] <= 100 for k in ("max_failures", "pause_after_flat")):
        raise ValueError("连续次数须在 1 到 100 之间")
    if (conf["budget_fen"] is not None and not conf["reserve_fen_per_call"]) or (
        conf["budget_fen"] is None and conf["reserve_fen_per_call"] is not None
    ):
        raise ValueError("需同时配置日预算与每次预留金额")
    return conf


def connect(root):
    db = sqlite3.connect(root / "resources.sqlite", timeout=5)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS jobs(
        id INTEGER PRIMARY KEY, day TEXT, task TEXT, fingerprint TEXT,
        state TEXT, seconds REAL, outcome TEXT, path TEXT, reason TEXT);
    CREATE INDEX IF NOT EXISTS jobs_day ON jobs(day);
    CREATE TABLE IF NOT EXISTS requests(
        id INTEGER PRIMARY KEY,day TEXT,job INTEGER,bytes INTEGER,output_limit INTEGER,
        reserved_fen INTEGER,actual_input INTEGER,actual_output INTEGER,state TEXT);
    CREATE INDEX IF NOT EXISTS requests_day ON requests(day);
    """)
    return db


def usage(db, day):
    result = dict(
        db.execute(
            """SELECT COUNT(*) calls,COALESCE(SUM(bytes),0) input_bytes,
      COALESCE(SUM(output_limit),0) output_tokens,COALESCE(SUM(reserved_fen),0) reserved_fen,
      COALESCE(SUM(actual_input),0) actual_input,COALESCE(SUM(actual_output),0) actual_output,
      COUNT(*)-COUNT(actual_output) unreported FROM requests WHERE day=?""",
            (day,),
        ).fetchone()
    )
    result["seconds"] = round(
        db.execute(
            "SELECT COALESCE(SUM(seconds),0) FROM jobs WHERE day=?", (day,)
        ).fetchone()[0],
        3,
    )
    return result


def reserve(db, root, job, day, size, output):
    conf = limits(root)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if (root / "PAUSE").exists() or not db.execute(
            "SELECT 1 FROM jobs WHERE id=? AND day=? AND state='running'", (job, day)
        ).fetchone():
            raise Deferred("任务已停止或跨日")
        if os.getloadavg()[0] * 100 > conf["max_load_percent"] * (os.cpu_count() or 1):
            raise Deferred("系统负载过高")
        used = usage(db, day)
        for key, extra in (
            ("calls", 1),
            ("input_bytes", size),
            ("output_tokens", output),
        ):
            if used[key] + extra > conf[key]:
                raise Deferred(key)
        cost = conf["reserve_fen_per_call"]
        if cost is not None and used["reserved_fen"] + cost > conf["budget_fen"]:
            raise Deferred("budget_fen")
        return db.execute(
            "INSERT INTO requests(day,job,bytes,output_limit,reserved_fen,state) VALUES(?,?,?,?,?,'reserved')",
            (day, job, size, output, cost),
        ).lastrowid


def completion(client, **kwargs):
    # Standalone CLI usage remains separate from the nightly scheduler.
    if "SOH_RESEARCH_ROOT" not in os.environ:
        return client.chat.completions.create(**kwargs)
    root = Path(os.environ["SOH_RESEARCH_ROOT"])
    job = int(os.environ["SOH_RESEARCH_JOB"])
    day = datetime.now(ZONE).date().isoformat()
    size = len(json.dumps(kwargs["messages"], ensure_ascii=False).encode())
    with closing(connect(root)) as db:
        try:
            receipt = reserve(db, root, job, day, size, kwargs["max_tokens"])
        except Deferred as error:
            with db:
                db.execute("UPDATE jobs SET reason=? WHERE id=?", (str(error), job))
            raise
        finished = False
        stats = None
        try:
            response = client.chat.completions.create(**kwargs)
            stats = getattr(response, "usage", None)
            finished = True
            return response
        finally:
            with db:
                db.execute(
                    "UPDATE requests SET state=?,actual_input=?,actual_output=? WHERE id=?",
                    (
                        "returned" if finished else "failed",
                        getattr(stats, "prompt_tokens", None),
                        getattr(stats, "completion_tokens", None),
                        receipt,
                    ),
                )
