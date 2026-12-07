"""读一个人的 GitHub —— 判断他是谁、在做什么、做成过什么。

为什么从 GitHub 开始：
  个人站上最爱挂的两个外链，一个是博客，一个是 GitHub。
  而 GitHub 比个人站**诚实得多** —— star、提交时间、语言分布都是行为留下的，
  不是自己写的自我评价。

数据来源：GitHub 公开 REST API（不用 token 也能用，60 次/小时；
         配 `GITHUB_TOKEN` 可以到 5000 次/小时）。
"""

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

API = "https://api.github.com"
TIMEOUT = 12.0
USER_AGENT = "SuperOPCHub/0.1"

_GITHUB_RE = re.compile(r"github\.com/([A-Za-z0-9-]{1,39})", re.I)


def parse_github(text: str) -> str:
    """从一段文字 / 网址里找出 GitHub 用户名。找不到返回空串。"""
    m = _GITHUB_RE.search(text or "")
    if not m:
        return ""
    name = m.group(1)
    # 这些是 GitHub 的功能路径，不是用户名
    if name.lower() in {
        "features", "topics", "collections", "sponsors", "about", "pricing",
        "login", "join", "settings", "marketplace", "explore", "orgs", "apps",
    }:
        return ""
    return name


def is_github_url(url: str) -> bool:
    return bool(parse_github(url))


def _headers() -> Dict[str, str]:
    h = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
    token = os.getenv("GITHUB_TOKEN", "")
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _get(path: str) -> Optional[Any]:
    try:
        resp = httpx.get(f"{API}{path}", headers=_headers(), timeout=TIMEOUT)
    except Exception:
        return None
    if resp.status_code != 200:
        return None
    try:
        return resp.json()
    except Exception:
        return None


def _get_raw(path: str) -> str:
    try:
        resp = httpx.get(
            f"{API}{path}",
            headers={**_headers(), "Accept": "application/vnd.github.raw"},
            timeout=TIMEOUT,
        )
    except Exception:
        return ""
    return resp.text if resp.status_code == 200 else ""


@dataclass
class GitHubProfile:
    login: str = ""
    ok: bool = True
    error: str = ""

    name: str = ""
    bio: str = ""
    company: str = ""
    location: str = ""
    blog: str = ""
    followers: int = 0
    public_repos: int = 0
    created_at: str = ""

    languages: Dict[str, int] = field(default_factory=dict)   # 语言 → 仓库数
    total_stars: int = 0
    top_repos: List[Dict[str, Any]] = field(default_factory=list)   # 按 star 排
    recent_repos: List[Dict[str, Any]] = field(default_factory=list)  # 按最近推送
    readme: str = ""

    def to_text(self) -> str:
        """给模型看的一段紧凑画像。"""
        lines = [f"GitHub：{self.login}" + (f"（{self.name}）" if self.name else "")]
        if self.bio:
            lines.append(f"简介：{self.bio}")
        meta = []
        if self.location:
            meta.append(self.location)
        if self.blog:
            meta.append(self.blog)
        if self.created_at:
            meta.append(f"{self.created_at[:4]} 年注册")
        meta.append(f"{self.public_repos} 个仓库")
        meta.append(f"{self.followers} 关注者")
        if self.total_stars:
            meta.append(f"原创仓库共 {self.total_stars} star")
        lines.append("｜".join(meta))

        if self.languages:
            langs = sorted(self.languages.items(), key=lambda kv: -kv[1])[:4]
            lines.append("主力语言：" + " / ".join(f"{k}({v})" for k, v in langs))

        if self.top_repos:
            lines.append("代表项目：")
            for r in self.top_repos[:5]:
                desc = (r.get("description") or "").strip()[:60]
                lines.append(f"  · {r['name']} ★{r.get('stars', 0)} [{r.get('language') or '-'}] {desc}")

        if self.recent_repos:
            names = "、".join(r["name"] for r in self.recent_repos[:5])
            lines.append(f"最近还在动：{names}")

        if self.readme:
            lines.append(f"自我介绍（README）：{self.readme[:600]}")

        return "\n".join(lines)


def read_github(login_or_url: str, max_repos: int = 60) -> GitHubProfile:
    """读一个人的 GitHub。任何失败都返回 ok=False，不抛异常。"""
    raw = (login_or_url or "").strip()
    login = parse_github(raw)
    if not login and raw and not any(ch in raw for ch in "/. "):
        login = raw.lstrip("@")     # 允许直接传 "tw93"
    if not login:
        return GitHubProfile(ok=False, error=f"不是 GitHub 地址：{raw[:40]}")

    user = _get(f"/users/{login}")
    if not user:
        return GitHubProfile(login=login, ok=False, error=f"读不到用户 {login}（不存在 / 限流 / 网络）")

    profile = GitHubProfile(
        login=user.get("login") or login,
        name=user.get("name") or "",
        bio=user.get("bio") or "",
        company=user.get("company") or "",
        location=user.get("location") or "",
        blog=user.get("blog") or "",
        followers=user.get("followers") or 0,
        public_repos=user.get("public_repos") or 0,
        created_at=user.get("created_at") or "",
    )

    repos = _get(f"/users/{login}/repos?per_page=100&sort=pushed") or []
    repos = repos[:max_repos]

    own = [r for r in repos if not r.get("fork")]
    for r in own:
        lang = r.get("language")
        if lang:
            profile.languages[lang] = profile.languages.get(lang, 0) + 1
        profile.total_stars += r.get("stargazers_count") or 0

    def brief(r: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "name": r.get("name") or "",
            "description": r.get("description") or "",
            "stars": r.get("stargazers_count") or 0,
            "language": r.get("language") or "",
            "pushed_at": r.get("pushed_at") or "",
            "topics": r.get("topics") or [],
        }

    profile.top_repos = [brief(r) for r in sorted(own, key=lambda x: -(x.get("stargazers_count") or 0))][:5]
    profile.recent_repos = [brief(r) for r in sorted(own, key=lambda x: x.get("pushed_at") or "")[::-1]][:5]

    # Profile README：仓库名和用户名同名的那个
    profile.readme = _get_raw(f"/repos/{login}/{login}/readme").strip()

    return profile


def account_age_years(created_at: str) -> float:
    try:
        dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        return round((datetime.now(timezone.utc) - dt).days / 365.25, 1)
    except Exception:
        return 0.0
