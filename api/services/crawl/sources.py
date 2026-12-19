"""Discover professional directories. Never write unreviewed profiles to the live index."""
import fcntl
import http.client
import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from services.crawl import grow, directory

FIELDS = {
    "墙绘": ("找墙绘画师", "墙绘画师 平台", r"墙绘|壁画|墙体彩绘|画师"),
    "摄影": ("摄影师 约拍平台", "找摄影师 约拍", r"摄影师|摄影作品|摄影服务"),
    "设计": ("设计师列表 室内设计师", "找设计师 设计师列表", r"设计师|设计作品|品牌设计"),
}
# Public examples used as a comparison when the provider returns too few directories.
SEEDS = {"设计": "https://www.shejiben.com/zsj/designer/", "摄影": "https://p.aiyaopai.com/"}
PREFIX = r"grapher|painter|designer|designers|photographer|photographers|artist|artists|member|user|people|profile|space|u|sjs|shejishi|zuozhe|author"
ROUTE = re.compile(rf"/((?:[a-z]{{2,12}}/)?(?:{PREFIX}))/([a-z0-9_-]{{1,48}}?)(\.html?)?/?",re.I)
BAD = {"login","register","index","list","search","all","new","hot","detail","edit","settings","home","about"}
NETWORK = (OSError, http.client.HTTPException, UnicodeError, ValueError)


def safe(url):
    try:
        site = grow.origin(url)
        p = urlsplit(url)
        if not site or p.query or p.fragment or not re.fullmatch(r"/[a-zA-Z0-9._/-]{0,120}",p.path or "/"):
            return None
        if (".." in p.path or "//" in p.path or grow.PRIVATE.search(p.path)
                or re.search(r"/(logout|login|admin|api|account|delete|download|register)(/|\.|$)",p.path,re.I)):
            return None
        return site[1].rstrip("/") + (p.path or "/")
    except ValueError:
        return None


def groups(url, html):
    page = grow.Page()
    page.feed(html)
    page.close()
    paths = defaultdict(dict)
    for href,_ in page.links:
        try:
            link = urlsplit(urljoin(url,href))
        except ValueError:
            continue
        if (link.scheme not in ("http","https") or link.netloc.lower()!=urlsplit(url).netloc.lower()
                or link.query or link.fragment):
            continue
        match = ROUTE.fullmatch(link.path)
        if not match or match[2].lower() in BAD or grow.PRIVATE.search(match[2]) and not match[2].isdigit():
            continue
        template = "/" + match[1] + "/{id}" + (match[3] or "")
        paths[template].setdefault(match[2].lower(),link.path)
    return sorted(((t,list(p.values())) for t,p in paths.items() if len(p)>=3),
                  key=lambda item:-len(item[1]))


def evidence(html, field):
    page = grow.Page()
    page.feed(html)
    page.close()
    body = " ".join(page.parts)
    if (grow.EXCLUDE.search(body) or not re.search(FIELDS[field][2],page.title+" "+body)
            or not re.search(r"个人简介|个人介绍|关于我|关于画师|擅长|从业|个人资料|个人主页|所在地",body)
            or not re.search(r"作品|案例|项目经验",body)):
        return ""
    return re.sub(r"\s+","",page.title).casefold()[:120]


def inspect(url, field, stats, request, sleep, stop, banned):
    base = grow.origin(url)[1]
    def fetch(path):
        if stop():
            raise grow.Skip("budget")
        stats["attempts"] += 1
        return request(base,path,stats)
    code,_,text = fetch("/robots.txt")
    if code not in (200,404,410) or (code==200 and ("<html" in text.lower() or "�" in text)):
        raise grow.Skip("robots_unavailable")
    rules = RobotFileParser()
    rules.parse(text.splitlines() if code == 200 else [])
    rate = rules.request_rate(grow.BOT)
    delay = max(1,rules.crawl_delay(grow.BOT) or 0,rate.seconds/rate.requests if rate else 0)
    if delay>8:
        raise grow.Skip("delay")

    def read(path):
        full = base.rstrip("/") + path
        if (not rules.can_fetch(grow.BOT,full) or directory.key(full) in banned
                or grow.origin(full)[0]+path in banned):
            raise grow.Skip("optout")
        sleep(delay)
        code,kind,html = fetch(path)
        if code!=200 or kind not in ("text/html","application/xhtml+xml") or "�" in html:
            raise grow.Skip("unavailable")
        return html

    paths = groups(url,read(urlsplit(url).path))
    if not paths:
        return {"state":"no_pattern"}
    template,profiles = paths[0]
    result = dict(template=template,links=len(profiles),state="weak",distinct=0)
    titles = set()
    for path in profiles[:2]:
        try:
            title = evidence(read(path),field)
            if title:
                titles.add(title)
        except grow.Skip as exc:
            result["state"]=str(exc)
            return result
    result["distinct"]=len(titles)
    if len(titles)==2:
        result["state"]="review"
    return result


