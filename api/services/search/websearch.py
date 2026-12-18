"""Web 搜索工具 —— 把第三方搜索 API 适配成 `agent.Searcher`。

设计原则：
  - **只负责"搜"，不负责"读"**。网页内容仍然由 `readsite.read_site` 自己抓，
    这样不用为"内容提取"再付一次钱。
  - 供应商可换：博查（国内直连）/ Tavily（需代理）。换供应商只改环境变量。

环境变量：
    SEARCH_PROVIDER=baidu | bocha | tavily   （默认 baidu）
    BAIDU_API_KEY=...                      （https://console.bce.baidu.com/iam/#/iam/apikey/list）
    BOCHA_API_KEY=sk-...                   （https://open.bochaai.com/api-keys）
    TAVILY_API_KEY=tvly-...                （https://app.tavily.com）
"""

import os
from typing import List
from urllib.parse import urlparse

import httpx

from services.search.agent import SearchHit

BAIDU_ENDPOINT = os.getenv(
    "BAIDU_ENDPOINT", "https://qianfan.baidubce.com/v2/ai_search/web_search"
)
BOCHA_ENDPOINT = os.getenv("BOCHA_ENDPOINT", "https://api.bocha.cn/v1/web-search")
TAVILY_ENDPOINT = os.getenv("TAVILY_ENDPOINT", "https://api.tavily.com/search")
TIMEOUT = 15.0

#: 百度搜索的 content 限 72 个字符，**一个汉字算两个字符** —— 超了会被截断。
BAIDU_QUERY_LIMIT = 72

#: 这些站点是"平台首页/目录页"，不是"某个人的站"。
#: ⚠️ 它们会大量占据搜索结果，但对"找人"没用 —— 直接降权/丢弃。
#:
#: 2026-10-30 实测扩充：只过滤"问答/教程/招聘/模板市场"，
#: 因为这些页面的主体是**平台**，不是**人**。个人博客（哪怕在 cnblogs 上）
#: 虽然也被一起过滤了，但实测它们对"找人"价值远低于个人域名。
PLATFORM_DOMAINS = (
    # 问答 / 教程 / 博客平台
    "zhihu.com", "juejin.cn", "csdn.net", "cnblogs.com", "segmentfault.com",
    "github.com", "gitee.com", "bilibili.com", "weibo.com", "douyin.com",
    "xiaohongshu.com", "baidu.com", "so.com", "sogou.com", "163.com",
    "sohu.com", "sina.com.cn", "qq.com", "toutiao.com", "51cto.com",
    "oschina.net", "infoq.cn", "runoob.com", "w3school.com.cn",
    "sspai.com", "smzdm.com", "cloud.tencent.com", "developer.aliyun.com",
    "developer.huawei.com", "market.aliyun.com", "learnku.com",
    # 招聘
    "zhipin.com", "lagou.com", "51job.com", "liepin.com", "zhaopin.com",
    "jobui.com", "shixiseng.com", "yingjiesheng.com", "kanzhun.com",
)


def _is_platform(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in PLATFORM_DOMAINS)


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def _clamp_baidu_query(query: str) -> str:
    """百度限定 72 个字符（汉字算 2 个），超了会被截 —— 干脆我们主动截。"""
    out: List[str] = []
    n = 0
    for ch in query:
        w = 2 if ord(ch) > 127 else 1
        if n + w > BAIDU_QUERY_LIMIT:
            break
        out.append(ch)
        n += w
    return "".join(out)


class _WebSearcher:
    # 每次检索新建实例，计入短词重试，不能把请求次数当成实际账单。
    requests = 0
    fallback = False
    provider: str


class BaiduSearcher(_WebSearcher):
    """百度智能云千帆 · 百度 AI 搜索。

    免费额度：每月 1500 次，按天发放。国内直连。
    文档：https://cloud.baidu.com/doc/qianfan-api/s/Wmbq4z7e5
    """

    provider = "百度"

    def __init__(self, api_key: str = "", count: int = 10, edition: str = "standard"):
        self.api_key = api_key or os.getenv("BAIDU_API_KEY", "")
        self.count = count
        self.edition = edition

    def search(self, query: str, k: int = 5) -> List[SearchHit]:
        if not self.api_key:
            raise RuntimeError("BAIDU_API_KEY 未配置")
        hits = self._search_once(query, k)
        # ⚠️ 实测：多词长查询经常返回 0 条（词太多会互相"抵消"），
        #    而砍到前两个词往往立刻有结果。召回阶段宁可放宽一点，
        #    也别让 Agent 空手而归 —— 它下一步只能换词再试，白烧一次预算。
        if not hits:
            toks = [t for t in (query or "").split() if t]
            if len(toks) > 2:
                hits = self._search_once(" ".join(toks[:2]), k)
        return hits

    def _search_once(self, query: str, k: int = 5) -> List[SearchHit]:
        self.requests += 1
        resp = httpx.post(
            BAIDU_ENDPOINT,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "messages": [{"role": "user", "content": _clamp_baidu_query(query)}],
                "search_source": "baidu_search_v2",
                "edition": self.edition,
                "resource_type_filter": [
                    {"type": "web", "top_k": max(self.count, k)}
                ],
                "query_policy": {"enable_rewrite": True},
            },
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") not in (None, 0, "0") or not isinstance(payload.get("references"), list):
            raise RuntimeError("百度搜索响应异常")

        hits: List[SearchHit] = []
        for item in payload.get("references") or []:
            url = item.get("url") or ""
            if not url or _is_platform(url):
                continue
            hits.append(
                SearchHit(
                    id=url,
                    name=(item.get("title") or "").strip()[:80],
                    role=item.get("website") or _host(url),
                    url=url,
                    snippet=(
                        item.get("content") or item.get("snippet") or ""
                    ).strip()[:1200],
                )
            )
            if len(hits) >= k:
                break
        return hits


