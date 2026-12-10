"""联系方式补全 —— 把「一个网址」变成「能找到人」。

为什么这是商业化最硬的一环：
    交付卡上写「联系：https://xxx.com」，客户还要自己去站上翻，等于没交付。
    实测 499 份已读档案里只有 56 份（11%）抽到邮箱。

三招（按可靠度排）：
    1. mailto: 链接 —— 站主主动写的，最可靠
    2. /contact 页面 —— 抓取时没读，这里补一次
    3. GitHub 公开邮箱 —— 站上给了 GitHub 用户名时，查公开 profile

合规：
    只收页面上公开的邮箱；不猜、不拼（不生成 name@domain 这种）。
    拿不到就留空 —— 空比错的好。

用法（在 api/ 目录）：

    PYTHONPATH=. .venv/bin/python -m services.profiles.contacts --limit 100
    PYTHONPATH=. .venv/bin/python -m services.profiles.contacts --limit 100 --apply
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Set

import httpx

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
TEXT_DIR = DATA_DIR / "text"
HTML_DIR = DATA_DIR / "raw_html"
PROFILES = DATA_DIR / "profiles.json"

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MAILTO_RE = re.compile(r"mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", re.I)
GITHUB_RE = re.compile(r"github\.com/([A-Za-z0-9][A-Za-z0-9-]{1,38})")

#: 明显的假邮箱/占位符，别收
JUNK = ("example.com", "domain.com", "yourdomain", "email.com", "xxx@", "@2x", "sentry.io", "wixpress.com")

UA = "SuperOPCHubBot/0.1 (+https://github.com/xiaGuangHui1/SuperOPCHub; polite crawler)"
CONTACT_PATHS = ("/contact", "/contact-us", "/about")


def _clean_emails(raw: Set[str]) -> List[str]:
    out = []
    for e in raw:
        e = e.strip().strip(".,;:").lower()
        if not e or len(e) > 80:
            continue
        if any(j in e for j in JUNK):
            continue
        if e.endswith((".png", ".jpg", ".gif", ".svg")):
            continue
        if e not in out:
            out.append(e)
    return out[:3]


def from_text_and_html(host: str) -> Set[str]:
    found: Set[str] = set()
    for p in (HTML_DIR / f"{host}.html", TEXT_DIR / f"{host}.txt"):
        if not p.exists():
            continue
        try:
            body = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        found.update(m.group(1) for m in MAILTO_RE.finditer(body))
        found.update(EMAIL_RE.findall(body))
    return found


def from_contact_page(host: str, client: httpx.Client) -> Set[str]:
    found: Set[str] = set()
    for path in CONTACT_PATHS:
        url = f"https://{host}{path}"
        try:
            r = client.get(url, timeout=10.0, follow_redirects=True)
            if r.status_code != 200 or len(r.content) > 1_500_000:
                continue
            found.update(m.group(1) for m in MAILTO_RE.finditer(r.text))
            found.update(EMAIL_RE.findall(r.text))
        except Exception:
            continue
    return found


def from_github(user: str, client: httpx.Client) -> List[str]:
    """GitHub 公开 profile 上的邮箱（很多人不填，填了就是公开的）。"""
    try:
        r = client.get(f"https://api.github.com/users/{user}", timeout=8.0)
        if r.status_code != 200:
            return []
        email = (r.json() or {}).get("email") or ""
        return [email] if email else []
    except Exception:
        return []


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--no-github", action="store_true", help="不查 GitHub（省限流）")
    args = ap.parse_args()

    if not PROFILES.exists():
        print("没有 profiles.json")
        return
    profiles: Dict[str, Dict[str, Any]] = json.loads(PROFILES.read_text(encoding="utf-8"))

    todo = [(h, p) for h, p in profiles.items()
            if p.get("status") == "profiled" and not (p.get("contacts") or {}).get("emails")]
    todo = todo[: args.limit]
    print(f"待补联系方式 {len(todo)} 份（已读正文但没邮箱的）\n")

    gained = 0
    with httpx.Client(headers={"User-Agent": UA}, timeout=10.0, follow_redirects=True) as client:
        for i, (host, p) in enumerate(todo, 1):
            emails: Set[str] = set(from_text_and_html(host))
            src = "站内" if emails else ""
            if not emails:
                emails |= from_contact_page(host, client)
                src = "联系页" if emails else src
            if not emails and not args.no_github:
                m = GITHUB_RE.search((p.get("url") or "") + " " + json.dumps(p.get("evidence") or [], ensure_ascii=False))
                gh = (p.get("contacts") or {}).get("github") or (m.group(1) if m else "")
                if gh and gh.lower() not in ("pages", "features", "topics", "about", "pricing"):
                    got = from_github(gh, client)
                    if got:
                        emails |= set(got)
                        src = "GitHub"

            final = _clean_emails(emails)
            if final:
                gained += 1
                p.setdefault("contacts", {})
                p["contacts"]["emails"] = final
                print(f"[{i}/{len(todo)}] {host:30} +{len(final)} ({src}) {' / '.join(final)}")
            else:
                if i % 25 == 0:
                    print(f"[{i}/{len(todo)}] … 已扫 {i} 份，新增 {gained}")

    print(f"\n本轮扫 {len(todo)} 份，新补到邮箱 {gained} 份")

    if args.apply and gained:
        PROFILES.write_text(json.dumps(profiles, ensure_ascii=False, indent=1), encoding="utf-8")
        # ⚠️ 单份档案也要写：builder 是从 profiles/<host>.json 读旧的，
        #    只写聚合文件的话，下一次 builder 跑完邮箱就没了
        PDIR = DATA_DIR / "profiles"
        saved = 0
        for host, p in profiles.items():
            fp = PDIR / f"{host}.json"
            if fp.exists() and (p.get("contacts") or {}).get("emails"):
                fp.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
                saved += 1
        print(f"已写回 profiles.json 与 {saved} 份单份档案")
        # 有数据库就顺手更新（只改 emails 一列）
        dsn = os.getenv("DATABASE_URL", "").strip()
        if dsn:
            import psycopg
            with psycopg.connect(dsn, connect_timeout=8) as con, con.cursor() as cur:
                for host, p in profiles.items():
                    mails = (p.get("contacts") or {}).get("emails") or []
                    if mails:
                        cur.execute(
                            "UPDATE person_profiles SET emails=%s, updated_at=NOW() "
                            "WHERE host=%s AND cardinality(emails)=0",
                            (mails, host),
                        )
                con.commit()
            print("已同步到 Postgres")
    elif gained:
        print("（干跑，没有写文件。加 --apply 生效）")


if __name__ == "__main__":
    main()
