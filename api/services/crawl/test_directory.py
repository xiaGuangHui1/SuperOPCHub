import json
import unittest
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from services.crawl import directory as d
from services.local_search import query, indexer
from services.search import onsite


def sample(name, place="上海市"):
    return (f"<title>{name}墙绘画师个人主页-作品</title><h1>{name}</h1><p>{place}</p>"
            "<p>作品：5 访问：30</p>上海项目案例 关于画师 绘画经验：五年 擅长风格：插画 风景油画 简介：电话13800000000")


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root/"local_index.db"
        for mod, attr, value in [(query,"DB_PATH",self.db),(query,"load_lessons",lambda:{}),
                                  (indexer,"DB_PATH",self.db),(indexer,"DATA_DIR",self.root)]:
            ctx = patch.object(mod,attr,value)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.other = {"test.cn":dict(host="test.cn",url="https://test.cn",name="样例",role="",skills="",
                                    industry="",filing="unknown",has_agent="unknown",status="profiled",text="网站")}
        indexer.publish(self.other,self.db,self.root)
        self.now = datetime.now(d.grow.ZONE)
        self.paths = []
        self.robots = ""
        self.pages = {"/painter/1.html":sample("画师甲","浙江省 杭州市"),"/painter/2.html":sample("画师乙"),
                      "/painter/3.html":sample("画师丙")}

    def request(self,base,path,stats):
        self.paths.append(path)
        if path == "/robots.txt":
            return 200,"text/plain",self.robots
        if path.startswith("/painter/"):
            return (200,"text/html",self.pages[path]) if path in self.pages else (404,"text/html","")
        return 200,"text/html",''.join(f'<a href="{k}"></a>' for k in self.pages)

    def collect(self, days=0):
        return d.run(self.root,self.now+timedelta(days=days),self.request,lambda _:None)

    def search(self):
        return query.search("上海 找一个画壁画的人 墙绘 上海")["items"]

    def test_link_and_identity(self):
        good = d.BASE+"/painter/1.html"
        html = ''.join(f'<a href="{u}"></a>' for u in [good,good+"?query=x","//evil.test/painter/2.html",
            "/painter/1.html#x","/painter/1.html/other","https://x@wallchina.cn/painter/2.html"])
        self.assertEqual(d.links(html),{onsite.identity(good):good})
        with self.assertRaises(d.grow.Skip):
            d.parse(good,'<meta name="robots" content="noindex">'+sample("画师甲"))
        with self.assertRaises(d.grow.Skip):
            d.parse(good,sample("画师甲").replace("作品：5","作品：0"))

    def test_roundtrip(self):
        self.assertEqual(self.collect()["added"],3)
        self.assertEqual(self.collect(),"daily-limit")
        self.assertEqual(self.paths.count("/painter/2.html"),1)
        hits=self.search()
        self.assertEqual([h["name"] for h in hits],["画师乙","画师丙","画师甲"])
        self.assertNotIn("上海",hits[-1]["summary"])
        self.assertNotIn("13800000000",str(hits))
        with patch.object(indexer,"_collect_from_pg",return_value=self.other):
            indexer.build()
        self.assertEqual(len(self.search()),3)
        (self.root/"removed.json").write_text(json.dumps([hits[0]["host"]]))
        self.assertEqual(len(self.search()),2)
        (self.root/"removed.json").write_text('["www.wallchina.cn"]')
        self.assertEqual(self.search(),[])
        self.assertEqual(self.collect(1)["retired"],3)

    def test_pause_and_rules(self):
        (self.root/"PAUSE").touch()
        self.assertEqual(self.collect(),"paused")
        self.assertEqual(self.paths,[])
        (self.root/"PAUSE").unlink()
        self.robots="User-agent: *\nDisallow: /painter/1.html"
        self.assertEqual(self.collect()["added"],2)
        self.assertNotIn("/painter/1.html",self.paths)
        self.robots="User-agent: *\nDisallow: /"
        self.assertEqual(self.collect(1)["retired"],2)

    def test_retirement_and_timeout(self):
        self.collect()
        self.pages.pop("/painter/2.html")
        self.assertEqual(self.collect(16)["retired"],1)
        def offline(*args):
            raise TimeoutError()
        report = d.run(self.root,self.now+timedelta(days=17),offline)
        self.assertEqual(report["network"],1)
        self.assertEqual(len(self.search()),2)
        self.assertEqual(d.run(self.root,self.now+timedelta(days=48),offline)["profiles"],0)

    def test_repeated_breadcrumb_name(self):
        raw = sample("测试画师", "上海市 上海市").replace("<h1>", "<nav>上海市 &gt; 测试画师</nav><h1>")
        row = d.parse(d.BASE + "/painter/88.html",raw)
        self.assertIn("所在地为上海市", row["summary"])
        self.assertNotIn("测试画师",row["summary"])
        with self.assertRaisesRegex(d.grow.Skip, "missing_header"):
            d.parse(row["url"],raw.replace("作品：5", "作品：0"))
