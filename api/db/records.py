"""登记池本地存储 —— 用 JSON 文件存网站主主动登记的记录。

本地调试阶段替代 Supabase（Supabase 现在连不上）。

⚠️ 池子里混着两种人，靠 `_source` 分：
   「主动登记」（自己走进来、愿意被找到）和「抓取」（从网上捞的）。
   **搜索只该用前者**（`fetch_verified()`）。后者上线前要清掉或转成邀请制。

## 登记的字段（2026-10-15 重做）

原来的表单收了 6 个框（名称 / 角色 / 介绍 / 技能 / GitHub），**全是站上能读到的**（第 1、2 层）。
现在只收两样：

    必填  url           凭证 + 出口
    可选  looking_for   「你现在在想做什么」—— 第 3 层，**站上读不到，只有他自己知道**

其余的东西（名字、角色、技能）**验证时从站上现读**，不落到这里 ——
少存一份就少一份处理，也省得存成陈旧的副本。

## 验证（verified）

他人不在我们站上，怎么证明「这个站是他的」？
→ 给他一段代码挂到自己站上，我们抓一次看它在不在。

    提交 url       → 生成 verify_token，verified=False
    挂码 + 点验证   → 我们抓他的站找 token → 找到就 verified=True

⭐ 这一个动作顺带解决四件事：**可信**（站是他的）、**防冒名**、**加权**（外链）、
   **撤下**（他把代码删了 = 自动下线，不用跑到我们站上点开关）。
"""

import json
import re
import secrets
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "records.json"

#: 池子里两种人的标记
SOURCE_REGISTERED = "主动登记"
SOURCE_SCRAPED = "抓取（非主动登记）"

#: 他愿意以什么目的被联系（第 3 层的一种写法）
#:
#:   interest  只接受非商业交流（一起玩 / 交流 / 同好）—— **默认**
#:   business  也接受商业合作（要能签约开票 → 需要工商资质）
#:
#: ⚠️ 商业那条以后要加**资质核验**（营业执照）。现在只记录"他自己说的"。
INTENT_INTEREST = "interest"
INTENT_BUSINESS = "business"
VALID_INTENTS = {INTENT_INTEREST, INTENT_BUSINESS}


def normalize_intents(raw: Any) -> List[str]:
    """清洗意图字段。**默认永远是 `["interest"]`** —— 最保守的那个。

    ⚠️ 默认选保守，是因为「接受商业合作」是个**额外声明**：
       它意味着对方要能签约开票，也就意味着必须有工商资质。
       没勾的人不该被默认成"可以谈生意"。
    """
    if not raw:
        return [INTENT_INTEREST]
    if isinstance(raw, str):
        raw = [raw]
    cleaned = [i for i in raw if i in VALID_INTENTS]
    # 商业必然包含交流（不存在"只谈生意、不交流"），所以 business 自动带上 interest
    if INTENT_BUSINESS in cleaned and INTENT_INTEREST not in cleaned:
        cleaned.append(INTENT_INTEREST)
    return cleaned or [INTENT_INTEREST]

#: 徽章链接指向哪。线上换真域名；本地调试无所谓。
#: （以后有 /p/<id> 公开页了，改成指那儿更好 —— 点进去就是他的资料。）
PUBLIC_BASE_URL = "https://superopchub.com"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def url_key(url: str) -> str:
    """把 URL 归一化成「同一个站」的判据。

    ⚠️ **必须归一化。** 2026-10-16 实际踩到：同一个人登记了两次 ——
       `https://guanghuixia.com` 和 `www.guanghuixia.com` 被当成两个站，
       池子里出现两条、**而且两条的 verify_token 还不一样**。

    去掉：scheme / www. / 路径 / query / 尾斜杠 / 大小写。

    ⚠️ 去掉 `www.` 是**故意的**（宽松）：同一个站的两种写法比"两个真不同的站"
       常见得多 —— 对用户友好更重要。
    """
    u = (url or "").strip().lower()
    u = re.sub(r"^https?://", "", u)
    u = u.split("/")[0].split("?")[0].split("#")[0]
    if u.startswith("www."):
        u = u[4:]
    return u


def _load() -> List[Dict[str, Any]]:
    """读所有记录，文件不存在返回空列表"""
    if not DATA_FILE.exists():
        return []
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save(records: List[Dict[str, Any]]) -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def fetch_records() -> List[Dict[str, Any]]:
    """池子里所有记录（**含抓来的**）。只有调试/统计该用它。"""
    return _load()


def fetch_verified() -> List[Dict[str, Any]]:
    """⭐ **生产池**：只取**验证通过**的登记 —— **上线时搜索用这个**。"""
    return [r for r in _load() if r.get("verified")]


def fetch_records_by_owner(owner_id: str) -> List[Dict[str, Any]]:
    """某个账号名下的所有认证记录（一个账号可以有多个网站）。"""
    return [r for r in _load() if r.get("owner_id") == owner_id]


def fetch_all() -> List[Dict[str, Any]]:
    """**测试池**：抓来的 + 登记的，全都给 —— **只用于本地测算法**。

    ⚠️ 抓来的那些**本人不知道自己在池子里**（PIPL 上没有依据）。
       所以这个池子**只能本地自测**，不能对外。
       上线的开关在 `main.py` 的 `SEARCH_POOL`。
    """
    return _load()


def get_record(record_id: str) -> Optional[Dict[str, Any]]:
    for r in _load():
        if r.get("id") == record_id:
            return r
    return None


