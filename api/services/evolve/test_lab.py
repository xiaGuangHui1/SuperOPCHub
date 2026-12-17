import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from services.evolve import lab


class LabTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        data = patch.object(lab, "DATA", Path(temp.name))
        data.start()
        self.addCleanup(data.stop)

    def search(self, query="找插画师", source="local"):
        items = [
            {"host": h} for h in ["a.example", "b.example", "c.example", "d.example"]
        ]
        receipt = lab.capture(query, source, items, 5)
        self.assertTrue(receipt)
        return receipt, items[0]["host"]

    def test_receipt(self):
        receipt, host = self.search()
        vote = {
            "trace_id": receipt,
            "host": host,
            "actor": "browserXYZ",
            "ok": False,
            "attribution": "extract",
        }
        self.assertFalse(lab.feedback(vote)["duplicate"])
        self.assertTrue(lab.feedback(vote)["duplicate"])
        for bad in [{"host": "other"}, {"ok": 1}, {"trace_id": "unknown"}]:
            with self.assertRaises(ValueError):
                lab.feedback({**vote, **bad})
        with (
            patch("time.time", return_value=time.time() + 86401),
            self.assertRaises(ValueError),
        ):
            lab.feedback(vote)
        self.assertEqual(lab.review()["reasons"], {"extract": 1})
        for text in ("a.example", "browserXYZ", "插画师"):
            self.assertNotIn(
                text.encode(), (lab.DATA / "evolution.sqlite").read_bytes()
            )
        with patch("time.time", return_value=time.time() + 31 * 86400):
            self.assertEqual(lab.review()["votes"], 0)

    def test_demo(self):
        self.assertEqual(
            [d["original"] != d["candidate"] for d in lab.demo()],
            [False, True, False, False],
        )
        self.assertIsNone(lab.latest()["report"])

    def batch(self, repeat=False, regress=False):
        start = int(time.time()) - 500
        for i in range(70):
            with patch("time.time", return_value=start + i):
                receipt, host = self.search()
                lab.feedback(
                    {
                        "trace_id": receipt,
                        "host": host,
                        "actor": str(i % 3 if repeat else i),
                        "ok": regress and i == 69,
                        "attribution": "ranking",
                    }
                )
        return lab.review()

    def test_activation(self):
        report = self.batch()
        self.assertTrue(report["eligible"])
        self.assertEqual(report["replay"]["holdout"], 21)
        self.assertEqual(self.search()[1], "a.example")
        lab.switch(report["day"])
        self.assertEqual(self.search("插画师")[1], "b.example")
        self.assertEqual(self.search("前端")[1], "a.example")
        self.assertEqual(self.search(source="web")[1], "a.example")
        with patch("time.time", return_value=time.time() + 8 * 86400):
            self.assertEqual(self.search()[1], "a.example")
        lab.switch("rollback")
        self.assertEqual(self.search()[1], "a.example")
        self.assertNotIn("example", json.dumps(lab.latest()))

    def test_repeat(self):
        report = self.batch(repeat=True)
        self.assertEqual(report["replay"]["holdout"], 0)
        with self.assertRaises(ValueError):
            lab.switch(report["day"])

    def test_regression(self):
        report = self.batch(regress=True)
        self.assertEqual(report["replay"]["regressions"], 1)
        self.assertFalse(report["eligible"])
