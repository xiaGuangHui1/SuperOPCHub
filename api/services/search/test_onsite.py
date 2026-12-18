from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from services.search import onsite as o, agent
from services.evolve import discovery as d
from models.schemas import DemandCardOut


class OnsiteTests(TestCase):
    def test_location(self):
        for line in ["在上海施工的案例", "公司不在上海", "客户地址上海", "项目位于上海", "不承接上海订单"]:
            self.assertFalse(o.local_clue("上海", line))
        self.assertEqual(o.local_clue("上海市", "工作室位于上海浦东"), "位于上海")
        self.assertTrue(o.local_clue("上海", "可到上海施工"))

    def test_directory(self):
        html = ''.join(f'<a href="{u}">画师</a>' for u in [
            '/painter/1.html', '/painter/1.html?ab', '//other.example/painter/4.html',
            '/find.html', 'https://wallchina.cn/painter/2.html'])
        with patch.object(o.readsite, '_fetch_html', return_value=(html, '')) as fetch:
            self.assertEqual(o.painters("杭州"), [])
            self.assertEqual(o.painters("上海"), [o.DIRECTORY+'/painter/1.html',o.DIRECTORY+'/painter/2.html'])
            fetch.assert_called_once()

    def test_more_than_one_source_and_budget(self):
        class Tool:
            provider = 'test'
            fallback = False
            requests = 0
            def search(self, q):
                self.requests += 1
                return [agent.SearchHit(url=f'https://a{self.requests}.example')]
        tool = Tool()
        card = DemandCardOut(target='画壁画',service_city='上海')
        with patch.object(o, 'painters', return_value=[]), patch.object(o.readsite, 'read_profile') as read:
            read.return_value = SimpleNamespace(ok=True, title='画师', description='',text='西安墙绘',to_text=lambda:'')
            rows,_ = agent.run(card,tool,max_reads=4)
            self.assertEqual(tool.requests,3)  # directory + three profiles exhaust the read budget
            self.assertEqual(len(rows),3)
            self.assertTrue(all(not r['area_clue'] for r in rows))
            self.assertEqual(read.call_count,3)

    def test_study(self):
        probe = d.PROBES["mural"][0]
        self.assertEqual(d.family("画壁画"), "mural")
        self.assertEqual(d.score("mural",probe,"上海墙绘施工案例"),1)
        self.assertEqual(d.score("mural",probe,"承接上海墙绘施工"),2)
        self.assertEqual(d.classify("mural","墙绘",[{"id":"a"}]),"local_shortage")
