"""境内 PostgreSQL 数据层 —— 替代原来的 Supabase REST 客户端。

为什么换：
  Supabase 没有中国区。画像里有姓名、邮箱这类个人信息，存在境外就是
  「个人信息出境」，商用要过 PIPL 第 38 条（安全评估 / 标准合同 / 认证）。
  自建在境内服务器上，这个问题直接消失。

和 `db/supabase.py` 的关系：
  函数签名保持一致（fetch_opc_profiles / save_demand_profile / ...），
  所以上层只改一行 import，逻辑不用动。
  旧文件保留，万一要回滚。

连接串来自环境变量 `DATABASE_URL`。
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import psycopg
from psycopg.rows import dict_row

#: 表里真实存在的列 —— 和 migrations_local/001_local_schema.sql 对齐
DEMAND_COLUMNS = {
    "session_id", "user_id", "project_type", "project_scope", "target_users",
    "constraints", "collaboration_mode", "industry", "service_expectations",
    "budget_min", "budget_max", "timeline", "skills_required", "description", "status",
}


def _dsn() -> str:
    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        raise RuntimeError("DATABASE_URL 未配置：境内数据库连接串缺失")
    return dsn


def _conn() -> psycopg.Connection:
    # connect_timeout 短一点：数据库挂了要立刻报错，不要拖住整个请求
    return psycopg.connect(_dsn(), row_factory=dict_row, connect_timeout=5)


def fetch_opc_profiles() -> List[Dict[str, Any]]:
    """所有可用（未删、可接单）的 OPC 画像。"""
    with _conn() as con, con.cursor() as cur:
        cur.execute(
            "SELECT * FROM opc_profiles "
            "WHERE is_deleted = FALSE AND is_available = TRUE "
            "ORDER BY created_at DESC"
        )
        return list(cur.fetchall())


def fetch_opc_profiles_by_ids(ids: List[str]) -> List[Dict[str, Any]]:
    if not ids:
        return []
    with _conn() as con, con.cursor() as cur:
        cur.execute(
            "SELECT * FROM opc_profiles WHERE id = ANY(%s::uuid[]) AND is_deleted = FALSE",
            (ids,),
        )
        return list(cur.fetchall())


def save_demand_profile(profile: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """按 session_id 插入或更新需求画像。"""
    clean = {k: v for k, v in profile.items() if k in DEMAND_COLUMNS}
    if not clean.get("session_id"):
        raise ValueError("save_demand_profile 需要 session_id")

    cols = list(clean)
    with _conn() as con, con.cursor() as cur:
        cur.execute(
            "SELECT id FROM demand_profiles WHERE session_id = %s AND is_deleted = FALSE LIMIT 1",
            (clean["session_id"],),
        )
        row = cur.fetchone()
        if row:
            assignments = ", ".join(f"{c} = %s" for c in cols if c != "session_id")
            cur.execute(
                f"UPDATE demand_profiles SET {assignments}, updated_at = NOW() WHERE id = %s RETURNING *",
                [clean[c] for c in cols if c != "session_id"] + [row["id"]],
            )
        else:
            placeholders = ", ".join(["%s"] * len(cols))
            cur.execute(
                f"INSERT INTO demand_profiles ({', '.join(cols)}) VALUES ({placeholders}) RETURNING *",
                [clean[c] for c in cols],
            )
        out = cur.fetchone()
        con.commit()
        return out


def save_conversation_message(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """存一条对话消息。"""
    cols = [k for k in ("session_id", "user_id", "role", "content") if k in msg]
    if not {"session_id", "role", "content"} <= set(cols):
        raise ValueError("save_conversation_message 需要 session_id / role / content")
    placeholders = ", ".join(["%s"] * len(cols))
    with _conn() as con, con.cursor() as cur:
        cur.execute(
            f"INSERT INTO conversation_history ({', '.join(cols)}) VALUES ({placeholders}) RETURNING *",
            [msg[c] for c in cols],
        )
        out = cur.fetchone()
        con.commit()
        return out


def fetch_person_profiles(limit: int = 0) -> List[Dict[str, Any]]:
    """人档案（权威源）。索引构建从这里读，不再读 JSON。"""
    sql = "SELECT * FROM person_profiles ORDER BY host"
    if limit:
        sql += f" LIMIT {int(limit)}"
    with _conn() as con, con.cursor() as cur:
        cur.execute(sql)
        return list(cur.fetchall())


def search_person_profiles(
    keywords: list[str],
    industry: str = "",
    kind: str = "",
    has_agent: str = "",
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """按关键词 + 条件找人（交付卡用）。

    ⚠️ 用 ILIKE 而不是全文检索：交付是低频动作（一单查几次），
       可读性和可调试性比性能重要；关键词只有几个，够快。
    """
    clauses = ["status <> 'removed'"]
    args: list[Any] = []
    if keywords:
        likes = []
        for kw in keywords[:6]:
            likes.append(
                "(summary ILIKE %s OR name ILIKE %s OR array_to_string(skills,' ') ILIKE %s "
                "OR array_to_string(services,' ') ILIKE %s)"
            )
            args.extend([f"%{kw}%"] * 4)
        clauses.append("(" + " OR ".join(likes) + ")")
    if industry:
        clauses.append("industry = %s")
        args.append(industry)
    if kind and kind != "unknown":
        clauses.append("kind = %s")
        args.append(kind)
    if has_agent in ("yes", "no"):
        clauses.append("has_agent = %s")
        args.append(has_agent)
    args.append(int(limit))
    sql = (
        "SELECT * FROM person_profiles WHERE " + " AND ".join(clauses) +
        " ORDER BY confidence DESC NULLS LAST, last_verified DESC NULLS LAST LIMIT %s"
    )
    with _conn() as con, con.cursor() as cur:
        cur.execute(sql, args)
        return list(cur.fetchall())
