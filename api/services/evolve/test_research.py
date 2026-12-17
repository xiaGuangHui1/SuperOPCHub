import unittest

from services.evolve import research as r

SOURCES = {
    "engine": {"items": ["Reciprocal rank fusion"]},
    "paper": {"items": ["Fusion functions"]},
}


def sample(name, hit):
    return {"id": name, "e": [1], "labels": [hit]}


class ResearchTest(unittest.TestCase):
    def test_no_source(self):
        _, code = r.experiment([sample("L1-01", True), sample("L1-03", True)], {})
        self.assertIsNone(code)

    def test_bounded(self):
        with self.assertRaises(ValueError):
            r.compile_candidate("linear", "2+2")
        with self.assertRaises(KeyError):
            r.compile_candidate("arbitrary", 1)
        for family in ("rrf", "linear"):
            code = r.compile_candidate(family, 4)
            ranks = r.run(code, [[], [0, 0], [0, 2, 1]])
            self.assertEqual(ranks[:2], [[], [0, 1]])
            self.assertEqual(ranks[2][0], 1)

    def test_holdout_does_not_select(self):
        base = [sample("L1-01", False), sample("L1-03", True)]
        wide = [sample("L1-01", True), sample("L1-03", False)]
        report, _ = r.experiment(base, SOURCES, wide)
        self.assertEqual(report["selected"]["depth"], 24)
        self.assertEqual(report["losses"], ["L1-03"])
        self.assertIn("未通过", report["status"])
        wide[1]["labels"] = [True]
        second, _ = r.experiment(base, SOURCES, wide)
        self.assertEqual(report["selected"], second["selected"])
        self.assertFalse(second["wins"])

    def test_untrusted_title(self):
        self.assertEqual(
            r.parse(
                "recent",
                "<div class='list-title mathjax'><span>Title:</span> Ranking &amp; Search</div>",
            ),
            ["Ranking & Search"],
        )
        self.assertNotIn("example", r.compile_candidate("rrf", 2))
