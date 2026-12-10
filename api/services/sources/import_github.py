"""把 sources/github.json 灌进 person_profiles。

用法（在 api/ 目录，需要 DATABASE_URL）：
    PYTHONPATH=. .venv/bin/python -m services.sources.import_github --file data/sources/github.json
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

SQL = """
INSERT INTO person_profiles (
    host, name, url, kind, industry, has_agent, summary, services, skills,
    emails, github, evidence, text_len, confidence, first_seen, last_verified,
    version, status, denied
) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
ON CONFLICT (host) DO UPDATE SET
    name = EXCLUDED.name, url = EXCLUDED.url, summary = EXCLUDED.summary,
    skills = EXCLUDED.skills, emails = EXCLUDED.emails, github = EXCLUDED.github,
    evidence = EXCLUDED.evidence, confidence = EXCLUDED.confidence,
    last_verified = EXCLUDED.last_verified, status = EXCLUDED.status,
    updated_at = NOW()
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="data/sources/github.json")
    args = ap.parse_args()

    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        raise SystemExit("DATABASE_URL 未配置")

    path = Path(args.file)
    if not path.is_absolute():
        path = Path(__file__).resolve().parent.parent.parent / path
    rows = json.loads(path.read_text(encoding="utf-8"))
    print(f"待导入 {len(rows)} 人")

    ok = 0
    with psycopg.connect(dsn, connect_timeout=8) as con, con.cursor() as cur:
        for r in rows:
            try:
                cur.execute(SQL, (
                    r["host"], r.get("name", ""), r.get("url", ""),
                    r.get("kind", "personal"), r.get("industry", ""),
                    r.get("has_agent", "unknown"), r.get("summary", ""),
                    r.get("services") or [], r.get("skills") or [],
                    r.get("emails") or [], r.get("github", ""),
                    Jsonb(r.get("evidence") or []), r.get("text_len", 0),
                    r.get("confidence", 0.7), r.get("first_seen"),
                    r.get("last_verified"), r.get("version", 1),
                    r.get("status", "profiled"), r.get("denied", 0),
                ))
                ok += 1
            except Exception as e:
                print(f"  ! {r.get('host')}: {type(e).__name__}: {str(e)[:60]}")
        con.commit()
        cur.execute("SELECT count(*) FROM person_profiles")
        print(f"导入 {ok} 人 | 库中共 {cur.fetchone()[0]} 份档案")


if __name__ == "__main__":
    main()
