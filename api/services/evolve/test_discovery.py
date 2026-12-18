from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from services.evolve import discovery as d, lab


def plan(*args):
    return d.Proposal(queries=["个人博客参赛", "团队项目路演"])


def pairs(before, after, unread=0):
    def arm(n):
        return dict(full=n, partial=0, unread=unread, sites=[dict(host="a.test", read=True, level=n)], query="q")
    return [dict(baseline=arm(b), candidate=arm(a)) for b, a in zip(before, after)]


class DiscoveryTests(TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        m = patch.object(lab, "DATA", Path(t.name))
        m.start()
        self.addCleanup(m.stop)
        self.root = lab.DATA / "study"
        self.now = int(d.time.time())

    def test_private_and_deduplicated(self):
        q = "黑客松 private@example.org"
        r = lab.capture(q, "web", [], 10)
        for _ in range(2):
            d.observe(r, q, [])
        d.observe("x", "unrelated", [])
        self.assertEqual(d.signals(self.now)["contest"]["issues"], {"empty": 1})
        with lab.database() as db:
            self.assertNotIn("private", str(list(map(tuple,db.execute("SELECT * FROM discovery_signals")))))
        self.assertEqual(d.signals(self.now+31*d.DAY), {})

    def test_feedback(self):
        q = "参加创业比赛"
        row = dict(id="website", pages_read=1, facts=["a"], verdict="match")
        r = lab.capture(q, "web", [row], 0)
        d.observe(r, q, [row])
        self.assertEqual(d.signals(self.now), {})
        lab.feedback(dict(trace_id=r, host="website", actor="tester", ok=False, attribution="extract"))
        self.assertEqual(d.signals(self.now)["contest"]["issues"], {"extract": 1})

    def test_anchors_and_history(self):
        a = d.validate("contest", plan(), [])
        self.assertTrue(a["queries"][0].startswith("黑客松"))
        self.assertTrue(a["queries"][1].startswith("创业大赛"))
        with self.assertRaises(ValueError):
            d.validate("contest", plan(), [{"proposal":a}])
        with self.assertRaises(ValueError):
            d.Proposal(queries=["person@example.org","创业比赛"])

    def test_metrics(self):
        probe = d.PROBES["contest"][0]
        for text,n in [("记者报道 我参加黑客松并路演",0), ("我从未参加黑客松路演",0),
                       ("我参加了黑客松",1), ("我参加黑客松并路演",2)]:
            self.assertEqual(d.score("contest",probe,text),n)

    def test_comparable_search_and_shared_cache(self):
        queries, pages = [], []
        def search(q,k):
            queries.append((q,k))
            return [SimpleNamespace(url="https://one.example/?private=1", snippet="我参加了黑客松路演")]
        def read(url):
            pages.append(url)
            return SimpleNamespace(ok=True, text="网站介绍")
        result = d.experiment("contest", d.validate("contest",plan(),[]), search, read)
        self.assertEqual(len(queries),4)
        self.assertEqual(pages,["https://one.example/"])
        self.assertEqual(result[0]["candidate"]["full"],0)
        self.assertEqual(d.decision(result),"insufficient")

    def test_gate(self):
        self.assertEqual(d.decision(pairs([0,0],[1,1])),"review")
        self.assertEqual(d.decision(pairs([0,0],[1,0])),"insufficient")
        self.assertEqual(d.decision(pairs([0,1],[1,0])),"regression")
        self.assertEqual(d.decision(pairs([0,0],[1,1],1)),"incomplete")

    def test_review_is_not_activation(self):
        d.observe("a","找黑客松伙伴",[])
        self.assertEqual(d.run(self.root, now=self.now, designer=plan,
                               evaluate=lambda *_:pairs([0,0],[1,1])), "review")
        self.assertEqual(len(list(self.root.glob("*/review-request.json"))),1)
        self.assertEqual(d.run(self.root,now=self.now+d.DAY),"idle")
        with lab.database() as db:
            self.assertFalse(lab.get(db,"active",""))

    def test_stop_and_resume(self):
        self.assertEqual(d.run(self.root),"idle")
        (self.root/"PAUSE").touch()
        self.assertEqual(d.run(self.root,"contest"),"paused")
        (self.root/"PAUSE").unlink()
        def designer(key,issues,past):
            p = plan()
            p.queries = [q+"新"*len(past) for q in p.queries]
            return p
        for day in range(3):
            state=d.run(self.root,"contest" if not day else None,now=self.now+day*d.DAY,
                        designer=designer,evaluate=lambda *_:pairs([0,0],[0,0]))
            self.assertEqual(state,"insufficient")
            self.assertEqual(d.run(self.root,now=self.now+day*d.DAY),"daily-limit")
        self.assertEqual(d.run(self.root,now=self.now+3*d.DAY),"idle")
        self.assertEqual(d.run(self.root,now=self.now+8*d.DAY),"idle")

    def test_service_failure_is_not_negative_evidence(self):
        def fail(*args):
            raise TimeoutError("secret")
        with self.assertRaises(TimeoutError):
            d.run(self.root,"contest",designer=plan,evaluate=fail)
        self.assertEqual(d.run(self.root,"contest"),"daily-limit")
        self.assertNotIn("secret",next(self.root.glob("*/error.json")).read_text())
        self.assertFalse(list(self.root.glob("*/report.json")))

    def test_report_uses_counts_not_model_claims(self):
        past = [{"scores": [{"baseline":[0,1,0], "candidate":[0,0,0]}] * 2}]
        record = dict(day="2026-12-18", status="incomplete", family="contest",
                      issues={"retry":1}, proposal={"hypothesis":"凭空归因"},
                      diagnosis=d.diagnosis(past), pairs=pairs([0,0],[0,0],1))
        report = d.markdown(record)
        self.assertNotIn("凭空归因",report)
        self.assertIn("2 条部分线索", report)
        self.assertEqual(report.count("读取失败 0 次"), 2)

    def test_contest_replay(self):
        probe = d.PROBES["contest"][0]
        cases = [
            ("关于我。黑客松获奖者路演时间表", 0),
            ("我计划参加黑客松并路演", 0),
            ("新闻中心 我参加黑客松并路演", 0),
            ("I never won the hackathon. I pitched at demo day.", 0),
            ("我参加了黑客松。路演由队友负责。", 1),
            ("我参加了黑客松。没有负责路演。", 1),
            ("我参加了黑客松。由我负责项目路演。", 2),
            ("I won a hackathon. I pitched at demo day.", 2),
            ("我参加了黑客松并路演", 2),
            ("我参加了创业比赛并路演", 0),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(d.score("contest", probe, text), expected)
        startup = d.PROBES["contest"][1]
        self.assertEqual(d.score("contest", startup, "I won startup funding. I pitched."), 0)
        self.assertEqual(d.score("contest", startup, "I won a startup competition. I pitched."), 2)

    def test_separate_candidates_do_not_complete_each_other(self):
        q = "找黑客松路演伙伴"
        entry = dict(verdict="match", facts=["我参加了黑客松"], pages_read=1)
        pitch = dict(entry, facts=["我负责项目路演"])
        both = dict(entry, facts=entry["facts"] + pitch["facts"])
        for rows, expected in [
            ([], "empty"), ([dict(both, pages_read=0)], "no_body"),
            ([entry], "missing_pitch"), ([pitch], "missing_entry"),
            ([entry, pitch], "split"), ([both], "ok"),
            ([dict(both, gaps=["意愿未知"]), entry], "weak"),
            ([dict(entry, facts=["关于我。黑客松获奖者路演时间表"])], "missing_both"),
        ]:
            self.assertEqual(d.classify("contest", q, rows), expected)
        self.assertEqual(d.classify("contest", "找黑客松队友", [entry]), "ok")

    def test_gap_drives_next_rewrite_without_raw_text(self):
        q = "黑客松路演私人请求"
        d.observe("a", q, [dict(facts=["我参加了黑客松 private@example.org"], pages_read=1)])
        issues = dict(d.signals(self.now)["contest"]["issues"])
        self.assertEqual(issues, {"missing_pitch": 1})
        with patch("services.llm.structured_completion", return_value=plan()) as model:
            d.propose("contest", issues, [dict(proposal={"queries":[]}, scores=[],
                                              gaps={"candidate":{"missing_entry":2}})])
            prompt = model.call_args.args[0][1]["content"]
            self.assertIn("上轮正文缺口", prompt)
            self.assertIn("missing_pitch", prompt)
            self.assertNotIn("private", prompt)
            self.assertNotIn("私人请求", prompt)

    def test_experiment_tracks_missing_evidence(self):
        def search(q, k):
            return [SimpleNamespace(url="https://one.example")]
        def read(url):
            return SimpleNamespace(ok=True, text="我参加了黑客松")
        result = d.experiment("contest", d.validate("contest", plan(), []), search, read)
        self.assertEqual(d.gaps(result)["candidate"], {"missing_pitch":1, "missing_both":1})
        self.assertEqual(d.decision(result), "insufficient")
