"""Public portfolio directory adapter. Store minimal professional fields per profile."""
import fcntl
import http.client
import json
import os
import re
import sqlite3
import time
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from services.crawl import grow
from services.local_search.tokenize import to_index_text

BASE = "https://www.wallchina.cn"
HOST = "wallchina.cn"
PROFILE = re.compile(r"/painter/([1-9][0-9]{0,11})\.html", re.I)
SHANGHAI = "/find/is_hot/1/province_id/9/goodtype_id/0.html"
STYLES = ("插画", "卡通", "工笔画", "国画山水", "国画人物", "书法", "风景油画", "人物油画",
          "抽象油画", "超写实油画", "古建彩画", "喷绘", "喷画结合", "涂鸦", "墙绘设计", "浮雕")


def key(url):
    try:
        p = urlsplit(url)
        if p.scheme in ("https", "http") and p.netloc.lower() in (HOST, "www."+HOST):
            m = PROFILE.fullmatch(p.path)
            if m:
                return HOST + "/painter/" + m[1]
    except ValueError:
        pass
    return ""


def links(html):
    page = grow.Page()
    page.feed(html)
    page.close()
    found = {}
    for href, _ in page.links:
        try:
            identifier = key(urljoin(BASE + "/", href))
        except ValueError:
            continue
        if identifier:
            found[identifier] = BASE + identifier[len(HOST):] + ".html"
    return found


def parse(url, html):
    identifier = key(url)
    page = grow.Page()
    page.feed(html)
    page.close()
    body = " ".join(" ".join(page.parts).split())
    title = re.match(r"^([\w· ]{2,32}?)墙绘画师个人主页", page.title.strip())
    if not identifier or not title or grow.EXCLUDE.search(body):
        raise grow.Skip("unsuitable")
    name = title[1].strip()
    if grow.PRIVATE.search(name) or re.search(r"\d{4}", name):
        raise grow.Skip("unsuitable")
    # Read only the profile header. Galleries, city selectors and recommendations
    # commonly mention other cities, and are not evidence of the artist's base.
    # Breadcrumb and profile repeat the name. Match the nearest header only.
    header = re.search(re.escape(name) + r"\s+(?!"+re.escape(name)+r"\s+)([一-鿿 ]{2,24}?)\s*(?:认证画师\s*)?作品\s*[:：]\s*([1-9]\d{0,5})\b", body)
    about = re.search(r"关于画师.{0,120}?擅长风格\s*[:：]\s*(.{1,120}?)(?:简\s*介|联系方式|关注|$)", body)
    if not header:
        raise grow.Skip("missing_header")
    if not about:
        raise grow.Skip("missing_about")
    place = header[1].strip()
    if not re.fullmatch(r"(?:[一-鿿]{2,10}(?:省|自治区|市)\s*)?[一-鿿]{2,10}(?:市|州|地区|盟)|上海|北京|重庆|天津", place):
        raise grow.Skip("invalid_location")
    styles = "、".join(s for s in STYLES if s in about[1])
    if not styles:
        raise grow.Skip("missing_style")
    city = place.split()[-1]
    if city in ("市辖区", "市辖县") and place.split()[0] in ("上海市", "北京市", "天津市", "重庆市"):
        city = place.split()[0]
    summary = f"墙绘画师 · 主页所在地为{city} · 作品 {header[2]} 件"
    return dict(host=identifier, url=BASE + identifier[len(HOST):] + ".html", name=name,
                role="墙绘画师", skills=styles, summary=summary,
                text=summary + "\n擅长风格：" + styles)


def store(data, updates, now, stats):
    path = data / "local_index.db"
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw", uri=True, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        excluded = grow.blocked(data)
        stale = (now - timedelta(days=30)).isoformat()
        for h, ts in db.execute("SELECT host,updated_at FROM docs WHERE status='directory'"):
            if h in excluded or HOST in excluded or ts < stale:
                updates.setdefault(h, None)
        for h, row in updates.items():
            old = db.execute("SELECT rowid,status FROM docs WHERE host=?", (h,)).fetchone()
            if old and old[1] != "directory":
                continue
            if old:
                db.execute("DELETE FROM docs_fts WHERE rowid=?", (old[0],))
                db.execute("DELETE FROM docs WHERE rowid=?", (old[0],))
            if not row or HOST in excluded or h in excluded:
                stats["retired"] += int(bool(old))
                continue
            if h != key(row["url"]) or h != row["host"]:
                raise ValueError("profile identity mismatch")
            rid = db.execute("""INSERT INTO docs
                (host,url,name,role,skills,industry,filing,has_agent,status,text,summary,emails,cached_text,updated_at)
                VALUES (:host,:url,:name,:role,:skills,'美术','unknown','unknown','directory',:text,:summary,'','',:ts)""",
                dict(row,ts=now.isoformat(timespec="seconds"))).lastrowid
            tokens = to_index_text(row["name"],row["role"],row["skills"],row["text"]) + " 墙绘 壁画"
            db.execute("INSERT INTO docs_fts(rowid,tokens) VALUES (?,?)", (rid,tokens))
            stats["refreshed" if old else "added"] += 1
        if excluded != grow.blocked(data):
            raise RuntimeError("exclusions changed")
        db.execute("INSERT INTO docs_fts(docs_fts) VALUES('integrity-check')")
        stats["profiles"] = db.execute("SELECT count(*) FROM docs WHERE status='directory'").fetchone()[0]


