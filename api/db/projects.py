"""项目墙的本地存储 —— 「同行」tab 的数据。

和 `records.py` 是**两件事**：

    records   = 关于【人】  这个站是谁的、他愿意被找到      → 单向：他被搜到
    projects  = 关于【事】  这个项目在做什么、卡在哪、谁愿意一起 → 双向：一起做事

⭐ **「卡在哪」是这里最值钱的字段。**
   它是第 3 层（他此刻的状态）—— 公网上搜不到，只有他自己知道。
   而且它天然在邀请人：「我卡住了」= 谁愿意来。
   （「我在做什么」是简历，「我卡在哪」才是邀请。）

⚠️ **未做**：项目归属的验证。现在谁都能发一条。
   以后应该复用「登记」那套挂码验证 —— 把「这个站是我的」换成「这个项目是我的」。
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "projects.json"

#: 参与人字段留空的默认值 —— 不编名字
DEFAULT_BY = "（没写）"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _load() -> List[Dict[str, Any]]:
    if not DATA_FILE.exists():
        return []
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save(projects: List[Dict[str, Any]]) -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(
        json.dumps(projects, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def fetch_projects() -> List[Dict[str, Any]]:
    """所有项目，**新的在前**。"""
    items = _load()
    items.sort(key=lambda p: p.get("created_at") or "", reverse=True)
    return items


def get_project(project_id: str) -> Optional[Dict[str, Any]]:
    for p in _load():
        if p.get("id") == project_id:
            return p
    return None


def create_project(
    data: Dict[str, Any], emails: Optional[List[str]] = None
) -> Dict[str, Any]:
    """挂一个新项目。

    必填：name / what / stuck / join
    （`stuck` 是必填的 —— 没有卡点的项目，别人不知道能帮上什么。）

    `emails` 由调用方（`main.py`）从他填的链接上抓来 ——
    ⚠️ **db 层不该自己去抓网页**（那是 service 的事）。
       这里只负责存。
    """
    name = (data.get("name") or "").strip()
    what = (data.get("what") or "").strip()
    stuck = (data.get("stuck") or "").strip()
    join = (data.get("join") or "").strip()

    if not name:
        raise ValueError("项目名必填")
    if not what:
        raise ValueError("「这是什么」必填")
    if not stuck:
        raise ValueError("「卡在哪」必填 —— 没有卡点，别人不知道能帮上什么")
    if not join:
        raise ValueError("「怎么加入」必填")

    project = {
        "id": str(uuid.uuid4()),
        "name": name,
        "what": what,
        "where": (data.get("where") or "").strip(),
        "stuck": stuck,
        "join": join,
        "by": (data.get("by") or "").strip() or DEFAULT_BY,
        "url": (data.get("url") or "").strip(),
        #: 代码仓库 —— 「想了解这个项目的人」该去的地方
        #: ⚠️ 如果填了但仓库是私有的，那比不填更糟（点进去 404 = 不可信）
        "repo": (data.get("repo") or "").strip(),
        #: 从他那个链接上读到的邮箱 —— 回答「怎么联系他」
        "emails": emails or [],
        "created_at": _now(),
    }

    projects = _load()
    projects.append(project)
    _save(projects)
    return project
