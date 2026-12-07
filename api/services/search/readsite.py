"""读站 —— 用户粘一个网址时，把那个站读成一段可判断的文字。

⚠️ **安全**：这里会去抓**用户给的**网址，属于 SSRF 面。
   所以挡了内网 / 回环 / 链路本地地址。**现在只做本地调试也照挡** ——
   上线前忘了补，这个洞就在那儿。

只用 httpx + stdlib 的 html.parser，不引入新依赖。
"""

from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from typing import Dict, List, Optional
from urllib.parse import urljoin, urlparse
import ipaddress
import re
import socket
import time

import httpx

TIMEOUT = 8.0
#: 一次 `read_site` 总共最多花多久（含 www 变体 + 重试）。
#: ⚠️ 不封顶的话，一次抓取最坏能拖到 40 秒 —— 整个 Agent 会被一个慢站拖死。
#: 15 秒是权衡：3 次读站 ≈ 45 秒，还能塞进 90 秒总预算。
READ_BUDGET = 15.0
#: 网络抖动重试。2026-10-30 实测：国内走代理时 SSL/连接错误很常见，
#: 重试一次能救回大半。
FETCH_ATTEMPTS = 2
RETRY_DELAY = 0.4
#: 这些错误值得重试；4xx 之类的就不要浪费第二次了。
_TRANSIENT = (
    httpx.TimeoutException,
    httpx.ConnectError,
    httpx.ReadError,
    httpx.WriteError,
    httpx.RemoteProtocolError,
    httpx.ConnectTimeout,
)
MAX_BYTES = 400_000  # 别把一个 100MB 的页面拉进内存
MAX_CHARS = 3000  # 给 LLM 的正文上限（和抓那 25 个站时同一量级）

# 域名：example.com / www.example.com/path
# ⚠️ 故意要求 TLD 是 2+ 个字母，免得把「3.5」「1.2.3」这种当网址
_URL_RE = re.compile(
    r"(?:https?://)?(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}(?:/[^\s，。、）)】」]*)?"
)

# ⚠️ 这些**不是域名后缀，是文件名后缀**。
#    没有这道名单，「他想找个会 Vue.js 的人」会被当成粘了一个网址，
#    然后去抓一个根本不存在的站。Node.js / Next.js / D3.js / socket.io 同理。
_FALSE_TLDS = {
    "js", "ts", "jsx", "tsx", "json", "css", "scss", "less", "html", "htm", "xml",
    "yml", "yaml", "toml", "ini", "conf", "txt", "md", "pdf", "doc", "docx", "xls",
    "png", "jpg", "jpeg", "gif", "svg", "webp", "ico", "bmp", "zip", "tar", "gz",
    "exe", "dmg", "pkg", "deb", "rpm", "py", "rb", "go", "rs", "php", "sh", "bat",
    "log", "csv", "mp3", "mp4", "mov", "avi", "wav", "flac",
}

# ⚠️ 这里**故意不用** `ip.is_private` / `is_reserved`。
#
#    因为 Clash / Surge 这类代理的 **fake-ip 模式**会把**所有域名**解析到
#    `198.18.0.0/15` —— 而 Python 把那一段也算作 private。
#    用它的话，本机上**每一个域名都会被误判成内网**，读站功能整个挂掉。
#    （2026-10-15 实际踩到：luolei.org / example.com / baidu.com 全被拒。）
#
#    所以只列**真正有 SSRF 价值**的网段 —— 也就是"服务器能连到、但外面连不到"的那些。
#    198.18/15 不在里面：它在本机没有路由，攻击者拿它什么也打不到。
_BLOCKED_NETS = [
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "127.0.0.0/8",  # 本机服务（最要紧的一条）
        "169.254.0.0/16",  # 云元数据 169.254.169.254
        "172.16.0.0/12",
        "192.168.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
]


