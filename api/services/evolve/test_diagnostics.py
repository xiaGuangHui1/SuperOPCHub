import json
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from services.evolve import diagnostics as d


def sample():
    return {
        "date": datetime.now(d.ZONE).date().isoformat(),
        "usage": dict.fromkeys(["seconds", "calls", "output_tokens", "input_bytes"], 0),
        "limits": dict.fromkeys(
            ["seconds", "calls", "output_tokens", "input_bytes"], 100
        ),
        "governance": [20, 20],
        "tasks": [
            {
                "task": k,
                "state": "done",
                "reason": "",
                "outcome": "checked",
                "source_day": None,
                "today": {"seconds": 1, "runs": 1, "calls": 0},
            }
            for k in d.TASKS
        ],
    }


class DiagnosticTest(unittest.TestCase):
    def test_unknown_vs_zero(self):
        data = sample()
        self.assertIsNone(d.public({}))
        missing = d.snapshot(Path.cwd(), data, None)
        self.assertIn("缺少同日", d.findings(missing)[0]["title"])
        live = d.public(
            {
                "report": {
                    "day": data["date"],
                    "votes": 0,
                    "errors": 0,
                    "empty": 0,
                    "searches": 1,
                    "replay": {"holdout": 0},
                    "private": "hidden",
                }
            }
        )
        self.assertNotIn("private", live)
        self.assertIn(
            "反馈不足", d.findings(d.snapshot(Path.cwd(), data, live))[0]["title"]
        )
        with self.assertRaises(ValueError):
            d.number(-1)

    def test_governance_first(self):
        data = sample()
        data["governance"] = [19, 20]
        data["tasks"][0]["state"] = "failed"
        snap = d.build(Path.cwd(), data, None)
        self.assertEqual(snap["issues"][0]["priority"], 0)
        self.assertEqual(snap["trial"]["state"], "blocked")
        self.assertFalse(snap["trial"]["applied"])

    def test_order(self):
        state = d.snapshot(Path.cwd(), sample(), None)
        tasks = state["tasks"]
        for k in d.EXPERIMENTS:
            tasks[k]["info"] = {"wins": 0, "losses": 0}
        tasks["metric_audit"]["info"] = {"fragile": 1, "hits": 2}
        result = d.structural_trial(tasks, False)
        self.assertEqual(result["state"], "review")
        self.assertEqual(set(result["baseline"]), set(result["proposed"]))
        half = result["comparisons"][1]
        self.assertEqual(half["current"]["selected"], ["charter", "goals", "autopilot"])
        self.assertEqual(
            half["candidate"]["selected"], ["charter", "goals", "metric_audit"]
        )
        self.assertEqual(d.replay(tasks, d.TASKS, 0)["selected"], [])
        self.assertEqual(len(result["comparisons"][-1]["current"]["selected"]), 6)

    def test_untrusted_data(self):
        self.assertNotIn("</script><img", d.render({"name": "</script><img src=x>"}))
        row = {"task": "goals", "path": "/tmp/report.json"}
        with self.assertRaises(ValueError):
            d.local_result(Path("/not-study"), row)

    def test_private_fields_and_publish(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            data = sample()
            dest = root / "资源调度" / data["date"]
            dest.mkdir(parents=True)
            file = root / "goals" / "report.json"
            file.parent.mkdir()
            file.write_text(
                json.dumps(
                    {
                        "actual": {
                            "enrolled": 3,
                            "token": "PRIVATE_TOKEN",
                            "stages": {
                                "mutual": {"due": 1},
                                "started": {"due": 0, "eligible": 0},
                            },
                        }
                    }
                )
            )
            data["tasks"][1]["path"] = str(file)
            src = dest / "report.json"
            raw = json.dumps(data)
            src.write_text(raw)
            body = d.publish(root).read_text()
            self.assertNotIn("PRIVATE_TOKEN", body)
            self.assertNotIn(str(root), body)
            self.assertNotIn("__DATA__", body)
            self.assertIn("到期待登记", body)
            self.assertEqual(src.read_text(), raw)
