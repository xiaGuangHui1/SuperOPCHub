"""Bounded daily discovery of independent portfolio homepages."""
import fcntl
import http.client
import ipaddress
import json
import os
import re
import socket
import sqlite3
import ssl
import time
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from services.local_search import indexer
from services.local_search.tokenize import to_index_text
from services.search.readsite import _Extractor

ZONE = timezone(timedelta(hours=8))
BOT = "SuperOPCHubBot"
UA = BOT + "/0.1 (+https://github.com/xiaGuangHui1/SuperOPCHub; polite crawler)"
QUERIES = (
    ("hackathon winner pitch personal portfolio about me", "我的黑客松复盘 个人博客"),
    ("startup pitch competition my portfolio", "我的创业大赛 路演 个人主页"),
    ("freelance brand designer my work portfolio", "独立设计师 品牌设计 我的作品集"),
    ("independent software developer my portfolio", "小程序 独立开发者 关于我"),
)
# Rotate subtopics rather than repeatedly sending the same four queries.
FOCUS = (
    ("", "AI", "open source", "mobile", "hardware", "education", "accessibility"),
    ("", "SaaS", "AI", "healthtech", "climate", "fintech", "robotics"),
    ("", "visual identity", "packaging", "typography", "branding", "logo", "UX"),
    ("", "web", "iOS", "Android", "frontend", "Python", "full stack"),
)
SKILL = re.compile(r"黑客松|创业大赛|路演|小程序|品牌设计|全栈|开发者|程序员|工程师|设计师|"
                   r"\bhackathons?\b|\bpitch(?:ing|ed)?\b|\b(?:developer|engineer|designer)\b|brand design", re.I)
IDENTITY = re.compile(r"关于我|我的作品|我是一|我是|我的项目|个人主页|个人博客|"
                      r"\b(?:i am|i['’]m|about me|my work|my projects|my portfolio|i build|i design)\b", re.I)
WORK = re.compile(r"项目|作品|案例|参赛|获奖|项目经验|开源|开发经历|\b(?:projects?|built|portfolio|"
                  r"case stud(?:y|ies)|experience|winner|awards?|open source)\b", re.I)
EXCLUDE = re.compile(r"高中生|初中生|小学生|未成年|高中在读|high school|middle school|under 18|"
                     r"\b(?:[1-9]|1[0-7])[- ]year[s -]+old|(?<!\d)(?:[1-9]|1[0-7])岁|"
                     r"记者报道|新闻中心|press release|登录后查看|请先登录|sign in to continue|"
                     r"verify you are human|subscribe to continue|患者|病历|诊断书|身份证|银行账号", re.I)
PRIVATE = re.compile(r"@|https?://|电话|微信号|手机号|邮箱|联络|地址|住址|出生|护照|"
                     r"\b(?:phone|email|address|born|passport|diagnosed|medical)\b|(?:\d[ .()-]*){6}", re.I)


class Skip(Exception):
    pass


def origin(url):
    try:
        u = urlsplit(url)
        h = u.hostname or ""
        if (u.scheme not in ("http", "https") or u.netloc.lower() != h or len(h)>253
                or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,63}", h)):
            return None
        return h.removeprefix("www."), "https://" + h + "/"
    except ValueError:
        return None


class PublicHTTPS(http.client.HTTPSConnection):
    def connect(self):
        # Resolve once and connect only to that public address, retaining TLS host checks.
        ips = [ipaddress.ip_address(a[4][0]) for a in socket.getaddrinfo(
            self.host, 443, type=socket.SOCK_STREAM)]
        if not ips or any(not a.is_global or a.is_multicast for a in ips):
            raise Skip("address")
        ip = min(ips, key=lambda a: a.version)
        with socket.create_connection((str(ip), 443), timeout=self.timeout) as sock:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def get(base, path, stats):
    stats["requests"] += 1
    limit = 512000
    with closing(PublicHTTPS(urlsplit(base).hostname, timeout=6, context=ssl.create_default_context())) as conn:
        conn.request("GET", path, headers={"User-Agent": UA, "Accept-Encoding":"identity"})
        with conn.getresponse() as response:
            body = response.read(limit+1)
            stats["bytes"] += len(body)
            if len(body)>limit or response.getheader("Content-Encoding","identity") != "identity":
                raise Skip("size_or_encoding")
            headers = response.headers
            if re.search(r"\b(?:noindex|none|nosnippet|noarchive)\b", " ".join(headers.get_all("X-Robots-Tag", [])), re.I):
                raise Skip("optout")
            return response.status, headers.get_content_type(), body.decode("utf-8-sig","replace")


