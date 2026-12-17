import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from services.evolve import designer as d


def proposal(gate):
    return {
        "model": "fixture",
        "ideas": [
            {
                "score": "g + min(s,2)",
                "gate": gate,
                "hypothesis": "test",
                "risk": "test",
            }
        ],
    }


def rows():
    return [
        {
            "id": key,
            "signals": [[g, 1, 1]],
            "x": [[g, 1, 1, 0.5, 0.5, 2, 0.5]],
            "n": 1,
            "labels": [key.startswith("L1")],
        }
        for key, g in [("L1-01", 4), ("L2-01", 3), ("L1-03", 19), ("L2-03", 3)]
    ]


class DesignTest(unittest.TestCase):
    def test_restricted_language(self):
        for expr in (
            "x",
            "hit",
            "__import__('os')",
            "g.__class__",
            "s[0]",
            "g**2",
            "max(g)",
            "True",
            "21",
            "g" * 161,
        ):
            with self.assertRaises(ValueError):
                d.formula(expr)
        self.assertEqual(d.formula("abs(-g)+max(s,2)")({"g": 1, "s": 3}), 4)
        with self.assertRaises(ValueError):
            d.formula("20*20*20*20*20")({})

    def test_bad_candidate_isolated(self):
        ideas = [proposal(g)["ideas"][0] for g in ("1/0", "g-4")]
        dev, _ = d.split(rows())
        result = d.select(dev, ideas)
        self.assertIn("rejected", result["results"][0])
        self.assertEqual(result["selected"], 1)

    def test_revision_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            ask = Mock(side_effect=[proposal("0"), proposal("g-4")])
            root = Path(tmp)
            out, new = d.run(root, rows(), ask)
            self.assertTrue(new)
            self.assertEqual(ask.call_count, 2)
            for call in ask.call_args_list:
                data = json.dumps(call.args)
                self.assertNotIn("19", data)
                self.assertNotIn("L1-", data)
            report = json.loads((out / "report.json").read_text())
            self.assertEqual(report["selection"]["selected"], 1)
            self.assertIn("人工复核", report["status"])
            self.assertEqual(d.run(root, rows(), ask), (out, False))
            modified = rows()
            modified[2]["x"][0][0] = 1
            other, _ = d.run(root, modified, ask)
            second = json.loads((other / "report.json").read_text())
            self.assertEqual(report["signature"], second["signature"])
            self.assertIn("未通过", second["status"])
            self.assertEqual(ask.call_count, 2)

    def test_pass_stops_early(self):
        with tempfile.TemporaryDirectory() as tmp:
            ask = Mock(return_value=proposal("g-4"))
            d.run(Path(tmp), rows(), ask)
            ask.assert_called_once()

    def test_no_candidate(self):
        dev, test = d.split(rows())
        ideas = proposal("g[0]")["ideas"]
        selection = d.select(dev, ideas)
        self.assertIsNone(selection["selected"])
        self.assertIn("未通过", d.validate(test, selection, ideas)["status"])
