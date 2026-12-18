import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from services.evolve import diagnostics as d
from services.evolve import effectiveness as e
from services.evolve.test_diagnostics import sample


class EffectivenessTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(e.ZONE).replace(microsecond=0)
        self.snap = d.build(Path.cwd(), sample(), None)
        self.snap["stamp"] = self.now.isoformat()
        self.snap["issues"] = self.snap["issues"][:1]
        self.rows = []
        e.register(self.rows, self.snap)
        self.spec = {
            "metric": "top3",
            "gain": 25,
            "minimum": 3,
            "max_losses": 0,
            "days": 7,
        }
        self.proof = {
            "trial": "run1",
            "metric": "top3",
            "observed": self.now.isoformat(),
            "independent": True,
            "cases": {"a": [0, 1], "b": [0, 0], "c": [1, 1]},
        }

    def act(self, action, **args):
        e.change(self.rows, self.rows[-1]["id"], action, self.now, **args)

    def start(self, trial="run1"):
        self.act("accept", **self.spec)
        self.act("start", trial=trial)

    def report(self):
        return e.summary(self.rows, self.now.date().isoformat())

    def test_daily(self):
        e.register(self.rows, self.snap)
        e.register(
            self.rows,
            dict(self.snap, date=(self.now.date() + timedelta(days=1)).isoformat()),
        )
        self.assertEqual(len(self.rows), 1)
        self.assertEqual(self.report()["cards"][0]["seen"], 2)
        self.assertEqual(self.report()["reviewed"], 0)

    def test_no_shortcuts(self):
        for action in ("start", "review", "retry"):
            with self.assertRaises(ValueError):
                self.act(action)
        self.start()
        with self.assertRaises(ValueError):
            self.act("accept", **self.spec)
        self.assertEqual(self.report()["reviewed"], 0)
        self.now += timedelta(days=7)
        self.assertEqual(self.report()["overdue"], 1)
        self.act("unknown", reason="样本不足")
        self.assertEqual(self.report()["overdue"], 0)
        self.assertEqual(self.report()["reviewed"], 0)

    def test_quality(self):
        self.start()
        for bad in [
            {"metric": "other"},
            {"trial": "old"},
            {"independent": False},
            {"cases": {"a": [0, 1]}},
            {"cases": {"a": [0, 1], "b": [1, 1], "c": [True, 1]}},
            {"observed": (self.now - timedelta(days=1)).isoformat()},
            {"observed": (self.now + timedelta(days=1)).isoformat()},
        ]:
            with self.assertRaises(ValueError):
                self.act("review", evidence=dict(self.proof, **bad))
        with self.assertRaises(ValueError):
            json.loads('{"a":0,"a":1}', object_pairs_hook=e.unique_keys)
        self.assertEqual(self.report()["reviewed"], 0)

    def test_retry(self):
        self.start()
        self.act("review", evidence=self.proof)
        self.assertEqual(self.report()["met"], 1)
        self.act("retry", reason="独立复验")
        self.start("run2")
        with self.assertRaises(ValueError):
            self.act("review", evidence=dict(self.proof, trial="run2"))
        self.act(
            "review",
            evidence=dict(
                self.proof, trial="run2", cases={"x": [0, 1], "y": [0, 1], "z": [1, 0]}
            ),
        )
        self.assertEqual(
            self.report()["cards"][0]["counts"], {"met": 1, "miss": 0, "harm": 1}
        )
        self.assertEqual(self.report()["reviewed"], 2)

    def test_miss(self):
        self.start()
        self.proof["cases"]["a"] = [0, 0]
        self.act("review", evidence=self.proof)
        self.assertEqual(self.report()["cards"][0]["result"], "miss")

    def test_rejected_and_withdrawn(self):
        self.act("reject", reason="不适用")
        e.register(self.rows, self.snap)
        self.assertEqual(len(self.rows), 1)
        self.act("retry", reason="新增证据")
        self.start()
        self.act("withdraw", reason="已撤回")
        self.assertEqual(self.report()["reviewed"], 0)
        self.assertEqual(self.report()["started"], 1)

    def test_nightly_and_privacy(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "资源调度" / self.snap["date"]
            folder.mkdir(parents=True)
            (folder / "report.json").write_text(json.dumps(sample()))
            d.publish(root)
            e.update(root, key="E0001", action="reject", reason="PRIVATE_REASON")
            page = d.publish(root).read_text()
            self.assertNotIn("PRIVATE_REASON", page)
            self.assertIn("未采纳", page)
            self.assertIn("PRIVATE_REASON", (root / "进化复核/复核.md").read_text())
            self.assertEqual(
                len(e.update(root)["cards"]),
                len(d.build(root, sample(), None)["issues"]),
            )
