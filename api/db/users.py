"""账号系统 —— 邮箱 + 密码（本地 JSON 存储，无外部依赖）。

- 密码：PBKDF2-HMAC-SHA256 + 随机 salt，只存 hash
- 登录后发一个随机 token（会话），存 data/sessions.json
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
USERS_FILE = DATA_DIR / "users.json"
SESSIONS_FILE = DATA_DIR / "sessions.json"

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _load(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def is_valid_email(email: str) -> bool:
    return bool(_EMAIL_RE.match(email or ""))


def _hash_password(password: str, salt: Optional[str] = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000
    ).hex()
    return salt, dk


def _public(user: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": user["id"],
        "uid": user.get("uid") or ("OPC-" + user["id"][:6].upper()),
        "email": user["email"],
        "created_at": user.get("created_at"),
    }


def _gen_uid(users: Dict[str, Any]) -> str:
    """平台唯一 ID（给人看的，形如 OPC-3F7A2B）。"""
    existing = {u.get("uid") for u in users.values() if u.get("uid")}
    for _ in range(50):
        code = "OPC-" + secrets.token_hex(3).upper()
        if code not in existing:
            return code
    return "OPC-" + uuid.uuid4().hex[:8].upper()


def create_user(email: str, password: str) -> Dict[str, Any]:
    email = normalize_email(email)
    users = _load(USERS_FILE)
    for u in users.values():
        if u.get("email") == email:
            raise ValueError("这个邮箱已经注册过了")
    uid = uuid.uuid4().hex[:16]
    salt, dk = _hash_password(password)
    users[uid] = {
        "id": uid,
        "uid": _gen_uid(users),
        "email": email,
        "salt": salt,
        "password_hash": dk,
        "created_at": _now(),
    }
    _save(USERS_FILE, users)
    return _public(users[uid])


def authenticate(email: str, password: str) -> Optional[Dict[str, Any]]:
    email = normalize_email(email)
    users = _load(USERS_FILE)
    for u in users.values():
        if u.get("email") == email:
            _, dk = _hash_password(password, u.get("salt", ""))
            if hmac.compare_digest(dk, u.get("password_hash", "")):
                return _public(u)
            return None
    return None


def create_session(user_id: str) -> str:
    sessions = _load(SESSIONS_FILE)
    token = secrets.token_urlsafe(32)
    sessions[token] = {"user_id": user_id, "created_at": _now()}
    _save(SESSIONS_FILE, sessions)
    return token


def get_session_user(token: str) -> Optional[Dict[str, Any]]:
    sessions = _load(SESSIONS_FILE)
    sess = sessions.get(token or "")
    if not sess:
        return None
    users = _load(USERS_FILE)
    u = users.get(sess.get("user_id", ""))
    return _public(u) if u else None


def delete_session(token: str) -> None:
    sessions = _load(SESSIONS_FILE)
    if token in sessions:
        sessions.pop(token, None)
        _save(SESSIONS_FILE, sessions)
