import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from services.evolve import autopilot as agent


def cases():
    return [
        {
            "id": "L1-01",
            "n": 1,
            "signals": [[1, 0, 0], [1, 1, 1]],
            "labels": [False, True],
        },
        {"id": "L1-02", "n": 1, "signals": [[2, 1, 1]], "labels": [True]},
        {"id": "L2-01", "n": 1, "signals": [[0, 0, 0]], "labels": [False]},
        {"id": "L1-03", "n": 1, "signals": [[0, 0, 0]], "labels": [True]},
        {"id": "L2-03", "n": 1, "signals": [[0, 0, 0]], "labels": [False]},
    ]


class TestAutopilot(unittest.TestCase):
    def test_holdout_and_veto(self):
        rows = cases()
        report = agent.experiment(rows)
        self.assertEqual(report["wins"], ["L2-03"])
        self.assertEqual(report["losses"], ["L1-03"])
        self.assertIn("未通过", report["status"])
        rows[3]["signals"] = [[3, 1, 1]]
        changed = agent.experiment(rows)
        self.assertEqual(report["history"], changed["history"])
        self.assertEqual(report["policy"], changed["policy"])
        self.assertIn("人工复核", changed["status"])

    def test_improve_then_stop(self):
        report = agent.experiment(cases())
        history = report["history"]
        self.assertEqual(len(history), len({r["policy"] for r in history}))
        kept = [r for r in history if r["adopted"]]
        self.assertEqual(len(kept), 2)
        self.assertTrue(all(r["gains"] and not r["losses"] for r in kept))
        self.assertEqual(report["development"]["hits"], 2)
        self.assertEqual(report["development"]["empty"], 1)

    def test_cache_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = cases()
            first, new = agent.run(root, rows)
            self.assertTrue(new)
            with patch.object(agent, "experiment", side_effect=AssertionError):
                self.assertEqual(agent.run(root, rows), (first, False))
            rows[0]["signals"][0][0] += 1
            other, new = agent.run(root, rows)
            self.assertNotEqual(first, other)
            self.assertTrue(new)
            self.assertEqual(json.loads((other / "features.json").read_text()), rows)

    def test_reject_invalid_splits(self):
        with self.assertRaises(ValueError):
            agent.experiment(cases()[:-1])
        with self.assertRaises(ValueError):
            agent.experiment(cases() * 2)

    def test_baseline_and_stability(self):
        signals = [[0, 0, 0], [0, 0, 0], [3, 1, 1]]
        self.assertEqual(agent.rank(2, signals, agent.BASE), [0, 1])
        self.assertEqual(agent.rank(2, signals, (True, 1, 0)), [2, 0, 1])
        self.assertEqual(agent.rank(2, signals, (False, 1, 1)), [])
