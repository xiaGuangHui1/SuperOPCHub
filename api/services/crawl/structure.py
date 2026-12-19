"""Learn declarative profile selectors from two pages. Never execute a proposed rule."""
import re
from collections import defaultdict
from urllib.parse import urljoin, urlsplit

from services.crawl import grow

# Only static public links with a repeated, non-personal path prefix qualify.
PATH = re.compile(r"/([a-zA-Z][a-zA-Z_-]{1,22}(?:/[a-zA-Z][a-zA-Z_-]{1,22})?)/([0-9]{1,10})(\.html?)?(/?)")
SKIP = re.compile(r"api|delete|login|logout|admin|download|account|auth|session|order|pay|comment|edit|remove|register|action|redirect|cart|settings|password|unsubscribe",re.I)
WORK = re.compile(r"(?:作品|案例|项目)(?:集|展示|数量)?\s*[:：(（]?\s*[1-9]\d{0,4}|[1-9]\d{0,4}\s*(?:套|个|件|张|幅)\s*(?:作品|案例)|代表作|作品集|设计案例|摄影作品")
BIO = re.compile(r"个人简介|个人介绍|个人资料|设计理念|从业|工作年限|关于我|关于画师|擅长|所在地|个人主页")
STYLE = re.compile(r"擅长(?:领域|风格|空间|类型)?\s*[:：]?\s*[一-鿿]{2,}")
CITY = re.compile(r"(?:所在地|所在城市|常驻|现居|坐标)\s*[:：]?\s*[一-鿿]{2,10}")
LABEL = re.compile(r"[a-zA-Z][a-zA-Z_-]{1,26}")
NAME = re.compile(r"[\w· -]{2,32}")


def infer(path, label):
    """Unknown routes require a plausible directory label, never enumerate IDs."""
    match = PATH.fullmatch(path)
    if not match or SKIP.search(match[1]) or not person(label):
        return None
    prefix, number, ext, slash = match.groups()
    return "/" + prefix + "/{id}" + (ext or "") + slash, number


def person(text):
    text = " ".join(text.split())
    if (NAME.fullmatch(text) and not grow.PRIVATE.search(text) and not text.isdigit()
            and not re.search(r"登录|作品|案例|推荐|首页|关注|更多|下一页|加入|查询|专业团队|排行榜|查看|详情|设计师列表",text)):
        return text.casefold()
    return ""


class Fields(grow.Page):
    """Tag and class tokens only. Values are held transiently for this comparison."""
    def __init__(self):
        super().__init__()
        self.stack = []
        self.nodes = []

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag,attrs)
        if tag in ("img","input","meta","br","link","hr","source","area","base","col","embed","param","track","wbr"):
            return
        classes = (dict(attrs).get("class") or "").split()
        names = [tag+"."+c for c in classes[:4] if LABEL.fullmatch(c)] if re.fullmatch(r"[a-z][a-z0-9]{0,11}",tag) else []
        if tag in ("h1","h2","h3","title","dt","strong"):
            names.append(tag)
        self.stack.append((tag,names))

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        for i in range(len(self.stack)-1,max(-1,len(self.stack)-32),-1):
            if self.stack[i][0]==tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        super().handle_data(data)
        if self._skip or not data.strip() or len(self.nodes)>=3000:
            return
        if any(tag in ("nav","footer","form","aside") or any(
                re.search(r"[.](?:navigation|footer|recommend|sidebar|menu|comment|review|copyright)",n,re.I) for n in names)
               for tag,names in self.stack[-12:]):
            return
        selectors = [s for _,names in self.stack[-3:] for s in names]
        if selectors:
            self.nodes.append((selectors," ".join(data.split())[:180]))


def work_links(page, url):
    """Count only distinct, same-origin work details under this profile's own path."""
    base = urlsplit(url)
    parent = base.path.rstrip("/") + "/"
    groups = defaultdict(set)
    for href,_ in page.links:
        try:
            link = urlsplit(urljoin(url,href))
        except ValueError:
            continue
        if (not base.hostname or link.scheme not in ("https","http") or link.netloc!=base.netloc
                or not link.path.startswith(parent) or link.query or link.fragment):
            continue
        part = link.path[len(parent):]
        if re.fullmatch(r"(?:case|portfolio|works?|gallery|project|zuopin)[-_/]\d{1,16}(?:[-_]\d{1,16}){0,2}(?:\.html?|/)?",part,re.I):
            pattern = re.sub(r"\d+","{n}",part)
            groups["profile/"+pattern].add(part)
    return {template for template,items in groups.items() if len(items)>=2}


def features(html, labels, profession, url=""):
    p = Fields()
    p.feed(html)
    p.close()
    body = " ".join(p.parts)
    if grow.EXCLUDE.search(body):
        return {}
    if not re.search(profession,p.title+" "+body):
        return {}
    title = p.title.casefold()
    names = {person(label) for label in labels if person(label)}
    headings = {person(h) for h in p.headings[:4] if person(h)}
    verified = {n for n in (names or headings) if n in title}
    values = defaultdict(set)
    for selector in work_links(p, url):
        values[("work",selector)].add("detail_links")
    for selectors,text in p.nodes:
        for selector in selectors:
            if grow.PRIVATE.search(text):
                continue
            for name in verified:
                if name in text.casefold():
                    values[("name",selector)].add(name)
            for field,pattern in (("work",WORK),("bio",BIO),("style",STYLE),("city",CITY)):
                match=pattern.search(text)
                if match:
                    values[(field,selector)].add(match[0])
    return values


def fit(samples):
    if len(samples)!=2:
        return {}
    common = set(samples[0]).intersection(samples[1])
    rule = {}
    def priority(item):
        field, selector = item
        if selector.startswith("profile/"):
            return (0,selector)
        if field=="name" and re.search("name|author|^h[1-3]$",selector):
            return (1,selector)
        return (2 if "." in selector else 3,selector)

    for field,selector in sorted(common,key=priority):
        if field=="name":
            first,second = (s[(field,selector)] for s in samples)
            if len(first)!=1 or len(second)!=1 or first==second:
                continue
        if field=="name" and selector=="title" and any(
                f=="name" and k!="title" for f,k in common):
            continue
        rule.setdefault(field,selector)
    if not {"name","work"}.issubset(rule) or not {"bio","style","city"}.intersection(rule):
        return {}
    return rule


def evaluate(rule, samples, baseline):
    """Freeze selectors before evaluating pages 3 and 4. No raw field values in reports."""
    report = dict(rule=rule,train=2,holdout=len(samples[2:]),passed=0,
                  baseline=sum(bool(v) for v in baseline[2:]),state="insufficient")
    if not rule or len(samples)!=4:
        return report
    used=set()
    misses=defaultdict(int)
    for i,sample in enumerate(samples):
        missing = [f for f,k in rule.items() if not sample.get((f,k))]
        names=sample.get(("name",rule["name"]),set())
        if len(names)!=1 or used.intersection(names):
            missing.append("identity")
        used.update(names)
        if i>=2:
            report["passed"]+=int(not missing)
            for field in missing:
                misses[field]+=1
    report["misses"]=dict(misses)
    report["state"]="manual_review" if report["passed"]==2 else "drift"
    return report
