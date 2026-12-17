import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from services.evolve import metric_audit as audit

RULE = {"minimum": 1, "veto": True}
Y = ["Y", "yes"]
N = ["N", "no"]
U = ["U", ""]


class MetricAuditTest(unittest.TestCase):
    def test_embedded_tokens(self):
        self.assertTrue(audit.embedded_only("javascript", {"java"}))
        self.assertFalse(audit.embedded_only("java开发和javascript", {"java"}))
        self.assertFalse(audit.embedded_only("javascript后端", {"java", "后端"}))
        self.assertFalse(audit.embedded_only("other", set()))

    def test_no_cross_person_evidence(self):
        self.assertEqual(audit.verdict([[Y, U], [U, Y]], RULE), "unknown")
        self.assertEqual(audit.verdict([[N, Y], [Y, N]], RULE), "no")
        self.assertEqual(audit.verdict([[N, Y], [Y, Y]], RULE), "yes")
        self.assertEqual(audit.verdict([], RULE), "unknown")
        self.assertEqual(audit.verdict([[Y, N]], {"minimum": 0.5, "veto": True}), "no")

    def test_blind(self):
        cases = json.loads(audit.CHECKS.read_text())
        tasks, indices = audit.blind(cases)
        self.assertTrue(all(set(r) == {"id", "need", "must", "card"} for r in tasks))
        self.assertNotIn(cases[-1]["cards"][3], [r["card"] for r in tasks])
        self.assertEqual(sorted(indices), list(range(len(tasks))))

    def test_quotes(self):
        tasks = [{"card": "yes", "must": ["x"]}]
        for rows in [
            [],
            [{"id": 0, "facts": [N]}],
            [{"id": 0, "facts": [Y]}] * 2,
            [{"id": 1, "facts": [U]}],
            [{"id": 0, "facts": [["U", "yes"]]}],
        ]:
            with self.assertRaises(ValueError):
                audit.verified({"rows": rows}, tasks, [0])
        self.assertEqual(
            audit.verified({"rows": [{"id": 0, "facts": [Y]}]}, tasks, [0]), [[Y]]
        )

    def test_denominators(self):
        cases = [
            {"cards": ["不接单"], "expected": "no", "keys": ["接单"]},
            {"cards": [], "expected": "unknown", "keys": ["接单"]},
        ]
        rows = audit.compare(cases, [[N]], RULE)
        m = audit.metrics(cases, rows, RULE)
        self.assertEqual(
            (m["cards"], m["queries"], m["old_false"], m["new_false"]), (1, 2, 1, 0)
        )

    def test_development_only(self):
        rows = [
            {"id": "L1-01", "triggers": [["private"]]},
            {"id": "L1-03", "triggers": [["hidden"]]},
        ]
        self.assertEqual(audit.critic_input(rows), audit.critic_input(rows[:1]))
        self.assertNotIn("private", json.dumps(audit.critic_input(rows)))

    def test_cache_after_validation(self):
        with tempfile.TemporaryDirectory() as root:
            call = Mock(return_value={"data": []})
            with self.assertRaises(ValueError):
                audit.cached(Path(root), "a", [], call, lambda x: x.index(1))
            self.assertTrue(audit.cached(Path(root), "a", [], call, len)[1])
            self.assertFalse(audit.cached(Path(root), "a", [], call, len)[1])
            self.assertEqual(call.call_count, 2)