def badge_snippet(record: Dict[str, Any]) -> str:
    """给他挂到网站页脚的那段代码。

    一个动作，两个作用：

       ① 徽章 —— `href` 指向**他的公开资料页** `/p/<id>`，访客点进去能看他是谁
       ② 验证 —— `data-verify` 放着 token，我们抓一次页面找它就确认「站是他的」

    ⚠️ **为什么 token 不放 href 里**（早期版本是 `?s=<token>`）：
       href 是给人点/给人看的，塞个校验码进去又丑又难解释。
       `data-*` 属性是标准的"这是我的数据"，干净，而且不影响点击。

    ⚠️ 早期那版（`?s=<token>`）**继续有效** ——
       `readsite.find_token()` 就是在 HTML 里找那串 token，两种写法都能找到。
       所以已经挂在 guanghuixia.com 上的那段不用换。

    ⚠️ 设计约束：**必须自包含**（全用 style 属性、不用 class）——
       我们不知道他站上有什么 CSS，粘哪都得长一样。
       颜色是中性半透明 + `color:inherit`，浅色站 / 深色站都自然。
    """
    rid = record.get("id") or ""
    token = record.get("verify_token") or ""
    href = f"{PUBLIC_BASE_URL}/p/{rid}"
    return (
        f'<a href="{href}" target="_blank" rel="noopener" data-verify="{token}" '
        'style="display:inline-flex;align-items:center;gap:6px;padding:5px 11px;'
        "border:1px solid rgba(127,127,127,.28);border-radius:999px;"
        "background:rgba(127,127,127,.07);color:inherit;"
        "font-size:12px;line-height:1;text-decoration:none;"
        "font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif\">"
        '<span style="width:6px;height:6px;border-radius:50%;background:#22c55e;flex-shrink:0"></span>'
        "已在 SuperOPCHub 登记</a>"
    )


def public_profile(record: Dict[str, Any]) -> Dict[str, Any]:
    """公开资料页 `/p/<id>` 能看到的字段。

    ⚠️ **这个函数是一道门** —— 加字段之前先想清楚"该不该给外面看"。

    明确**不给**的：
      · `verify_token` —— 校验码，给了别人就能拿去冒充（虽然还得能改站才算数）
      · `_source`      —— 内部标记（主动登记 / 抓来的）
      · `created_at` / `updated_at` —— 内部时间戳，对访客没意义
    """
    return {
        "id": record.get("id"),
        "url": record.get("url"),
        "name": record.get("name") or "",
        "looking_for": record.get("looking_for") or "",
        "intents": normalize_intents(record.get("intents")),
        # ⭐ 从他站上读的邮箱 —— 回答"联系谁"
        "emails": record.get("emails") or [],
        "verified": bool(record.get("verified")),
        "verified_at": record.get("verified_at"),
    }


def upsert_registration(
    url: str, looking_for: str = "", intents: Any = None, owner_id: Optional[str] = None
) -> Dict[str, Any]:
    """提交登记（**还没验证**）。

    同一个网址重复提交 → 覆盖那一条，**并沿用原来的 id / token / 验证状态** ——
    免得他重填一次就把验证搞丢了，也免得池子里同一个站出现两次。

    ⚠️ 只跟「主动登记」的记录去重。抓来的那些不动 —— 他迟早会把它们清掉。
    """
    url = (url or "").strip()
    if not url:
        raise ValueError("网站 URL 必填")

    intents_clean = normalize_intents(intents)

    records = _load()
    key = url_key(url)
    for i, r in enumerate(records):
        if r.get("_source") == SOURCE_REGISTERED and url_key(r.get("url") or "") == key:
            if owner_id:
                if r.get("owner_id") and r["owner_id"] != owner_id:
                    raise ValueError("这个网站已经绑定到其他账号了")
                if not r.get("owner_id"):
                    # A legacy verification cannot be inherited by a new account.
                    r.update(verified=False, verified_at=None, verify_token=secrets.token_urlsafe(12))
                r["owner_id"] = owner_id
            r["url"] = url  # 存他这次填的那个写法
            r["looking_for"] = looking_for
            r["intents"] = intents_clean
            r["updated_at"] = _now()
            records[i] = r
            _save(records)
            return r

    rec = {
        "id": str(uuid.uuid4()),
        "url": url,
        "looking_for": looking_for,
        "owner_id": owner_id,
        # ── 意愿（第 3 层）──
        "intents": intents_clean,
        # ── 验证 ──
        "verified": False,
        "verify_token": secrets.token_urlsafe(12),
        "verified_at": None,
        "name": "",  # 验证时从站点的 <title> 读
        "created_at": _now(),
        "_source": SOURCE_REGISTERED,
    }
    records.append(rec)
    _save(records)
    return rec


def mark_verified(
    record_id: str, name: str = "", emails: Optional[List[str]] = None
) -> Optional[Dict[str, Any]]:
    """验证通过。顺手把他站上找到的邮箱存下来（回答「联系谁」）。

    ⭐ **邮箱是从他站上读的，不是他填的** ——
       验证通过 = 站是他的 = 站上写的邮箱就是他的。
       （他填的可能是假的：登记别人的站 + 填自己的联系方式。）
    """
    records = _load()
    for i, r in enumerate(records):
        if r.get("id") == record_id:
            r["verified"] = True
            r["verified_at"] = _now()
            if name:
                r["name"] = name
            if emails is not None:
                r["emails"] = emails
            records[i] = r
            _save(records)
            return r
    return None
