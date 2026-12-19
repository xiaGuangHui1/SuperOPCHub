import json
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase

from services.crawl import grow, sources as s


class SourceTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data=Path(tmp.name)
        self.now=datetime.now(grow.ZONE)
        self.requests=[]
        self.rules=""
        self.title=None
        self.html="".join(f'<a href="/designer/{i}.html">sample</a>' for i in [1,1,2,3])
        self.urls=["https://design.test/list"]

    def request(self,base,path,stats):
        self.requests.append((base,path))
        if path=="/robots.txt":
            return 200,"text/plain",self.rules
        if path=="/list":
            return 200,"text/html",self.html
        return 200,"text/html",f"<title>{self.title or path}</title>摄影师 设计师 画师 个人简介 作品集 private@example.org"

    def collect(self,day=0):
        return s.run(self.data,self.now+timedelta(days=day),lambda q:self.urls,self.request,lambda delay:None)

    def test_distinct_and_review_only(self):
        result=self.collect()
        self.assertEqual(len(self.requests),4)
        self.assertEqual(result["stats"]["review"],1)
        self.assertEqual(result["rows"][0]["links"],3)
        self.assertFalse((self.data/"local_index.db").exists())
        for path in self.data.glob("sources/*/*"):
            self.assertNotIn("private",path.read_text())
            self.assertNotIn("/designer/1",path.read_text())
        self.assertEqual(self.collect(),"daily-limit")
        self.assertEqual(self.collect(1)["rows"],[])

    def test_same_page(self):
        self.title="同一目录"
        self.assertEqual(self.collect()["rows"][0]["state"],"weak")

    def test_adversarial_links(self):
        for url in ["http://localhost/", "https://user@a.test/x", "https://a.test:443/list",
                    "https://a.test/?q=private", "https://a.test/../account"]:
            self.assertIsNone(s.safe(url))
        h=self.html.replace('/designer/3.html','//malicious.test/designer/3.html')
        self.assertEqual(s.groups("https://design.test/list",h),[])
        with self.assertRaises(grow.Skip):
            s.groups("https://design.test/list",'<meta name="robots" content="noindex">'+self.html)

    def test_rules_and_pause(self):
        (self.data/"PAUSE").touch()
        self.assertEqual(self.collect(),"paused")
        (self.data/"PAUSE").unlink()
        self.rules="User-agent: *\nDisallow: /designer/"
        self.assertEqual(self.collect()["rows"][0]["state"],"optout")
        self.assertEqual(len(self.requests),2)

    def test_budget(self):
        self.urls=[f"https://domain{i}.test/list" for i in range(10)]
        (self.data/"removed.json").write_text(json.dumps(["domain0.test"]))
        result=self.collect()
        self.assertEqual(result["stats"]["attempts"],24)
        self.assertEqual(len(self.requests),24)
        self.assertNotIn("domain0.test",str(result))

    def test_examples_separate_from_discovery(self):
        result=s.run(self.data,self.now,lambda q:[],self.request,lambda _:None,{"设计":"https://design.test/list"})
        self.assertEqual(result["stats"]["empty_queries"],3)
        self.assertEqual(result["rows"][0]["source"],"example")

    def test_profile_search_starts_at_homepage(self):
        self.urls=["https://design.test/grapher/123/"]
        self.collect()
        self.assertEqual(self.requests[1][1],"/")