class BochaSearcher(_WebSearcher):
    """博查 Web Search。国内直连，结果兼容 Bing 格式。"""

    provider = "博查"

    def __init__(self, api_key: str = "", count: int = 10):
        self.api_key = api_key or os.getenv("BOCHA_API_KEY", "")
        self.count = count

    def search(self, query: str, k: int = 5) -> List[SearchHit]:
        if not self.api_key:
            raise RuntimeError("BOCHA_API_KEY 未配置")
        self.requests += 1
        resp = httpx.post(
            BOCHA_ENDPOINT,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "query": query,
                "count": max(self.count, k),
                "summary": True,      # 要长摘要，少读一次站
                "freshness": "noLimit",
            },
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") not in (None, 200, "200") or "data" not in payload:
            raise RuntimeError("博查搜索响应异常")
        values = (payload.get("data") or {}).get("webPages", {}).get("value") or []

        hits: List[SearchHit] = []
        for item in values:
            url = item.get("url") or ""
            if not url or _is_platform(url):
                continue
            hits.append(
                SearchHit(
                    id=url,                       # Web 结果没有 id，网址就是 id
                    name=(item.get("name") or "").strip()[:80],
                    role=item.get("siteName") or _host(url),
                    url=url,
                    snippet=(item.get("summary") or item.get("snippet") or "").strip()[:1200],
                )
            )
            if len(hits) >= k:
                break
        return hits


class TavilySearcher(_WebSearcher):
    """Tavily。开发者体验最好，但国内需要代理。"""

    provider = "Tavily"

    def __init__(self, api_key: str = "", count: int = 10):
        self.api_key = api_key or os.getenv("TAVILY_API_KEY", "")
        self.count = count

    def search(self, query: str, k: int = 5) -> List[SearchHit]:
        if not self.api_key:
            raise RuntimeError("TAVILY_API_KEY 未配置")
        self.requests += 1
        resp = httpx.post(
            TAVILY_ENDPOINT,
            json={
                "api_key": self.api_key,
                "query": query,
                "max_results": max(self.count, k),
                "search_depth": "basic",   # advanced 要 2 credits，先省着
                "include_raw_content": False,
            },
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        payload = resp.json()

        if not isinstance(payload.get("results"), list):
            raise RuntimeError("Tavily 搜索响应异常")
        hits: List[SearchHit] = []
        for item in payload.get("results") or []:
            url = item.get("url") or ""
            if not url or _is_platform(url):
                continue
            hits.append(
                SearchHit(
                    id=url,
                    name=(item.get("title") or "").strip()[:80],
                    role=_host(url),
                    url=url,
                    snippet=(item.get("content") or "").strip()[:1200],
                )
            )
            if len(hits) >= k:
                break
        return hits


def make_searcher(provider: str = "") -> _WebSearcher:
    """指定来源时严格使用该来源，避免影响定时采集和实验。"""
    name = (provider or os.getenv("SEARCH_PROVIDER", "baidu")).strip().lower()
    factory = {"baidu": BaiduSearcher, "bocha": BochaSearcher, "tavily": TavilySearcher}.get(name)
    if not factory:
        raise RuntimeError("未知搜索来源")
    searcher = factory()
    if not searcher.api_key.strip():
        raise RuntimeError(f"{name.upper()}_API_KEY 未配置")
    return searcher


def make_live_searcher() -> _WebSearcher:
    """仅在线补搜在 Tavily 缺少配置时选用百度。运行中不跨供应商重发。"""
    if (os.getenv("SEARCH_PROVIDER", "baidu").strip().lower() == "tavily"
            and not os.getenv("TAVILY_API_KEY", "").strip()):
        searcher = make_searcher("baidu")
        searcher.fallback = True
        return searcher
    return make_searcher()
