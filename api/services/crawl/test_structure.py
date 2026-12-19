import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from services.crawl import sources as s


class LearningTests(TestCase):
    def setUp(self):
        t=TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.data=Path(t.name)
        self.urls=[]
        self.now=datetime.now(s.grow.ZONE)
        self.names=["测试甲","测试乙","测试丙","测试丁"]
        self.change=False
        self.optout=False
        self.work=True

    def request(self,base,path,stats):
        self.urls.append(path)
        if path=="/robots.txt":
            return 200,"text/plain",""
        if path=="/":
            return 200,"text/html","".join(f'<a href="/makers/{i}.html">{name}</a>' for i,name in enumerate(self.names))
        n=int(path.split("/")[-1].split(".")[0])
        name=self.names[n]
        style="other" if self.change and n==3 else "portfolio"
        header='<meta name="robots" content="noindex">' if self.optout and n==3 else ""
        work=f'<div class="{style}">作品：3</div>' if self.work else "<footer>作品集</footer>"
        return 200,"text/html",f"""{header}<title>{name} 画师</title><h1>{name}</h1>
            <p class="intro">个人简介</p>{work}<footer>private@example.org</footer>"""

    def collect(self):
        result=s.run(self.data,self.now,lambda q:["https://people.test/"],self.request,lambda _:None)
        folder=self.data/"sources"/self.now.date().isoformat()
        for file in folder.iterdir():
            contents=file.read_text()
            self.assertNotIn("测试",contents)
            self.assertNotIn("private@",contents)
            self.assertNotIn("/makers/0",contents)
        return result["rows"][0], folder/"structure-review.json"

    def test_induction(self):
        row,file=self.collect()
        self.assertEqual(row["route"],"learned")
        self.assertEqual(row["study"]["passed"],2)
        self.assertEqual(row["study"]["rule"]["work"],"div.portfolio")
        self.assertEqual(len(set(self.urls)),6)
        self.assertEqual(json.loads(file.read_text())["action"],"manual_review_only")

    def test_drift_no_refit(self):
        self.change=True
        row,file=self.collect()
        self.assertEqual(row["study"]["state"],"drift")
        self.assertEqual(row["study"]["misses"],{"work":1})
        self.assertFalse(file.exists())

    def test_duplicate(self):
        self.names[3]=self.names[0]
        row,file=self.collect()
        self.assertEqual(row["study"]["misses"]["identity"],1)
        self.assertFalse(file.exists())

    def test_insufficient(self):
        self.names.pop()
        row,file=self.collect()
        self.assertEqual(row["study"]["state"],"insufficient")
        self.assertFalse(file.exists())

    def test_optout(self):
        self.optout=True
        row,file=self.collect()
        self.assertEqual(row["state"],"optout")
        self.assertFalse(file.exists())

    def test_no_work(self):
        self.work=False
        row,file=self.collect()
        self.assertFalse(row["study"]["rule"])
        self.assertFalse(file.exists())

    def test_reject_routes(self):
        for path in ("logout","admin","download","api/users","account","delete","edit","private/redirect","admin/user"):
            html="".join(f'<a href="/{path}/{i}">姓名</a>' for i in range(4))
            self.assertFalse(s.groups("https://site.test/",html))

    def test_one_unusable_training_page_only(self):
        self.names.append("测试戊")
        original=self.request
        def request(base,path,stats):
            if path=="/makers/1.html":
                return 200,"text/html","<title>暂时无内容</title>"
            return original(base,path,stats)
        self.request=request
        row,file=self.collect()
        self.assertEqual(row["skipped_training"],1)
        self.assertEqual(row["study"]["passed"],2)
        self.assertTrue(file.exists())

    def test_failed_validation_never_replaced(self):
        self.names.append("测试戊")
        self.change=True
        row,file=self.collect()
        self.assertEqual(row["study"]["passed"],1)
        self.assertNotIn("/makers/4.html",self.urls)
        self.assertFalse(file.exists())

    def test_works_bound_to_profile(self):
        url="https://people.test/makers/128/"
        page=s.structure.Fields()
        page.feed(''.join(f'<a href="{u}">图</a>' for u in [
            "/makers/128/case-73-1.html","/makers/128/case-73-1.html",
            "/makers/129/case-11-2.html","https://other.test/makers/128/case-11-3.html"]))
        self.assertEqual(s.structure.work_links(page,url),set())
        page.feed('<a href="/makers/128/case-99-8.html">图</a>')
        self.assertEqual(s.structure.work_links(page,url),{"profile/case-{n}-{n}.html"})