class Page(_Extractor):
    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            meta = dict(attrs)
            if (meta.get("name") or "").lower() in ("robots",BOT.lower()) and re.search(
                r"\b(?:noindex|none|nosnippet|noarchive)\b",meta.get("content") or "",re.I):
                raise Skip("optout")
        super().handle_starttag(tag,attrs)


def extract(html):
    page = Page()
    page.feed(html)
    page.close()
    body = " ".join(page.parts)
    if EXCLUDE.search(body) or len(body.strip())<120:
        raise Skip("unsuitable")
    lines = []
    for line in re.split(r"[\n。！？]|(?<=\.)\s+",body):
        line = " ".join(line.split())
        if len(line)<6 or len(line)>320 or PRIVATE.search(line):
            continue
        if (SKILL.search(line) or WORK.search(line) or IDENTITY.search(line)) and line not in lines:
            lines.append(line)
    text = "\n".join(lines[:10])
    if len(text)<55 or not all(rx.search(text) for rx in (IDENTITY,SKILL,WORK)):
        raise Skip("weak")
    return text


def fetch(base, stats, request=get, sleep=time.sleep):
    code, kind, body = request(base, "/robots.txt", stats)
    delay = 1
    if code == 200:
        if "<html" in body.lower() or "�" in body:
            raise Skip("robots_unavailable")
        rules = RobotFileParser()
        rules.parse(body.splitlines())
        if not rules.can_fetch(BOT,base):
            raise Skip("optout")
        delay = max(delay, rules.crawl_delay(BOT) or 0)
        rate = rules.request_rate(BOT)
        if rate:
            delay = max(delay, rate.seconds / rate.requests)
        if delay > 10:
            raise Skip("delay")
    elif code not in (404,410):
        raise Skip("robots_unavailable")
    sleep(delay)
    code, kind, html = request(base, "/", stats)
    if code in (401,403,404,410,451):
        raise Skip("withdrawn")
    if code != 200 or kind not in ("text/html","application/xhtml+xml"):
        raise Skip("unavailable")
    return extract(html)


def blocked(data):
    path = data/"lessons.json"
    bans = json.loads(path.read_text()).get("blocked_hosts",[]) if path.exists() else []
    return indexer.exclusions(data) | {h.lower().removeprefix("www.") for h in bans}


