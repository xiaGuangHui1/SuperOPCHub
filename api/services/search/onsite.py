"""Bounded retrieval for a confirmed mural project. Never infer the job site from a profile."""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from services.crawl import directory, grow
from services.local_search import indexer
from services.search import readsite

MURAL = re.compile(r"墙绘|壁画|墙体彩绘|手绘墙|墙画|墙面彩绘")
DIRECTORY = directory.BASE


def local_clue(city, body):
    place = re.escape(city.removesuffix("市") or city)
    area = re.compile(r"(?:常驻|常住|现居|位于|坐标|服务范围|服务区域|承接|可到|可赴|覆盖|总部|地址|本店在)[在为：: ]{0,3}" + place
                      + "|" + place + r"市?(?:本地|可上门|上门服务|地区接单|地区施工|接单)")
    for line in re.split(r"[。！；\n]", body):
        m = area.search(line)
        if m and not re.search(r"不接|不在|不去|不提供|暂停|曾经|原址|项目位于|案例|客户|工程位于|不承接|暂不|无法|不能", line):
            return m.group()
    return ""


def identity(url):
    try:
        p = urlsplit(url)
        host = (p.hostname or "").removeprefix("www.")
        if p.scheme not in ("https", "http") or not host or p.username or p.password:
            return ""
        if host == "wallchina.cn":
            return directory.key(url)
        return host
    except ValueError:
        return ""


def painters(city):
    """Only use public links from the city's own directory, not its navigation or arbitrary URLs."""
    if city != "上海":
        return []
    page = DIRECTORY + directory.SHANGHAI
    html, error = readsite._fetch_html(page)
    if error:
        return []
    return list(directory.links(html).values())[:3]


def retrieve(card, searcher, trace, max_searches, max_reads, max_seconds):
    from services.search.agent import AgentUnavailable
    started = time.monotonic()
    city = card.service_city.removesuffix("市") or card.service_city
    queries = [f"{city} 墙绘工作室 手绘墙 施工案例", f"{city} 壁画 画师 承接 墙体彩绘",
               f"{city} site:wallchina.cn/painter/ 墙绘 画师", f"{city} 手绘墙 上门 墙绘团队 作品"]
    choices, seen, results = {}, set(), []
    failed = calls = 0
    accessible = 0

    excluded = grow.blocked(indexer.DATA_DIR)

    def inspect(url):
        try:
            if directory.key(url):
                if directory.HOST in excluded or directory.key(url) in excluded:
                    return None
                html, error = readsite._fetch_html(url)
                if error:
                    return None
                doc = directory.parse(url, html)
                place = doc["summary"].split("所在地为")[1].split("·")[0].strip()
                if city not in place:
                    return {}
                return dict(id=doc["host"], url=doc["url"], name=doc["name"], role=doc["role"],
                            profile=doc["text"], pages_read=1,
                            area_clue="主页所在地为" + place)
            page = readsite.read_profile(url)
            if not page.ok:
                return None
            body = " ".join([page.title, page.description, page.text])
            if not MURAL.search(body):
                return {}
            # Preserve short original passages for the ranker. Never transfer one painter's
            # evidence or contact details to another user of the directory.
            lines = re.split(r"[。\n；]| {2,}", body)
            clue = local_clue(city, body)
            excerpts = [clue] if clue else []
            for pattern in (re.compile(re.escape(city)), MURAL):
                for line in lines:
                    m = pattern.search(line)
                    if m:
                        excerpts.append(line[max(0, m.start()-35):m.end()+80])
                        break
            return dict(id=url, url=url, name=page.title[:90] or identity(url),
                        role="墙绘服务线索", pages_read=1, area_clue=clue,
                        profile="\n".join(dict.fromkeys(excerpts)) + "\n" + page.to_text()[:450])
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=3) as workers:
        use_listing = city == "上海" and max_reads >= 2 and directory.HOST not in excluded
        listing = workers.submit(painters, city) if use_listing else None
        limit = max_reads - int(use_listing)
        for i, query in enumerate(queries[:max_searches]):
            if time.monotonic() - started >= max_seconds:
                break
            calls += 1
            try:
                hits = searcher.search(query)
            except Exception:
                failed += 1
                trace.append("[同城检索] 搜索服务异常")
                hits = []
            fresh = {}
            for h in hits:
                key = identity(h.url)
                if key:
                    fresh.setdefault(key, h.url)
            if i >= 2:
                choices = {**fresh, **choices}
            else:
                choices.update(fresh)
            trace.append(f"[同城检索] {query} → {len(hits)} 条")
            if listing is not None:
                try:
                    urls = listing.result()
                except Exception:
                    urls = []
                trace.append(f"[画师目录] 上海筛选页发现 {len(urls)} 个主页，逐页核实服务范围" if urls
                             else "[画师目录] 上海筛选页未取得主页，继续查找公开作品")
                choices = {**{identity(u):u for u in urls}, **choices}
                listing = None
            if i == 0 and max_searches > 1:
                continue
            available = [k for k in choices if k not in seen]
            # Leave space for a later source if early results are weak.
            last = i == min(max_searches, len(queries))-1
            take = min(limit-len(seen), len(available) if last else (3 if i == 1 else 1))
            if take > 0 and time.monotonic() - started < max_seconds:
                keys = available[:take]
                seen.update(keys)
                for row in workers.map(inspect, [choices[k] for k in keys]):
                    accessible += int(row is not None)
                    if row:
                        results.append(row)
            local = sum(bool(row["area_clue"]) for row in results)
            trace.append(f"[核实] 已查 {len(seen)} 个独立来源，{local} 个有{city}所在地或服务范围线索")
            if local >= 3 or len(seen) >= limit:
                break
    trace.append(f"[实时检索] {searcher.provider}请求 {searcher.requests} 次，失败查询 {failed} 次，"
                 f"检索与读站用时 {time.monotonic()-started:.1f} 秒")
    if not results and (failed == calls or (seen and not accessible)):
        raise AgentUnavailable("没有可核实的页面")
    return sorted(results, key=lambda r: not r["area_clue"]), trace
