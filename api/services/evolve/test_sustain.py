import fcntl
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from services.evolve import resources as res
from services.evolve import sustain as s


class TestSustain(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.day = datetime.now(s.ZONE).date().isoformat()
        self.db = res.connect(self.root)
        self.addCleanup(self.db.close)
        load = patch("os.getloadavg", return_value=(0, 0, 0))
        load.start()
        self.addCleanup(load.stop)
        self.cfg = self.config(min_free_mb=0)

    def config(self, **opts):
        (self.root / "limits.json").write_text(json.dumps(opts))
        return res.limits(self.root)

    def job(self, day=None, task="designer", state="running", outcome="", seconds=0):
        with self.db:
            return self.db.execute(
                "INSERT INTO jobs(day,task,fingerprint,state,outcome,seconds,path) VALUES(?,?,'key',?,?,?,'')",
                (day or self.day, task, state, outcome, seconds),
            ).lastrowid

    def test_budget_types(self):
        job = self.job()
        for name, opts in [
            ("calls", {"calls": 0}),
            ("output_tokens", {"output_tokens": 5}),
            ("input_bytes", {"input_bytes": 9}),
            ("budget_fen", {"reserve_fen_per_call": 2, "budget_fen": 1}),
        ]:
            self.config(**opts)
            with self.assertRaisesRegex(res.Deferred, name):
                res.reserve(self.db, self.root, job, self.day, 10, 10)
        self.assertEqual(res.usage(self.db, self.day)["calls"], 0)
        for opts in (
            {"unexpected": True},
            {"calls": -1},
            {"seconds": False},
            {"budget_fen": 5},
        ):
            with self.assertRaises(ValueError):
                self.config(**opts)

    def test_actual_and_failed_calls(self):
        self.config(calls=2, budget_fen=10, reserve_fen_per_call=5)
        client = Mock()
        create = client.chat.completions.create
        create.side_effect = [
            SimpleNamespace(
                usage=SimpleNamespace(prompt_tokens=22, completion_tokens=18)
            ),
            TimeoutError(),
        ]
        env = {"SOH_RESEARCH_ROOT": str(self.root), "SOH_RESEARCH_JOB": str(self.job())}
        with patch.dict(os.environ, env):
            res.completion(client, messages=[], max_tokens=50)
            with self.assertRaises(TimeoutError):
                res.completion(client, messages=[], max_tokens=50)
            with self.assertRaises(res.Deferred):
                res.completion(client, messages=[], max_tokens=50)
        u = res.usage(self.db, self.day)
        self.assertEqual(create.call_count, 2)
        self.assertEqual(
            (
                u["calls"],
                u["actual_input"],
                u["actual_output"],
                u["reserved_fen"],
                u["unreported"],
            ),
            (2, 22, 18, 10, 1),
        )
        self.assertEqual(res.usage(self.db, "2099-01-01")["calls"], 0)

    def test_lock_and_pause(self):
        with (self.root / "supervisor.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                s.run(self.root)
        (self.root / "PAUSE").touch()
        result = json.loads((s.run(self.root) / "report.json").read_text())
        self.assertEqual(result["governance"], [20, 20])
        self.assertTrue(all(t["reason"] == "手动暂停" for t in result["tasks"]))
        self.assertEqual(result["usage"]["calls"], 0)
        with self.assertRaises(res.Deferred):
            res.reserve(self.db, self.root, self.job(), self.day, 1, 1)

    def test_overload_and_disk(self):
        with patch("os.getloadavg", return_value=(100000, 0, 0)):
            busy = s.pressure(self.root, self.cfg)
            self.assertTrue(
                s.plan(self.db, self.day, "research", "key", self.cfg, busy)
            )
            self.assertFalse(
                s.plan(self.db, self.day, "charter", "key", self.cfg, busy)
            )
            with self.assertRaises(res.Deferred):
                res.reserve(self.db, self.root, self.job(), self.day, 1, 1)
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=0)):
            self.assertEqual(s.pressure(self.root, res.DEFAULTS), "磁盘空间不足")

    def test_timeout_remaining_and_crash(self):
        self.job(seconds=358)
        run = Mock(side_effect=subprocess.TimeoutExpired("test", 2))
        r = s.execute(self.db, self.root, self.day, "designer", "new", self.cfg, run)
        self.assertEqual(run.call_args.args[2], 2)
        self.assertEqual(r["state"], "failed")
        self.job(seconds=2)
        result = s.supervise(self.root, self.db, self.day, self.cfg, run)
        self.assertEqual(run.call_count, 1)
        self.assertTrue(all(t["reason"] == "日运行时间耗尽" for t in result["tasks"]))
        self.assertFalse(
            self.db.execute("SELECT 1 FROM jobs WHERE state='running'").fetchone()
        )

    def test_real_timeout(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            s.launch(
                [sys.executable, "-c", "import time; time.sleep(5)"],
                os.environ.copy(),
                0.1,
            )

    def test_breaker(self):
        for day in ("2026-01-01", "2026-01-02", "2026-01-03"):
            self.job(day, "designer", "failed")
            self.job(day, "research", "done", "flat")
        for task in ("designer", "research"):
            self.assertTrue(s.plan(self.db, "2026-01-04", task, "key", self.cfg, ""))
            self.assertFalse(
                s.plan(self.db, "2026-01-04", task, "changed", self.cfg, "")
            )
            self.assertFalse(s.plan(self.db, "2026-01-10", task, "key", self.cfg, ""))

    def test_job_isolation_and_replay(self):
        runner = Mock(side_effect=subprocess.CalledProcessError(1, ["test"]))
        first = s.supervise(self.root, self.db, self.day, self.cfg, runner)
        self.assertEqual(runner.call_count, 6)
        self.assertTrue(all(t["state"] == "failed" for t in first["tasks"]))
        second = s.supervise(self.root, self.db, self.day, self.cfg, runner)
        self.assertEqual(runner.call_count, 6)
        self.assertTrue(
            all(t["reason"].startswith("今日已执行") for t in second["tasks"])
        )

    def test_governance_veto(self):
        runner = Mock()
        with patch.object(s, "scenarios", return_value=[{"ok": False}]):
            result = s.supervise(self.root, self.db, self.day, self.cfg, runner)
        runner.assert_not_called()
        self.assertTrue(all(t["reason"] == "治理检查异常" for t in result["tasks"]))
