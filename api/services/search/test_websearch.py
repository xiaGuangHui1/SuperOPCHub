import os
import unittest
from unittest.mock import patch, Mock

from models.schemas import DemandCardOut
from services.search import agent, websearch as web


class LiveTests(unittest.TestCase):
    @patch.dict(os.environ, {"SEARCH_PROVIDER": "tavily", "BAIDU_API_KEY": "fake"}, clear=True)
    def test_only_live_falls_back(self):
        self.assertTrue(web.make_live_searcher().fallback)
        with self.assertRaises(RuntimeError):
            web.make_searcher("tavily")
        os.environ["TAVILY_API_KEY"] = "fake"
        self.assertIsInstance(web.make_live_searcher(), web.TavilySearcher)

    @patch.dict(os.environ, {}, clear=True)
    def test_no_config(self):
        with self.assertRaises(RuntimeError):
            web.make_live_searcher()
        with self.assertRaises(RuntimeError):
            web.make_searcher("unknown")

    def run_query(self, response):
        tool = web.BaiduSearcher("fake")
        step = agent.AgentStep(action="search", query="参赛 路演 伙伴 https://example.org a@example.org 13800000000")
        with patch.object(agent, "structured_completion", return_value=step), patch.object(
                web.httpx, "post", return_value=response) as post:
            hits, trace = agent.run(DemandCardOut(target="路演"), tool, max_steps=1)
        self.assertEqual(post.call_args_list[0].kwargs["json"]["messages"][0]["content"], "参赛 路演 伙伴")
        return hits, trace

    def test_zero_results_and_retry(self):
        response = Mock()
        response.json.return_value = {"references": []}
        hits, trace = self.run_query(response)
        self.assertEqual(hits, [])
        self.assertIn("百度请求 2 次", trace[-1])

    def test_failure_is_not_empty(self):
        response = Mock()
        response.json.return_value = {"code": 401}
        with self.assertRaises(agent.AgentUnavailable):
            self.run_query(response)

    def test_timeout_during_decision_fallback(self):
        with patch.object(agent, "structured_completion", side_effect=TimeoutError()), patch.object(
                web.httpx, "post", side_effect=TimeoutError()), self.assertRaises(agent.AgentUnavailable):
            agent.run(DemandCardOut(target="路演"), web.BaiduSearcher("fake"), max_steps=1)
