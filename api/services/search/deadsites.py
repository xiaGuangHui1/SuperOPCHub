"""死站名单 —— 打不开的站记下来，以后别再召回。

⚠️ 池子里的站很多是抓来的陈年地址，早就挂了。
   每次都去读一遍既费时间又没结果 —— 读过一次失败，就记下来。
   后来又能打开了，就自动移出名单。

存储：`api/data/dead_sites.json`（url → 最后一次失败时间）
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Iterable, Set

DEAD_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "dead_sites.json"


def _load() -> dict:
    try:
        data = json.loads(DEAD_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(data: dict) -> None:
    try:
        DEAD_FILE.parent.mkdir(parents=True, exist_ok=True)
        DEAD_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def load_dead() -> Set[str]:
    """当前的死站集合。"""
    return set(_load().keys())


def mark_dead(url: str) -> None:
    if not url:
        return
    data = _load()
    data[url] = datetime.now().isoformat(timespec="seconds")
    _save(data)


def mark_alive(url: str) -> None:
    """后来又能读了 —— 从名单里移除。"""
    if not url:
        return
    data = _load()
    if url in data:
        data.pop(url, None)
        _save(data)
