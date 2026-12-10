"""数据源：GitHub —— 用「仓库」找人，而不是用「自我介绍」找人。

为什么加这个源：
    SuperOPCHub 原来的池子是中文个人博客，做技术单时命中率极低
    （实测 1197 份档案里 evm / solidity / wagmi 全是 0）。
    技术人的真实证据在仓库里：写了什么语言、最近还在不活跃、项目有没有人用。

做法（不是抓所有 GitHub 用户，而是从「相关仓库」反查人）：
    1. 按 topic / 语言 / star / 最近推送 搜仓库
    2. 取仓库的 owner（只要 User，不要 Organization）
    3. 拉这个人的 profile + 最近 5 个仓库（当证据）

产物：
    data/sources/github.json —— 与人档案同构，交给 sources/import_github.py 入库

合规：
    只读公开 API；只存 profile 上本来就公开的字段（名称、简介、博客、X、公开邮箱）；
    不抓私有仓库、不存 token。

用法（在 api/ 目录）：
    PYTHONPATH=. .venv/bin/python -m services.sources.github \
        --query "topic:defi language:typescript stars:>30" --limit 40
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import httpx

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
OUT_DIR = DATA_DIR / "sources"

API = "https://api.github.com"
UA = "SuperOPCHubBot/0.1 (+https://github.com/xiaGuangHui1/SuperOPCHub)"


def _token() -> str:
    tok = os.getenv("GITHUB_TOKEN", "").strip()
    if tok:
        return tok
    try:
        return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=8).stdout.strip()
    except Exception:
        return ""


def _client(token: str) -> httpx.Client:
    h = {"Accept": "application/vnd.github+json", "User-Agent": UA}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return httpx.Client(headers=h, timeout=20.0, follow_redirects=True)


def _sleep_if_needed(r: httpx.Response) -> None:
    """限流保护：快没额度了就歇一会儿，别把令牌打爆。"""
    remaining = r.headers.get("x-ratelimit-remaining")
    if remaining is not None and int(remaining) < 3:
        time.sleep(30)


def search_repos(client: httpx.Client, query: str, limit: int) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    page = 1
    while len(out) < limit and page <= 5:
        try:
            r = client.get(f"{API}/search/repositories",
                           params={"q": query, "sort": "stars", "order": "desc",
                                   "per_page": min(50, limit - len(out)), "page": page})
        except Exception as e:  # 网络抖一下不该整批作废
            print(f"  ! 仓库搜索网络错误：{type(e).__name__}")
            break
        if r.status_code == 403:
            print("  ! 仓库搜索被限流，稍等")
            time.sleep(45)
            continue
        if r.status_code != 200:
            print(f"  ! 仓库搜索失败 {r.status_code}: {r.text[:80]}")
            break
        items = r.json().get("items") or []
        if not items:
            break
        out.extend(items)
        page += 1
        _sleep_if_needed(r)
    return out[:limit]


def search_users(client: httpx.Client, query: str, limit: int) -> List[str]:
    """直接搜人：/search/users 支持 language / location / followers / topic。"""
    logins: List[str] = []
    page = 1
    while len(logins) < limit and page <= 4:
        try:
            r = client.get(f"{API}/search/users",
                           params={"q": query, "per_page": min(50, limit - len(logins)), "page": page})
        except Exception as e:  # 同上
            print(f"  ! 用户搜索网络错误：{type(e).__name__}")
            break
        if r.status_code == 403:
            print("  ! 用户搜索被限流，稍等")
            time.sleep(45)
            continue
        if r.status_code != 200:
            print(f"  ! 用户搜索失败 {r.status_code}: {r.text[:80]}")
            break
        items = r.json().get("items") or []
        if not items:
            break
        for it in items:
            login = it.get("login") or ""
            if login and login not in logins:
                logins.append(login)
        page += 1
        _sleep_if_needed(r)
    return logins[:limit]


def profile_to_record(user: Dict[str, Any], repos: List[Dict[str, Any]]) -> Dict[str, Any]:
    login = user.get("login") or ""
    langs = sorted({(r.get("language") or "") for r in repos if r.get("language")})
    skills = [x for x in langs if x][:6]
    evidence = [
        {
            "quote": f"{r['name']}：{r.get('description') or '（无描述）'}（"
                     f"{r.get('stargazers_count', 0)} star，最近推送 {str(r.get('pushed_at') or '')[:10]}）",
            "source": r.get("html_url") or "",
            "type": "仓库",
        }
        for r in repos[:4]
    ]
    bio = (user.get("bio") or "").strip()
    summary = bio or f"GitHub 用户，主要写 {'/'.join(skills) or '代码'}，公开仓库 {user.get('public_repos', 0)} 个"
    if len(summary) > 120:
        summary = summary[:120] + "…"
    return {
        "host": f"github.com/{login}",
        "name": (user.get("name") or login)[:60],
        "url": user.get("html_url") or f"https://github.com/{login}",
        "kind": "personal",
        "industry": "开发",
        "has_agent": "unknown",
        "summary": summary,
        "services": [],
        "skills": skills,
        "emails": [user["email"]] if user.get("email") else [],
        "github": login,
        "evidence": evidence,
        "text_len": sum(len(e["quote"]) for e in evidence),
        "confidence": 0.7,
        "first_seen": datetime.now().strftime("%Y-%m-%d"),
        "last_verified": datetime.now().strftime("%Y-%m-%d"),
        "version": 1,
        "status": "profiled",
        "denied": 0,
        # 额外线索（不入库主字段，给人看）
        "blog": user.get("blog") or "",
        "twitter": user.get("twitter_username") or "",
        "company": user.get("company") or "",
        "location": user.get("location") or "",
        "followers": user.get("followers", 0),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", action="append", default=[],
                    help="GitHub 仓库搜索式，可重复给多个")
    ap.add_argument("--user-query", action="append", default=[],
                    help="用户搜索式（language:typescript location:china followers:>50），可重复")
    ap.add_argument("--limit", type=int, default=40, help="每个查询取多少个仓库/用户")
    ap.add_argument("--out", default="github.json")
    args = ap.parse_args()

    token = _token()
    print(f"令牌：{'有' if token else '无（限流严重，强烈建议先 gh auth login）'}")

    seen: Set[str] = set()
    records: List[Dict[str, Any]] = []

    try:
      with _client(token) as client:
        # 路线一：从仓库反查人
        for q in args.query:
            print(f"\n▶ 搜仓库：{q}")
            repos = search_repos(client, q, args.limit)
            owners = []
            for r in repos:
                owner = (r.get("owner") or {})
                if owner.get("type") != "User":
                    continue
                login = owner.get("login") or ""
                if not login or login in seen:
                    continue
                seen.add(login)
                owners.append(login)
            print(f"  仓库 {len(repos)} 个 → 新用户 {len(owners)} 个")

            for login in owners:
                try:
                    u = client.get(f"{API}/users/{login}")
                    if u.status_code != 200:
                        continue
                    user = u.json()
                    if (user.get("type") or "") != "User":
                        continue
                    rp = client.get(f"{API}/users/{login}/repos",
                                    params={"sort": "pushed", "per_page": 5})
                    repos_of = rp.json() if rp.status_code == 200 else []
                    rec = profile_to_record(user, repos_of or [])
                    records.append(rec)
                    if len(records) % 50 == 0:
                        _write(records, args.out)  # 每 50 人落一次盘，崩了不至于全丢
                    print(f"  + {login:24} {rec['summary'][:40]}")
                    _sleep_if_needed(rp)
                except Exception as e:
                    print(f"  ! {login}: {type(e).__name__}")
                time.sleep(0.4)

        # 路线二：直接搜人
        for q in args.user_query:
            print(f"\n▶ 搜用户：{q}")
            logins = [x for x in search_users(client, q, args.limit) if x not in seen]
            print(f"  新增用户 {len(logins)} 个")
            for login in logins:
                seen.add(login)
                try:
                    u = client.get(f"{API}/users/{login}")
                    if u.status_code != 200:
                        continue
                    user = u.json()
                    if (user.get("type") or "") != "User":
                        continue
                    rp = client.get(f"{API}/users/{login}/repos",
                                    params={"sort": "pushed", "per_page": 5})
                    repos_of = rp.json() if rp.status_code == 200 else []
                    rec = profile_to_record(user, repos_of or [])
                    records.append(rec)
                    if len(records) % 50 == 0:
                        _write(records, args.out)  # 每 50 人落一次盘，崩了不至于全丢
                    print(f"  + {login:24} {rec['summary'][:40]}")
                    _sleep_if_needed(rp)
                except Exception as e:
                    print(f"  ! {login}: {type(e).__name__}")
                time.sleep(0.4)

    except Exception as e:  # 中途挂了也要把已抓到的存下来（2026-12-08 白跑一轮的教训）
        print(f"\n! 中途中断（{type(e).__name__}: {e}），先把已抓到的 {len(records)} 人写盘")
        _write(records, args.out)
        raise

    _write(records, args.out)


def _write(records: List[Dict[str, Any]], out: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / out
    path.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n共 {len(records)} 人 → {path}")
    print("下一步：把文件传到服务器执行 sources.import_github 入库")


if __name__ == "__main__":
    main()
