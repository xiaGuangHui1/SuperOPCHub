import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from services.evolve import goals as g

DAY = date(2026, 1, 1)


class GoalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = g.connect(self.root)
        self.addCleanup(self.db.close)

    def view(self, days):
        return g.analyze(
            self.db.execute("SELECT * FROM observations").fetchall(),
            DAY + timedelta(days=days),
        )

    def test_window(self):
        k = g.enroll(self.db, "yes", DAY)
        with self.assertRaises(ValueError):
            g.follow(self.db, k, "mutual", "yes", DAY + timedelta(days=6))
        self.assertEqual(self.view(6)["stages"]["mutual"]["waiting"], 1)
        g.follow(self.db, k, "mutual", "unknown", DAY + timedelta(days=7))
        with self.assertRaises(ValueError):
            g.follow(self.db, k, "mutual", "no", DAY + timedelta(days=8))
        self.assertIsNone(self.view(8)["stages"]["mutual"]["known_rate"])
        self.assertEqual(self.view(8)["stages"]["mutual"]["bounds"], [0, 1])
        self.assertEqual(self.view(29)["stages"]["started"]["eligible"], 0)

    def test_missing_bounds(self):
        for fit, answer in [
            ("yes", "yes"),
            ("yes", None),
            ("no", "no"),
            ("no", "unknown"),
        ]:
            k = g.enroll(self.db, fit, DAY)
            if answer:
                g.follow(self.db, k, "mutual", answer, DAY + timedelta(days=7))
        data = self.view(30)
        self.assertEqual(data["stages"]["mutual"]["due"], 1)
        self.assertEqual(data["relations"][0]["gap_bounds"], [0, 1])
        self.assertEqual(data["relations"][1]["gap_bounds"], [-1, 1])

    def test_cost_and_independent_observation(self):
        for fit, value, minutes in [
            ("yes", "yes", 20),
            ("yes", "no", 10),
            ("no", "no", 15),
            ("no", "yes", None),
        ]:
            k = g.enroll(self.db, fit, DAY)
            g.follow(self.db, k, "started", value, DAY + timedelta(days=30), minutes)
        x = self.view(30)
        self.assertEqual(x["by_fit"]["yes"]["minutes_per_start"], 30)
        self.assertIsNone(x["by_fit"]["no"]["minutes_per_start"])
        self.assertEqual(x["burden"]["minutes_per_start"], 45)
        self.assertIsNone(x["relations"][1]["gap_bounds"])

    def test_simulation(self):
        self.assertEqual(
            g.simulate(), {"fit": "A", "mutual": "B", "started": "C", "per_hour": "B"}
        )
        low, high = g.possible_links(100, 60, 50)
        self.assertLess(low["given_yes"], low["given_no"])
        self.assertGreater(high["given_yes"], high["given_no"])
        self.assertEqual({low["both"], high["both"]}, {10, 50})

    def test_private_records_not_passed(self):
        calls = []

        def model(prompt, data):
            calls.append(data)
            return {
                "model": "fixture",
                "data": {
                    "goal": "a",
                    "proxy": "b",
                    "guardrail": "c",
                    "experiment": "d",
                    "hypotheses": [{"claim": "x", "alternative": "y", "refute": "z"}]
                    * 3,
                },
            }

        first = g.research(self.root, self.db, model)
        key = g.enroll(self.db, "yes", DAY)
        second = g.research(self.root, self.db, model)
        self.assertTrue(first["new_call"])
        self.assertFalse(second["new_call"])
        self.assertEqual(calls, [g.INPUT])
        text = (Path(second["path"]) / "report.json").read_text()
        self.assertNotIn(key, text)
        self.assertEqual(json.loads(text)["actual"]["enrolled"], 1)

    def test_empty(self):
        self.assertIsNone(self.view(60)["stages"]["started"]["bounds"])
        self.assertEqual(self.view(60)["enrolled"], 0)
