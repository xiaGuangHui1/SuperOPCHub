import json
import sqlite3
import tempfile
import unittest
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from services.crawl import grow as g
from services.local_search import indexer, query

INTRO = "I am a software developer and hackathon winner with a portfolio of open source projects."
HTML = f"<h1>About me</h1><p>{INTRO}</p><p>My contact email is private@example.org</p><p>Welcome to my homepage.</p>"


class GrowthTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.path = self.data/"local_index.db"
        self.now = datetime(2026,12,18,tzinfo=g.ZONE)
        self.base = {"original.org":dict(host="original.org",name="old",url="https://original.org",
                     text="original", industry="",role="", skills="",filing="",has_agent="",status="profiled")}
        indexer.publish(self.base,self.path,self.data)
        for obj,k,v in [(indexer,"DB_PATH",self.path),(indexer,"DATA_DIR",self.data),
                        (query,"DB_PATH",self.path),(query,"load_lessons",lambda:{})]:
            m=patch.object(obj,k,v)
            m.start()
            self.addCleanup(m.stop)

    def batch(self, urls, day=0, read=lambda *_:g.extract(HTML)):
        return g.run(self.data,self.now+timedelta(days=day),lambda _:urls,read)

    def test_dedupe_and_rebuild(self):
        r = self.batch(["https://original.org/", "https://www.new.org/?x=y","https://new.org/a"])
        self.assertEqual((r["added"],r["attempts"],r["total"]), (1,1,2))
        self.assertEqual(self.batch([]),"daily-limit")
        self.assertEqual(self.batch(["https://new.org/"],1).get("attempts",0),0)
        with patch.object(indexer,"_collect_from_pg",return_value=self.base):
            indexer.build()
        hit=query.search("黑客松")["items"][0]
        self.assertEqual(hit["status"],"discovered")
        self.assertNotIn("@",hit["snippet"])
        self.assertEqual(hit["emails"],[])
        self.assertEqual(hit["url"],"https://www.new.org/")

    def test_decline_and_refresh(self):
        self.batch(["https://new.org"])
        self.assertEqual(self.batch([],15,lambda *_:"I am a designer with brand design projects")["refreshed"],1)
        self.assertEqual(query.search("黑客松")["total"],0)
        self.assertEqual(query.search("品牌设计")["total"],1)
        def withdraw(*args):
            raise g.Skip("optout")
        self.assertEqual(self.batch([],30,withdraw)["retired"],1)
        self.assertEqual(query.search("品牌设计")["total"],0)

    def test_robots(self):
        for code,body in [(200,"User-agent: *\nDisallow: /"),(403,""),(503,"")]:
            calls=[]
            def request(base,path,stats):
                calls.append(path)
                return code,"text/plain",body
            with self.assertRaises(g.Skip):
                g.fetch("https://one.org/",Counter(),request,lambda _:None)
            self.assertEqual(calls,["/robots.txt"])

    def test_content(self):
        for prefix in ['<meta NAME="robots" content="NOINDEX">','<meta name="SuperOPCHubBot" content="none">',
                       "高中生", "high school student", "记者报道", "请先登录"]:
            with self.assertRaises(g.Skip):
                g.extract(prefix+HTML)
        with self.assertRaises(g.Skip):
            g.extract("a tutorial "*90)

    def test_filters_and_budget(self):
        (self.data/"removed.json").write_text('{"removed.org":{}}')
        (self.data/"lessons.json").write_text('{"blocked_hosts":["blocked.org"]}')
        r=self.batch(["https://www.removed.org", "https://blocked.org","http://127.0.0.1",
                      "https://name@example.org","https://a.org:8080","https://github.com/abc"])
        self.assertEqual(r["total"],1)
        r=g.run(self.data,self.now+timedelta(days=1),
                lambda q:["https://"+str(abs(hash(q)))+"x"+str(i)+".org" for i in range(10)],
                lambda *_:INTRO)
        self.assertEqual((r["attempts"],r["search_calls"]),(12,4))

    def test_new_removal_while_fetching(self):
        def read(*args):
            (self.data/"removed.json").write_text('{"new.org":{}}')
            return INTRO
        self.assertEqual(self.batch(["https://new.org"],read=read)["total"],1)

    def test_pause(self):
        (self.data/"PAUSE").touch()
        self.assertEqual(self.batch(["https://new.org"]),"paused")

    def test_rollback(self):
        with patch.object(g,"to_index_text",side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.batch(["https://new.org"])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM docs").fetchone()[0],1)

    def test_timeout_and_long_term_retirement(self):
        def timeout(*_):
            raise TimeoutError
        self.batch(["https://new.org"])
        self.assertEqual(self.batch([],15,timeout)["total"],2)
        self.assertEqual(self.batch([],31,timeout)["total"],1)

    def test_daily_mix_and_robots_delay(self):
        self.assertNotEqual(g.queries(self.now.date()), g.queries(self.now.date()+timedelta(days=1)))
        calls=[]
        def request(base,path,stats):
            if path == "/robots.txt":
                return 200,"text/plain","User-agent: SuperOPCHubBot\nCrawl-delay: 4"
            return 200,"text/html",HTML
        self.assertIn("developer", g.fetch("https://test.org/", Counter(), request, calls.append))
        self.assertEqual(calls,[4])