def run(data,now=None,search=grow.discover,request=grow.get,sleep=time.sleep,examples=None):
    now = now or datetime.now(grow.ZONE)
    root = data/"sources"
    root.mkdir(mode=0o700,exist_ok=True)
    def paused():
        return any(p.exists() for p in (root/"PAUSE",data/"PAUSE",data/"growth"/"PAUSE"))
    with (root/".lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        folder = root/now.date().isoformat()
        if paused() or folder.exists():
            return "paused" if paused() else "daily-limit"
        folder.mkdir(mode=0o700)
        start = time.monotonic()
        stats,rows,seen = Counter(),[],set()
        known = {directory.HOST}
        for past in sorted(root.glob("*/report.json"))[-7:]:
            known.update(row["host"] for row in json.loads(past.read_text())["rows"]
                         if row["state"]=="review")
        def stop():
            return paused() or stats["attempts"]>=24 or time.monotonic()-start>165
        for field, variants in FIELDS.items():
            if stop():
                break
            stats["queries"]+=1
            try:
                urls=search(variants[now.date().toordinal()%2])
            except Exception:
                stats["search_errors"]+=1
                urls=[]
            stats["raw_hits"] += len(urls)
            if not urls:
                stats["empty_queries"] += 1
            count=0
            candidates=[]
            for raw in urls[:10]:
                url=safe(raw)
                if not url:
                    stats["invalid_url"]+=1
                    continue
                host=grow.origin(url)[0]
                if host in known:
                    stats["known"]+=1
                    continue
                # Individual portfolios are not directories. Inspect their public homepage.
                if ROUTE.fullmatch(urlsplit(url).path):
                    url=grow.origin(url)[1]
                candidates.append(url)
            candidates.sort(key=lambda u: not re.search(r"designer|list|sheji|photograph|painter|artist",urlsplit(u).path,re.I))
            seed=(examples or {}).get(field)
            sources=[(url,"search") for url in candidates]
            if seed and seed not in candidates and not any(grow.origin(u)[0]==grow.origin(seed)[0] for u in candidates):
                sources.insert(1,(seed,"example"))
            for raw,provenance in sources:
                if count>=2 or stop():
                    break
                url=safe(raw)
                if not url:
                    continue
                host=grow.origin(url)[0]
                banned=grow.blocked(data)
                if host in seen or host in known or host in banned:
                    continue
                seen.add(host)
                count+=1
                try:
                    result=inspect(url,field,stats,request,sleep,stop,banned)
                except grow.Skip as exc:
                    result={"state":str(exc)}
                except NETWORK:
                    result={"state":"network"}
                rows.append(dict(field=field,host=host,source=provenance,**result))
        stats["review"]=sum(row["state"]=="review" for row in rows)
        stats["domains"]=len(rows)
        stats["discovered"]=sum(row["state"]=="review" and row["source"]=="search" for row in rows)
        result=dict(stats=stats,rows=rows)
        lines = ["# 专业目录发现 · "+folder.name,"",
                 "仅供复核。两个页面标题不同且含行业、个人介绍与作品线索，才列为待复核。未自动入库。",
                 "",f"搜索 {stats['queries']} 次，搜索异常 {stats['search_errors']} 次，检查 {len(rows)} 个来源，待复核 {stats['review']} 个。",""]
        lines.append(f"原始搜索结果 {stats['raw_hits']} 条，空查询 {stats['empty_queries']} 次，已知来源 {stats['known']} 条，网址被筛除 {stats['invalid_url']} 条。")
        lines.append(f"来自搜索发现的待复核目录 {stats['discovered']} 个。预设对照单列。")
        for row in rows:
            origin = "搜索发现" if row["source"] == "search" else "预设对照"
            lines.append(f"- {origin} · {row['field']} · {row['host']} · {row['state']} · {row.get('template','')} "
                         f"链接 {row.get('links',0)} 个，独立样本 {row.get('distinct',0)} 个")
        (folder/"复盘.md").write_text("\n".join(lines)+"\n")
        (folder/"report.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
        return result


if __name__=="__main__":
    os.umask(0o077)
    print(json.dumps(run(grow.indexer.DATA_DIR,examples=SEEDS),ensure_ascii=False))
