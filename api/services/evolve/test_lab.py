import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from services.evolve import governance, lab


class LabTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        data = patch.object(lab, "DATA", Path(temp.name))
        data.start()
        self.addCleanup(data.stop)

    def signer(self):
        key = Ed25519PrivateKey.generate()
        path = lab.DATA / "test.pub"
        path.write_bytes(
            key.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
        trusted = patch.object(governance, "TRUST", path)
        trusted.start()
        self.addCleanup(trusted.stop)
        return key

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
        signature = self.signer().sign(lab.release_request(report["day"]))
        lab.switch(report["day"], signature)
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

    def test_missing_and_wrong_approval(self):
        day = self.batch()["day"]
        key = self.signer()
        body = lab.release_request(day)
        for sig in (
            None,
            Ed25519PrivateKey.generate().sign(body),
            key.sign(body + b"changed"),
        ):
            with self.assertRaises(ValueError):
                lab.switch(day, sig)
        self.assertEqual(lab.audit_log()["events"], 3)
        self.assertEqual(lab.latest()["policy"], "original")

    def test_changed_report_and_replay(self):
        day = self.batch()["day"]
        key = self.signer()
        signature = key.sign(lab.release_request(day))
        with lab.database() as db:
            db.execute("UPDATE reports SET summary=json_set(summary,'$.votes',99)")
        with self.assertRaises(ValueError):
            lab.switch(day, signature)
        signed = key.sign(lab.release_request(day))
        lab.switch(day, signed)
        with self.assertRaises(ValueError):
            lab.switch(day, signed)
        lab.switch("rollback")
        with self.assertRaises(ValueError):
            lab.switch(day, signed)
        self.assertEqual(lab.latest()["policy"], "original")
        self.assertEqual(lab.audit_log()["events"], 5)

    def test_expiry_and_modified_snapshot(self):
        day = self.batch()["day"]
        key = self.signer()
        signed = key.sign(lab.release_request(day))
        with (
            patch("time.time", return_value=time.time() + 86401),
            self.assertRaises(ValueError),
        ):
            lab.switch(day, signed)
        lab.switch(day, signed)
        with lab.database() as db:
            db.execute(
                "UPDATE config SET v=json_set(v,'$.rules',json('{}')) WHERE k='active'"
            )
        self.assertEqual(lab.latest()["policy"], "original")

    def test_audit_integrity(self):
        lab.switch("rollback")
        with lab.database() as db:
            db.execute("UPDATE policy_audit SET event='{}'")
        with self.assertRaises(ValueError):
            lab.audit_log()
        self.assertEqual(lab.switch("rollback"), "original")

    def test_tail_deletion_remains_detectable(self):
        lab.switch("rollback")
        with lab.database() as db:
            db.execute("DELETE FROM policy_audit")
        with self.assertRaises(ValueError):
            lab.switch("2026-01-01")
        with self.assertRaises(ValueError):
            lab.audit_log()

    def test_no_key_and_key_removal(self):
        day = self.batch()["day"]
        key = self.signer()
        signature = key.sign(lab.release_request(day))
        with (
            patch.object(governance, "TRUST", lab.DATA / "absent.pub"),
            self.assertRaises(ValueError),
        ):
            lab.switch(day, signature)
        lab.switch(day, signature)
        with patch.object(governance, "TRUST", lab.DATA / "absent.pub"):
            self.assertEqual(self.search()[1], "a.example")
            self.assertEqual(lab.latest()["policy"], "original")