def queries(day):
    sequence = (day - datetime(2026, 12, 18).date()).days
    return [" ".join((pair[(sequence + sequence//(2**(i+1))) % 2],
                      FOCUS[i][(sequence//2 + sequence//14) % len(FOCUS[i])])).strip()
            for i,pair in enumerate(QUERIES)]


def discover(q):
    import config  # load project settings
    from services.search.websearch import make_searcher
    return [hit.url for hit in make_searcher("baidu")._search_once(q, k=10)]


def candidates(day, known, stats, search):
    from services.search.websearch import _is_platform
    groups = []
    for q in queries(day):
        stats["search_calls"] += 1
        try:
            groups.append(search(q))
        except Exception:
            stats["search_errors"] += 1
    fresh = {}
    # Round-robin keeps one popular topic from using the whole daily read allowance.
    for i in range(10):
        for group in groups:
            if len(group)<=i:
                continue
            stats["hits"] += 1
            url = group[i]
            pair = origin(url)
            if not pair or _is_platform(url):
                continue
            h, base = pair
            if h in known or h in fresh:
                stats["duplicates"] += 1
                continue
            fresh[h] = base
    stats["unique_new"] = len(fresh)
    return list(fresh.values())[:12]


def commit(data, updates, stats, now):
    path = data/"local_index.db"
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw",uri=True,timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        excluded = blocked(data)
        for h, (base, text) in updates.items():
            old = db.execute("SELECT rowid,status FROM docs WHERE host=?", (h,)).fetchone()
            if old and old[1] != "discovered":
                continue
            if h in excluded:
                text = None
            if old:
                db.execute("DELETE FROM docs_fts WHERE rowid=?", (old[0],))
                db.execute("DELETE FROM docs WHERE rowid=?", (old[0],))
            if not text:
                stats["retired"] += int(bool(old))
                continue
            rid = db.execute("""INSERT INTO docs
                (host,url,name,role,skills,industry,filing,has_agent,status,text,summary,emails,cached_text,updated_at)
                VALUES (?,?,?,'','','','unknown','unknown','discovered',?,'','','',?)""",
                (h,base,h,text,now.isoformat(timespec="seconds"))).lastrowid
            db.execute("INSERT INTO docs_fts(rowid,tokens) VALUES (?,?)",(rid,to_index_text(text)))
            stats["refreshed" if old else "added"] += 1
        if excluded != blocked(data):
            raise RuntimeError("removal list changed")
        stats["total"] = db.execute("SELECT count(*) FROM docs").fetchone()[0]
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("index integrity")
        db.execute("INSERT INTO docs_fts(docs_fts) VALUES('integrity-check')")


def run(data, now=None, search=discover, read=fetch):
    now = now or datetime.now(ZONE)
    day = now.date()
    root = data/"growth"
    root.mkdir(exist_ok=True,mode=0o700)
    path = data/"local_index.db"
    start = time.monotonic()
    stats = Counter()
    def pause():
        return (root/"PAUSE").exists() or (data/"PAUSE").exists()
    with (root/".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        folder = root/day.isoformat()
        if pause():
            return "paused"
        if folder.exists():
            return "daily-limit"
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            known = {h.lower().removeprefix("www.") for h, in db.execute("SELECT host FROM docs")}
            due = db.execute("""SELECT host,url,updated_at FROM docs WHERE status='discovered'
                AND updated_at<? ORDER BY updated_at,host LIMIT 12""",
                ((now-timedelta(days=14)).isoformat(),)).fetchall()
        bans = blocked(data)
        known.update(bans)
        folder.mkdir(mode=0o700)
        before = path.stat().st_size
        updates = {}
        (folder/"start.json").write_text(json.dumps({"started": now.isoformat(), "before":before}))
        stale = {h for h,_,ts in due if ts < (now-timedelta(days=30)).isoformat()}
        queue = [url for _,url,_ in due] + candidates(day,known,stats,search)
        for url in queue:
            if pause():
                return "paused"
            if time.monotonic()-start > 210:
                stats["time_limit"] += 1
                break
            pair = origin(url)
            if not pair:
                continue
            h,base = pair
            if h in blocked(data):
                updates[h]=(base,None)
                continue
            stats["attempts"] += 1
            try:
                text = read(base,stats)
            except Skip as exc:
                reason = str(exc)
                stats[reason] += 1
                if reason in ("withdrawn","optout","unsuitable","weak") or h in stale:
                    updates[h]=(base,None)
            except Exception:
                stats["fetch_errors"] += 1
                if h in stale:
                    updates[h]=(base,None)
            else:
                updates[h]=(base,text)
        if pause():
            return "paused"
        commit(data, updates, stats, now)
        stats["index_bytes_delta"] = path.stat().st_size-before
        stats["elapsed_ms"] = int(1000*(time.monotonic()-start))
        for key in ("added","retired","refreshed","attempts","requests","bytes","hits","duplicates","search_errors"):
            stats.setdefault(key, 0)
        report = {"day":day.isoformat(),"queries":queries(day),"stats":dict(stats),
                  "llm_calls":0,"provider":"baidu","cost_fen":None}
        (folder/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
        lines = ["# 网站发现日报 " + day.isoformat(),"",
                 f"新增 {stats['added']} 站，更新 {stats['refreshed']} 站，撤下 {stats['retired']} 站。索引共 {stats['total']} 条记录。","",
                 f"搜索接口请求 {stats['search_calls']} 次，返回 {stats['hits']} 条，去重筛选后有 {stats['unique_new']} 个新域名。",
                 f"尝试读取 {stats['attempts']} 站，网页及规则请求 {stats['requests']} 次，读取 {stats['bytes']} 字节。",
                 f"用时 {stats['elapsed_ms']/1000:.1f} 秒，索引增量 {stats['index_bytes_delta']} 字节。",
                 "未调用大模型。未接入供应商账单，实际费用未知。","",
                 "只计公开站点，未验证站主身份、合作意愿或履历。"]
        labels = {"optout":"站点拒绝", "robots_unavailable":"无法确认抓取规则",
                  "weak":"证据不足","unsuitable":"内容不符合要求","unavailable":"首页不可用",
                  "size_or_encoding":"大小或编码限制","withdrawn":"页面已撤回或访问受限",
                  "address":"非公开地址","delay":"等待时间过长","fetch_errors":"网络或解析失败",
                  "search_errors":"搜索请求失败","time_limit":"触发时间限制"}
        lines.extend(["", "## 跳过及错误统计",""])
        lines.extend(f"- {label} {stats[key]} 次" for key,label in labels.items() if stats[key])
        (folder/"日报.md").write_text("\n".join(lines)+"\n")
        return dict(stats)


if __name__ == "__main__":
    os.umask(0o077)
    print(run(indexer.DATA_DIR))
    from services.crawl.directory import run as index_profiles
    print("directory", index_profiles(indexer.DATA_DIR))
