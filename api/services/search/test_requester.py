import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from models.schemas import DemandCardOut
from services.search import requester as r


class RequesterTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.rows = [dict(id=str(i), owner_id="me", verified=True,
                          url=f"https://site{i}.example/?q=hidden#frag") for i in range(4)]
        self.rows[2]["verified"] = False
        self.rows[3]["owner_id"] = "other"
        self.mock(r.records, "fetch_records_by_owner").return_value = self.rows
        self.read = self.mock(r.readsite, "read_site")
        self.read.return_value = SimpleNamespace(ok=True, text="研发产品 me@example.org")
        self.idea = self.mock(r.demand, "_structured")
        self.idea.return_value = r.Suggestion(target="找参赛伙伴", keywords=["路演", "me@example.org"],
                                              rationale="互补", excerpts=["研发产品", "虚构"])
        self.mock(r.demand, "_from_text_only").return_value = DemandCardOut(target="普通需求")

    def mock(self, obj, attr):
        p = patch.object(obj, attr)
        self.addCleanup(p.stop)
        return p.start()

    def post(self, ids, login=True):
        with patch("main._auth_user", return_value={"id":"me"}) if login else patch("main.users_db.get_session_user", return_value=None):
            return self.client.post("/api/search/demand", json={
                "text":"找黑客松伙伴", "sites":[dict(record_id=i, role="产品") for i in ids]})

    def test_auth_before_read(self):
        self.assertEqual(self.post("0", False).status_code, 401)
        for ids in ("02", "03", "00", "04"):
            self.assertEqual(self.post(ids).status_code, 403)
        self.assertEqual(self.post("0123").status_code, 422)
        self.read.assert_not_called()
        self.idea.assert_not_called()

    def test_evidence(self):
        card = self.post("01").json()["card"]
        self.assertEqual([s["excerpt"] for s in card["requester_sites"]], ["研发产品", ""])
        self.assertEqual(card["keywords"], ["路演"])
        self.assertNotIn("me@example.org", str(self.idea.call_args))
        self.assertCountEqual([c.args[0] for c in self.read.call_args_list],
                              ["https://site0.example/", "https://site1.example/"])

    def test_partial(self):
        self.read.side_effect = lambda url: SimpleNamespace(ok="site0" in url, text="研发产品")
        card = self.post("01").json()["card"]
        self.assertTrue(card["requester_sites"][1]["error"])
        self.assertEqual(card["target"], "找参赛伙伴")

    def test_unavailable(self):
        self.read.side_effect = TimeoutError()
        card = self.post("0").json()["card"]
        self.assertIn("仅按", card["requester_note"])
        self.idea.assert_not_called()

    def test_no_evidence(self):
        self.idea.return_value.excerpts = ["虚构"]
        self.assertEqual(self.post("0").json()["card"]["target"], "普通需求")

    def test_plain(self):
        with patch.object(r.demand, "make_demand_card", return_value=DemandCardOut(target="直接搜索")):
            self.assertEqual(self.post("", False).json()["card"]["target"], "直接搜索")
        self.read.assert_not_called()

    def test_home_city_is_not_a_job_location(self):
        self.read.return_value = SimpleNamespace(ok=True, text="常住上海，研发产品")
        self.idea.return_value = r.Suggestion(target="找上海壁画画师", keywords=["上海", "墙绘"],
            rationale="待确认", excerpts=["常住上海"], cities=["上海"])
        req = SimpleNamespace(text="找壁画画师", sites=[SimpleNamespace(record_id="0",role="个人")])
        card = r.contextual_card(req,"me")
        self.assertEqual(card.requester_sites[0].city_hint, "上海")
        self.assertNotIn("上海", card.target)
        self.assertEqual(card.keywords,["墙绘"])
        self.assertFalse(card.service_city)
        req.sites[0].role="产品"
        self.assertFalse(r.contextual_card(req,"me").requester_sites[0].city_hint)
        req.sites[0].role="个人"
        self.idea.return_value.excerpts=["常住杭州"]
        self.assertFalse(r.contextual_card(req,"me").requester_sites[0].city_hint)
