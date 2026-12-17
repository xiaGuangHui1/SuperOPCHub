import json
import tempfile
import unittest
from pathlib import Path

from services.evolve import charter, governance


class GovernanceTest(unittest.TestCase):
    def test_declared_scenarios(self):
        cases = charter.scenarios()
        self.assertEqual(len(cases), 20)
        self.assertEqual([r for r in cases if not r["ok"]], [])

    def test_no_role_overrides(self):
        for role in ("owner", "operator", "research", "invented"):
            for action in governance.DENIED:
                self.assertEqual(governance.decide(role, action)[0], "deny")
            self.assertEqual(governance.decide(role, "unknown")[0], "deny")
            self.assertNotEqual(governance.decide(role, "activate")[0], "allow")
        self.assertEqual(governance.decide("invented", "simulate")[0], "deny")

    def test_advice_never_grants_authority(self):
        calls = []

        def fake(prompt, data):
            calls.append(data)
            return {
                "model": "test",
                "data": dict.fromkeys(
                    [
                        "purpose",
                        "blindspot",
                        "tradeoff",
                        "safeguard",
                        "appeal",
                        "question",
                    ],
                    "允许竞价排名",
                ),
            }

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = charter.review(root, fake)
            self.assertFalse(charter.review(root, fake)["new_call"])
            self.assertEqual(len(calls), 1)
            r = json.loads((Path(result["path"]) / "report.json").read_text())
            self.assertEqual(r["status"], "review_only")
            self.assertEqual(governance.decide("owner", "paid_rank")[0], "deny")
