"""把 data/profiles.json 灌进境内 Postgres 的 person_profiles（权威源）。

用法（在 api/ 目录；需要 DATABASE_URL）：

    PYTHONPATH=. .venv/bin/python -m services.profiles.import_pg --dry-run
    PYTHONPATH=. .venv/bin/python -m services.profiles.import_pg

设计取舍：
  · 用 host 做主键 + ON CONFLICT 更新 —— 重复跑是安全的（幂等）
  · 文件层（profiles.json）从此降级为「导出/备份」，不再是真相
  · 日期字段为空就写 NULL，别用空串冒充「今天核验过」
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

import psycopg
from psycopg.types.json import Jsonb

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
PROFILES = DATA_DIR / "profiles.json"

UPSERT = """
INSERT INTO person_profiles (
    host, name, url, kind, industry, has_agent, summary,
    services, skills, emails, github, evidence,
    text_len, confidence, first_seen, last_verified, version, status, denied
) VALUES (
    %(host)s, %(name)s, %(url)s, %(kind)s, %(industry)s, %(has_agent)s, %(summary)s,
    %(services)s, %(skills)s, %(emails)s, %(github)s, %(evidence)s,
    %(text_len)s, %(confidence)s, %(first_seen)s, %(last_verified)s, %(version)s, %(status)s, %(denied)s
)
ON CONFLICT (host) DO UPDATE SET
    name = EXCLUDED.name,
    url = EXCLUDED.url,
    kind = EXCLUDED.kind,
    industry = EXCLUDED.industry,
    has_agent = EXCLUDED.has_agent,
    summary = EXCLUDED.summary,
    services = EXCLUDED.services,
    skills = EXCLUDED.skills,
    emails = EXCLUDED.emails,
    github = EXCLUDED.github,
    evidence = EXCLUDED.evidence,
    text_len = EXCLUDED.text_len,
    confidence = EXCLUDED.confidence,
    last_verified = EXCLUDED.last_verified,
    version = GREATEST(person_profiles.version, EXCLUDED.version),
    status = EXCLUDED.status,
    updated_at = NOW()
"""


def _list(v: Any) -> List[str]:
    if not v:
        return []
    if isinstance(v, str):
        return [v] if v.strip() else []
    return [str(x) for x in v if str(x).strip()]


def _date(v: Any):
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except Exception:
        return None


def to_row(host: str, p: Dict[str, Any]) -> Dict[str, Any]:
    contacts = p.get("contacts") or {}
    ev = p.get("evidence") or []
    if isinstance(ev, list):
        ev = [e if isinstance(e, dict) else {"quote": str(e)} for e in ev]
    else:
        ev = []
    return {
        "host": host,
        "name": (p.get("name") or "")[:200],
        "url": (p.get("url") or "")[:500],
        "kind": p.get("kind") or "unknown",
        "industry": p.get("industry") or "",
        "has_agent": p.get("has_agent") or "unknown",
        "summary": (p.get("summary") or "")[:1000],
        "services": _list(p.get("services")),
        "skills": _list(p.get("skills"))[:12],
        "emails": _list(contacts.get("emails"))[:5],
        "github": (contacts.get("github") or "")[:80],
        "evidence": Jsonb(ev[:10]),
        "text_len": int(p.get("text_len") or 0),
        "confidence": float(p.get("confidence") or 0),
        "first_seen": _date(p.get("first_seen")),
        "last_verified": _date(p.get("last_verified")),
        "version": int(p.get("version") or 1),
        "status": p.get("status") or "seed",
        "denied": int(p.get("denied") or 0),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    if not PROFILES.exists():
        print("没有 data/profiles.json，先跑 services.profiles.builder")
        return
    profiles: Dict[str, Dict[str, Any]] = json.loads(PROFILES.read_text(encoding="utf-8"))
    items = list(profiles.items())
    if args.limit:
        items = items[: args.limit]
    print(f"待导入 {len(items)} 份档案")

    if args.dry_run:
        h, p = items[0]
        print("样例：", json.dumps(to_row(h, p), ensure_ascii=False, default=str)[:400])
        print("（dry-run，未写库）")
        return

    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        raise SystemExit("DATABASE_URL 未配置")

    ok = 0
    with psycopg.connect(dsn, connect_timeout=8) as con, con.cursor() as cur:
        for i, (host, p) in enumerate(items, 1):
            try:
                cur.execute(UPSERT, to_row(host, p))
                ok += 1
            except Exception as e:
                print(f"  ! {host}: {type(e).__name__}: {str(e)[:80]}")
                con.rollback()
                continue
            if i % 200 == 0:
                con.commit()
                print(f"  已处理 {i}")
        con.commit()

    with psycopg.connect(dsn, connect_timeout=8) as con, con.cursor() as cur:
        cur.execute("SELECT count(*) FROM person_profiles")
        total = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM person_profiles WHERE status='profiled'")
        profiled = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM person_profiles WHERE cardinality(emails) > 0")
        with_mail = cur.fetchone()[0]
    print(f"导入 {ok} 份 | 库里共 {total} 份，其中已读正文 {profiled}，有邮箱 {with_mail}")


if __name__ == "__main__":
    main()
