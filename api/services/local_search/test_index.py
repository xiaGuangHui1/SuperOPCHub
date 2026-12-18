import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from services.local_search import indexer, query, tokenize


class SearchIndexTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.text = self.root / "text"
        self.text.mkdir()
        self.db = self.root / "test.db"
        self.docs = {}
        for h, text in [
            ("a", "我参加黑客松并负责路演"), ("b", "Hackathon winner"),
            ("c", "黑客技术与安全"), ("d", "一位创业伙伴"),
            ("e", "独立开发者"), ("f", "创业大赛参赛记录"),
        ]:
            self.docs[h] = dict(host=h, name=h, url="https://"+h, text=text,
                                role="", skills="", industry="", filing="unknown",
                                has_agent="no", status="profiled", updated_at="2026-01-01")
        for attr, value in [("DB_PATH", self.db), ("load_lessons", lambda: {})]:
            m = patch.object(query, attr, value)
            m.start()
            self.addCleanup(m.stop)
        self.build()

    def build(self):
        indexer.publish(self.docs, self.db, self.root)

    def hits(self, q, **kwargs):
        return {item["host"] for item in query.search(q, **kwargs)["items"]}

    def test_english_and_chinese(self):
        for q in ["黑客松", "Hackathon", "hackathons", "黑客松 hackathon"]:
            self.assertEqual(self.hits(q), {"a", "b"})
        self.assertEqual(self.hits("黑客"), {"c"})
        self.assertNotIn("黑客", tokenize.terms("找一位黑客松伙伴"))

    def test_relaxation(self):
        self.assertEqual(self.hits("找一位有黑客松或创业比赛经验的参赛伙伴"), {"a", "b", "f"})
        self.assertEqual(self.hits("黑客松 路演"), {"a"})
        self.assertEqual(self.hits("一位"), set())

    def test_pages(self):
        self.assertEqual(self.hits("黑客松 路演", page=2, size=1), set())
        pages = [self.hits("黑客松", page=n, size=1) for n in [1,2,3]]
        self.assertEqual(pages[0] | pages[1], {"a","b"})
        self.assertFalse(pages[0] & pages[1])
        self.assertFalse(pages[2])

    def test_cache_is_additive(self):
        (self.text/"e.txt").write_text("导航" * 500 + "参加 Hackathon 研发小程序 demo@example.org")
        self.build()
        self.assertIn("e", self.hits("独立开发者"))
        row = query.search("小程序")["items"][0]
        self.assertIn("小程序",row["snippet"])
        self.assertNotIn("@",row["snippet"])
        self.assertEqual(row["updated_at"],"2026-01-01")
        self.assertIn("e", self.hits("黑客松"))
        (self.text/"e.txt").unlink()
        indexer.reindex(self.db, self.db)
        self.assertNotIn("e", self.hits("黑客松"))

    def test_removal(self):
        (self.text/"ghost.txt").write_text("黑客松")
        (self.text/"a.txt").write_text("黑客松")
        (self.root/"removed.json").write_text(json.dumps({"a":{}}))
        self.assertEqual(self.hits("黑客松"), {"b"})
        self.build()
        self.assertEqual(self.hits("黑客松"), {"b"})
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("select count(*) from docs").fetchone()[0], 5)

    def test_dead_and_blocked(self):
        self.docs["a"]["status"]="dead"
        self.docs["b"]["status"]="blocked"
        self.build()
        for status in ["","dead","blocked"]:
            self.assertFalse(self.hits("黑客松", status=status))

    def test_atomic_failure(self):
        old = self.db.read_bytes()
        with patch.object(indexer,"to_index_text", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.build()
        self.assertEqual(old,self.db.read_bytes())
        (self.root/"removed.json").write_text("{")
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(old,self.db.read_bytes())