@dataclass
class SiteRead:
    url: str
    title: str = ""
    text: str = ""
    ok: bool = True
    error: str = ""
    #: 从他站上找到的邮箱（回答"联系谁"）—— 见 `extract_emails()` 的说明
    emails: List[str] = field(default_factory=list)


class _Extractor(HTMLParser):
    """把 HTML 里的**可见文字**抠出来，顺手收一下结构（链接 / 小标题）。

    ⚠️ 只压平文字是不够的：个人站的文字里一半是导航和页脚。
       所以这里额外收 `<a>` 和 `<h1~h3>`，让上层能"找对那 300 字"。
    """

    SKIP = {"script", "style", "noscript", "svg", "template"}
    BREAK = {"p", "div", "br", "li", "tr", "section", "article", "h1", "h2", "h3", "h4", "h5"}
    HEADINGS = {"h1", "h2", "h3"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self._in_title = False
        self._in_heading = False
        self._heading_buf = ""
        self._in_a = False
        self._a_href = ""
        self._a_text: List[str] = []
        self.parts: List[str] = []
        self.title = ""
        self.desc = ""
        self.headings: List[str] = []
        self.links: List[tuple] = []   # (href, text)

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            d = dict(attrs)
            if (d.get("name") or "").lower() == "description" and not self.desc:
                self.desc = (d.get("content") or "").strip()
        elif tag == "a":
            self._in_a = True
            self._a_href = dict(attrs).get("href") or ""
            self._a_text = []
        elif tag in self.HEADINGS:
            self._in_heading = True
            self._heading_buf = ""

        if tag in self.BREAK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag == "a" and self._in_a:
            self._in_a = False
            text = " ".join(self._a_text).strip()
            if self._a_href:
                self.links.append((self._a_href, text))
            self._a_text = []
        elif tag in self.HEADINGS and self._in_heading:
            self._in_heading = False
            t = self._heading_buf.strip()
            if t:
                self.headings.append(t)
            self._heading_buf = ""

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        t = data.strip()
        if not t:
            return
        if self._in_title:
            self.title += t
        else:
            self.parts.append(t)
        if self._in_heading:
            self._heading_buf += t
        if self._in_a:
            self._a_text.append(t)


def _tld(candidate: str) -> str:
    """从一个候选里取出它的"后缀"（去 scheme、去路径、去端口）。"""
    host = re.sub(r"^https?://", "", candidate, flags=re.I)
    host = host.split("/")[0].split(":")[0]
    return host.rsplit(".", 1)[-1].lower() if "." in host else ""


def find_url(text: str) -> Optional[str]:
    """从用户输入里找出第一个**真的是网址**的东西。

    找不到就返回 None —— 那是常态（大多数输入就是一句话）。
    """
    for m in _URL_RE.finditer(text or ""):
        cand = m.group(0)
        if _tld(cand) in _FALSE_TLDS:
            continue  # 「Vue.js」「Node.js」这种是文件名，不是站
        return cand
    return None


def strip_url(text: str, url: str) -> str:
    """把网址从原话里摘掉，剩下的才是"他真正说的"。

    摘完要收拾一下空格 —— 否则会留下「我的站是  ，我想找…」这种双空格。
    """
    s = (text or "").replace(url, " ")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([，。、！？；：）】」》])", r"\1", s)  # 中文标点前不留空格
    return s


def _check_host(host: str) -> str:
    """检查这个域名能不能抓。

    返回 **空串 = 可以抓**；否则返回**拒绝原因**（这句会直接给用户看，要说人话）。
    ⚠️ 「解析不出来」和「指向内网」是两件事，不能混成一句 ——
       前者是用户打错了域名，后者是我们拦住了他。
    """
    if not host:
        return "网址里没找到域名"

    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return f"找不到这个域名（{host}）"
    except Exception as e:
        return f"域名解析失败（{type(e).__name__}）"

    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return f"域名解析异常（{host}）"
        for net in _BLOCKED_NETS:
            if ip.version == net.version and ip in net:
                # 内网地址：直接拒，连试都不试
                return "这个地址指向内网，不能读"

    return ""


def _normalize(url: str) -> str:
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    return url


def _url_variants(url: str) -> List[str]:
    """同一个站的两种写法：带 www / 不带 www。

    ⚠️ 有些站只有其中一个配了 DNS（比如 guanghuixia.com 的 www 就没解析）。
       所以两个都试一下 —— 免得他明明挂对了，我们却说"找不到"。
    """
    normalized = _normalize(url)
    parsed = urlparse(normalized)
    host = parsed.hostname or ""
    if not host:
        return [normalized]

    if host.startswith("www."):
        other = host[4:]
    else:
        other = "www." + host

    try:
        alt = parsed._replace(netloc=parsed.netloc.replace(host, other, 1)).geturl()
    except Exception:
        return [normalized]

    return [normalized, alt] if alt != normalized else [normalized]


def _fetch_one(url: str, deadline: Optional[float] = None) -> tuple[str, str]:
    """抓**一个**地址，返回 `(html, 错误说明)`。"""
    target = _normalize(url)
    parsed = urlparse(target)

    if parsed.scheme not in ("http", "https"):
        return "", f"只支持 http/https，不支持 {parsed.scheme}"

    reason = _check_host(parsed.hostname or "")
    if reason:
        return "", reason

    resp = None
    last_err = ""
    for attempt in range(FETCH_ATTEMPTS):
        timeout = TIMEOUT
        if deadline is not None:
            left = deadline - time.monotonic()
            if left <= 0.5:
                return "", (last_err or "打开超时") + "（总时长预算用完）"
            timeout = min(TIMEOUT, left)
        try:
            with httpx.Client(
                timeout=timeout,
                follow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0 (compatible; SuperOPCHub/0.1)"},
            ) as client:
                resp = client.get(target)
            break
        except httpx.TimeoutException:
            last_err = (
                f"打开超时（{int(TIMEOUT)} 秒没响应）"
                if timeout >= TIMEOUT
                else "打开超时（总时长预算用完）"
            )
        except _TRANSIENT as e:
            last_err = f"打不开：{type(e).__name__}"
        except Exception as e:  # DNS 挂了 / TLS 失败 之类的硬错误，重试也没用
            return "", f"打不开：{type(e).__name__}"
        if attempt + 1 < FETCH_ATTEMPTS:
            time.sleep(RETRY_DELAY)

    if resp is None:
        return "", last_err + ("（重试后仍失败）" if FETCH_ATTEMPTS > 1 else "")

    if resp.status_code >= 400:
        return "", f"对方返回 {resp.status_code}"

    ctype = (resp.headers.get("content-type") or "").lower()
    if "html" not in ctype and "text" not in ctype:
        return "", f"这个地址不是网页（{ctype or '未知类型'}）"

    body = resp.content[:MAX_BYTES]
    return body.decode(resp.encoding or "utf-8", errors="replace"), ""


def _fetch_html(raw_url: str) -> tuple[str, str]:
    """抓一个站的**原始 HTML**。

    返回 `(html, 错误说明)` —— 错误说明非空表示失败。
    读正文（`read_site`）和找标记（`find_token`）都走这里，
    免得两家各写一遍 SSRF 那道门。

    ⚠️ 会依次试「带 www」和「不带 www」两个写法，第一个成功就用它。
    """
    raw = (raw_url or "").strip()
    if not raw:
        return "", "没给网址"

    last_err = ""
    deadline = time.monotonic() + READ_BUDGET
    for candidate in _url_variants(raw):
        html, err = _fetch_one(candidate, deadline)
        if not err:
            return html, ""
        last_err = err
    return "", last_err


def find_token(url: str, token: str) -> tuple[bool, str]:
    """在他的站上找一段标记 —— 用来证明「这个站是他的」。

    ⚠️ **必须找原始 HTML，不能找可见文字。**
       徽章里的 token 在 `<a href="...">` 的属性上，抠文字会把它扔掉。

    返回 `(找到没, 没找到的原因)`。
    """
    if not token:
        return False, "没有校验码"

    html, err = _fetch_html(url)
    if err:
        return False, err

    if token in html:
        return True, ""
    # HTML 实体转义（&amp; 之类）后再试一次
    if token in unescape(html):
        return True, ""

    return False, "在你网站的首页上没找到那段代码（挂上了吗？部署了吗？）"


#: 邮箱正则。⚠️ 故意宽松 —— 漏掉一个真邮箱，比多认一个假邮箱更糟（我们会再筛）。
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

#: 这些不是"联系人"，是占位 / 图片名 / 机器地址
_EMAIL_JUNK_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico")
_EMAIL_JUNK_DOMAINS = ("example.com", "example.org", "sentry.io", "wixpress.com")
_EMAIL_JUNK_PREFIX = ("noreply", "no-reply", "donotreply", "wordpress@", "admin@localhost")


def extract_emails(html: str, limit: int = 2) -> List[str]:
    """从他站上找邮箱 —— 用来回答「联系谁」。

    ⭐ **为什么从他站上读，而不是让他填？**
       他填的可能是假的（登记别人的站 + 填自己的联系方式）。
       而**验证通过 = 站是他的 = 站上写的邮箱就是他的**。

    ⚠️ **只认邮箱，不认 GitHub / 社交链接。**
       实测踩到过：guanghuixia.com 的 HTML 里有 `CuteLeaf` / `saicaca` ——
       那是主题作者的链接，不是站主的。**社交链接的噪音太大，不如不给。**

    ⚠️ Cloudflare 的 email protection（`cdn-cgi/l/email-protection`）解不出来，
       那种站就抓不到 —— 返回空，前端显示"去他的站找"。
    """
    found: List[str] = []
    for m in _EMAIL_RE.finditer(html or ""):
        e = m.group(0).strip().strip(".")
        low = e.lower()
        if low.endswith(_EMAIL_JUNK_SUFFIX):
            continue
        if any(low.endswith(d) or f"@{d}" in low for d in _EMAIL_JUNK_DOMAINS):
            continue
        if any(low.startswith(p) for p in _EMAIL_JUNK_PREFIX):
            continue
        if e not in found:
            found.append(e)
        if len(found) >= limit:
            break
    return found


def read_site(url: str) -> SiteRead:
    """抓一个站并抠出文字。**任何失败都返回 ok=False，不抛异常** ——
    调用方要能降级成"只用用户说的话"，不能因为读不到站就整个挂掉。
    """
    raw = (url or "").strip()
    if not raw:
        return SiteRead(url="", ok=False, error="没给网址")

    html, err = _fetch_html(raw)
    if err:
        return SiteRead(url=raw, ok=False, error=err)

    p = _Extractor()
    try:
        p.feed(html)
    except Exception:
        pass  # HTML 有畸形也无所谓，拿到多少算多少

    text = re.sub(r"\s+", " ", " ".join(p.parts)).strip()

    # ⚠️ 纯前端渲染的站，DOM 里往往一个字都抠不出来 —— 但 `<meta name="description">`
    #    那句描述常常就是「这个人是谁」的全部线索。`_Extractor` 一直在收它（见 `self.desc`），
    #    只是这里从来没用过，等于白扔。正文为空时拿它顶上。
    if not text and p.desc:
        text = p.desc

    if not text and not p.title:
        return SiteRead(url=raw, ok=False, error="打开了，但没读到文字（大概是纯前端渲染的站）")

    return SiteRead(
        url=raw,
        title=(p.title or "").strip()[:120],
        text=text[:MAX_CHARS],
        ok=True,
        emails=extract_emails(html),
    )


# ── 结构化画像：把「一坨文字」变成「一个人」 ─────────────────────────
#
# 个人站的信息几乎都在固定几块里：标题 / meta 描述 / 关于 / 小标题 / 日期。
# 直接把全文压平，前 3000 字里一半是导航和页脚 —— 模型会误判成"没内容"。
# 所以先抽结构，再给模型看。

#: 这些词大概率指向「关于我」页面
_ABOUT_HINTS = ("关于", "about", "我是谁", "简介", "profile", "who am i", "about-me")
_DATE_RE = re.compile(r"20\d{2}[-/.年]\s?\d{1,2}")


@dataclass
class SiteProfile:
    """对一个站的结构化理解。**字段少但准**，比一大段原文有用。"""

    url: str
    ok: bool = True
    error: str = ""
    title: str = ""
    description: str = ""
    about_url: str = ""
    about_text: str = ""
    headings: List[str] = field(default_factory=list)
    links: List[Dict[str, str]] = field(default_factory=list)          # 站内
    external_links: List[Dict[str, str]] = field(default_factory=list)  # 站外（GitHub / 微博…）
    dates: List[str] = field(default_factory=list)
    emails: List[str] = field(default_factory=list)
    text: str = ""

    def to_text(self) -> str:
        """给模型看的一段紧凑描述（不是全文）。"""
        lines = [f"标题：{self.title or '（无）'}"]
        if self.description:
            lines.append(f"一句话定位：{self.description}")
        if self.about_text:
            lines.append(f"关于他：{self.about_text[:500]}")
        if self.headings:
            lines.append("页面小标题：" + " / ".join(self.headings[:8]))
        if self.dates:
            lines.append(f"最近更新：{max(self.dates)}")
        nav = [f"{l['text']}" for l in self.links if l.get("text")][:8]
        if nav:
            lines.append("站内页面：" + " / ".join(nav))
        if not (self.description or self.about_text or self.headings):
            lines.append(f"正文节选：{self.text[:600]}")
        return "\n".join(lines)


def extract_profile(html: str, base_url: str) -> SiteProfile:
    """从 HTML 里抽一份结构化画像（不联网）。"""
    p = _Extractor()
    try:
        p.feed(html)
    except Exception:
        pass

    host = urlparse(base_url).hostname or ""
    links: List[Dict[str, str]] = []
    external: List[Dict[str, str]] = []
    about_url = ""
    for href, text in p.links:
        try:
            absolute = urljoin(base_url, href)
        except Exception:
            continue
        item = {"text": text[:40], "url": absolute}
        if urlparse(absolute).hostname != host:
            # ⚠️ 站外链接要留着 —— GitHub / 微博 / 公众号就是从这里找到的
            external.append(item)
            continue
        links.append(item)
        if not about_url and any(h in (text + href).lower() for h in _ABOUT_HINTS):
            about_url = absolute

    text = re.sub(r"\s+", " ", " ".join(p.parts)).strip()
    dates = _DATE_RE.findall(text)[:10]

    return SiteProfile(
        url=base_url,
        title=(p.title or "").strip()[:120],
        description=(p.desc or "").strip()[:300],
        about_url=about_url,
        headings=p.headings[:12],
        links=links[:30],
        external_links=external[:30],
        dates=dates,
        emails=extract_emails(html),
        text=text[:MAX_CHARS],
    )


def read_profile(url: str, follow_about: bool = False) -> SiteProfile:
    """抓一个站并返回**结构化画像**。

    follow_about=True 时会额外读一次「关于」页 —— 多一次请求，但信息最密。
    """
    raw = (url or "").strip()
    if not raw:
        return SiteProfile(url="", ok=False, error="没给网址")

    html, err = _fetch_html(raw)
    if err:
        return SiteProfile(url=raw, ok=False, error=err)

    profile = extract_profile(html, raw)

    if follow_about and profile.about_url:
        if profile.about_url.rstrip("/") != raw.rstrip("/"):
            sub = read_site(profile.about_url)
            if sub.ok and sub.text:
                profile.about_text = sub.text[:800]

    return profile