def run(data, now=None, request=grow.get, sleep=time.sleep):
    now = now or datetime.now(grow.ZONE)
    root = data / "growth"
    root.mkdir(mode=0o700, exist_ok=True)
    report = root / ("directory-" + now.date().isoformat() + ".json")
    def paused():
        return (root/"PAUSE").exists() or (data/"PAUSE").exists()
    with (root/".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if paused() or report.exists():
            return "paused" if paused() else "daily-limit"
        report.write_text('{"state":"started"}')
        stats, updates = Counter(), {}
        start = time.monotonic()
        excluded = grow.blocked(data)
        with closing(sqlite3.connect((data/"local_index.db").resolve().as_uri()+"?mode=ro",uri=True)) as db:
            existing = dict(db.execute("SELECT host,updated_at FROM docs WHERE status='directory' ORDER BY updated_at"))
        rules = RobotFileParser()
        def read(path):
            if paused() or time.monotonic()-start > 38:
                raise grow.Skip("budget")
            if not rules.can_fetch(grow.BOT, BASE+path):
                raise grow.Skip("optout")
            sleep(delay)
            code, kind, html = request(BASE,path,stats)
            if code in (401,403,404,410,451):
                raise grow.Skip("withdrawn")
            if code != 200 or kind not in ("text/html","application/xhtml+xml"):
                raise grow.Skip("unavailable")
            return html

        try:
            if HOST in excluded:
                raise grow.Skip("blocked")
            code, _, body = request(BASE,"/robots.txt",stats)
            if code in (404,410):
                body = ""
            elif code != 200 or "<html" in body.lower() or "�" in body:
                raise grow.Skip("robots_unavailable")
            rules.parse(body.splitlines())
            rate = rules.request_rate(grow.BOT)
            delay = max(1,rules.crawl_delay(grow.BOT) or 0,rate.seconds/rate.requests if rate else 0)
            if delay > 10:
                raise grow.Skip("delay")
            queue = {}
            for h, ts in existing.items():
                path = h[len(HOST):]+".html"
                if key(BASE+path) != h or not rules.can_fetch(grow.BOT,BASE+path):
                    updates[h] = None
                elif ts < (now-timedelta(days=14)).isoformat():
                    queue[h] = BASE+path
            for listing in [SHANGHAI, "/artist.html", "/find.html"]:
                try:
                    queue.update(links(read(listing)))
                except grow.Skip as e:
                    stats[str(e)] += 1
                except (OSError, http.client.HTTPException):
                    stats["network"] += 1
            stats["unique_links"] = len(queue)
            for h, url in queue.items():
                if stats["attempts"] >= 6 or paused():
                    break
                if h in excluded or h in updates or existing.get(h,"") >= (now-timedelta(days=14)).isoformat():
                    continue
                stats["attempts"] += 1
                try:
                    updates[h] = parse(url,read(urlsplit(url).path))
                except grow.Skip as e:
                    stats[str(e)] += 1
                    if str(e) in ("optout","withdrawn","unsuitable"):
                        updates[h] = None
                except (OSError, http.client.HTTPException):
                    stats["network"] += 1
        except grow.Skip as e:
            stats[str(e)] += 1
            if str(e) == "optout":
                updates.update(dict.fromkeys(existing))
        except (OSError, http.client.HTTPException):
            stats["network"] += 1
        if paused():
            return "paused"
        store(data,updates,now,stats)
        report.write_text(json.dumps(stats,indent=2))
        return dict(stats)


if __name__ == "__main__":
    os.umask(0o077)
    print(run(grow.indexer.DATA_DIR))
