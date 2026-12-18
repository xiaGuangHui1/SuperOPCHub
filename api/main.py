"""Super OPC Hub — AI 匹配后端服务

FastAPI 应用，提供两个核心接口：
  POST /api/chat    — 发送对话消息，获取 AI 回复 + 需求提取 + 匹配结果
  GET  /api/health  — 健康检查

使用方式：
  uvicorn main:app --reload --port 8000

对话流程（渐进式需求澄清，不设轮次上限）：
  1. 提取需求画像 → 2. 生成 AI 引导回复 → 3. 需求完整时触发匹配
  4. 用户可继续对话调整需求，自动重新匹配
"""

import os
import json
import queue
import threading
import time
import traceback
from services.evolve import lab
import logging
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from models.schemas import (
    ChatRequest,
    ChatResponse,
    ChatResponseV2,
    MatchResponse,
    OPCMatch,
    DemandProfileOut,
    EnhancedOPCMatch,
    BuildChatRequest,
    BuildChatResponse,
    SearchDemandRequest,
    SearchDemandResponse,
    SearchMatchRequest,
    SearchMatchResponse,
)
from services import extraction
from services.matching import match_opc_profiles
from services.site_builder import knowledge as build_knowledge
from services.site_builder import coach as build_coach
from services.search import demand as search_demand
from services.search import rank as search_rank
from services.search import prompts as search_prompts
from services.search import readsite
from services.search import agent as search_agent
from services.search.agent import PoolSearcher
from services.search.websearch import make_live_searcher
from services.local_search import query as local_search
from db.pg import fetch_opc_profiles, save_demand_profile, save_conversation_message
from db.records import fetch_records  # 旧链路（chat-v2）还在用
from db import records as records_db
from db import projects as projects_db
from db import users as users_db
from db.auth import get_current_user, get_optional_user
from config import config

logger = logging.getLogger("uvicorn")


# ═══════════════════════════════════════════════════════════════════
# 搜索用哪个池子 —— **「自测」和「上线」的分界线**
#
#   test（默认）  测试池：抓来的 + 登记的，都搜   ← 本地测算法用
#   prod          生产池：只搜 verified 的        ← **上线必须用这个**
#
# ⚠️ 抓来的那些人**本人不知道自己在池子里**（PIPL 上没有依据）。
#    **上线前必须设 `SEARCH_POOL=prod`。**
#
# ⚠️ 故意**默认 test**（本地友好），但配了两道保险，免得忘了改：
#    ① 用测试池时**每次启动打一条 warning**（进程内只打一次，不吵）
#    ② 搜索结果里带 `pool` 字段 —— **前端会显示一条"正在用测试池"的横幅**，
#       界面上看得见，比日志更难忽略
# ═══════════════════════════════════════════════════════════════════

SEARCH_POOL = os.getenv("SEARCH_POOL", "test")

_pool_warned = False


def _search_records() -> list:
    """按 `SEARCH_POOL` 取搜索用的记录。"""
    global _pool_warned

    if SEARCH_POOL == "prod":
        return records_db.fetch_verified()

    records = records_db.fetch_all()
    if not _pool_warned:
        _pool_warned = True
        scraped = sum(1 for r in records if r.get("_source") != records_db.SOURCE_REGISTERED)
        logger.warning(
            f"⚠️  搜索烧的是【测试池】—— 里面 {scraped} 条是抓来的（本人不知道自己在池子里）。"
            f" 上线前必须设 SEARCH_POOL=prod。"
        )
    return records

from contextlib import asynccontextmanager


@asynccontextmanager
async def _lifespan(_app):
    """启动 MCP 的 session manager。

    ⚠️ FastMCP 的 streamable HTTP 需要一个常驻的 task group；
       用 app.mount 挂进来时，子应用的 lifespan 不会自己跑，必须在这里带起来，
       否则每个 MCP 请求都会 500（Task group is not initialized）。
    """
    cm = None
    try:
        from services.mcp_server import mcp as _mcp

        cm = _mcp.session_manager.run()
        await cm.__aenter__()
    except Exception as _e:  # noqa: BLE001
        logger.warning("MCP session manager 未启动：%s", _e)
    try:
        yield
    finally:
        if cm is not None:
            await cm.__aexit__(None, None, None)


app = FastAPI(
    title="Super OPC Hub API",
    description="AI 驱动的需求提取与 OPC 精准匹配服务",
    version="0.2.0",
    lifespan=_lifespan,
)

# ── MCP：把「找人」暴露成 agent 可直接调用的工具（streamable HTTP，无状态）──
# 客户端配置：url = https://<域名>/mcp
# 装了 mcp 包才有；没装也不影响主站，只是这个入口不存在。
try:
    from services.mcp_server import streamable_app as _mcp_app

    app.mount("/mcp", _mcp_app)
    logger.info("MCP 已挂载：/mcp")
except Exception as _e:  # noqa: BLE001
    logger.warning("MCP 未启用：%s", _e)


def _user_confirmed_demand(messages: list) -> bool:
    """检测用户最后一条消息是否确认需求"""
    from models.schemas import ChatMessage
    if not messages:
        return False
    last = messages[-1]
    if last.role != "user":
        return False
    text = last.content.strip().lower()
    confirm_words = ["确认", "没问题", "可以", "行", "好", "ok", "是的", "对的", "开始", "匹配"]
    return any(w in text for w in confirm_words) and len(text) < 50

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok", "model": config.LLM_MODEL}


# ═══════════════════════════════════════════════════════════════════
# 账号系统（邮箱 + 密码，本地 JSON 存储，见 db/users.py）
#   POST /api/auth/register  注册
#   POST /api/auth/login     登录
#   GET  /api/auth/me        当前用户（Authorization: Bearer <token>）
#   POST /api/auth/logout    退出
# ═══════════════════════════════════════════════════════════════════


class AuthIn(BaseModel):
    email: str
    password: str


def _auth_user(authorization: str = Header(None)):
    """从 Authorization: Bearer <token> 取当前用户（没登录返回 None）。"""
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return users_db.get_session_user(parts[1])


@app.post("/api/auth/register")
def auth_register(req: AuthIn):
    email = users_db.normalize_email(req.email)
    if not users_db.is_valid_email(email):
        raise HTTPException(status_code=400, detail="邮箱格式不对")
    if len(req.password or "") < 6:
        raise HTTPException(status_code=400, detail="密码至少 6 位")
    try:
        user = users_db.create_user(email, req.password)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    token = users_db.create_session(user["id"])
    return {"token": token, "user": user}


@app.post("/api/auth/login")
def auth_login(req: AuthIn):
    user = users_db.authenticate(req.email, req.password)
    if not user:
        raise HTTPException(status_code=401, detail="邮箱或密码不对")
    token = users_db.create_session(user["id"])
    return {"token": token, "user": user}


@app.get("/api/auth/me")
def auth_me(authorization: str = Header(None)):
    user = _auth_user(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="未登录")
    return {"user": user}


@app.post("/api/auth/logout")
def auth_logout(authorization: str = Header(None)):
    if authorization:
        parts = authorization.split()
        if len(parts) == 2:
            users_db.delete_session(parts[1])
    return {"ok": True}


# ═══════════════════════════════════════════════════════════════════
# 登记 + 验证（/api/records/*）
#
# 「他人不在我们站上，怎么证明这个站是他的？」→ 让他挂一段代码，我们抓一次看。
# 字段设计见 `db/records.py` 的说明：**只收站上读不到的东西**。
#
# ⭐ 这一个动作顺带解决四件事：可信 / 防冒名 / 加权（外链）/ 撤下（删码即下线）。
# 本地自用，不挂 auth。
# ═══════════════════════════════════════════════════════════════════


class RegisterIn(BaseModel):
    """登记提交 —— **必填只有地址**。

    原来是 6 个（名称/角色/介绍/技能/GitHub），全是站上能读到的。
    现在只收他**站上没有**的东西：地址 +「你现在在想做什么」+ 愿意怎么被联系。

    `intents` = 他愿意以什么目的被联系（第 3 层的一种写法）：
        不传 / 空      → `["interest"]` 只接受非商业交流 —— **默认，最保守**
        含 business    → 也接受商业合作（⚠️ 以后要加工商资质核验，现在只记录他说的）
    """
    url: str
    looking_for: str = ""
    intents: list[str] = []


class VerifyIn(BaseModel):
    id: str


@app.post("/api/records")
def submit_record(record: RegisterIn, authorization: str = Header(None)):
    """提交登记（**还没验证**）。

    返回 `snippet` —— 那段要挂到他网站页脚的代码。
    挂上 → 部署 → 回来点验证，才算真的进池子。
    没登录不能认证；记录会绑定到当前账号（一个账号可以有多个网站）。
    """
    user = _auth_user(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录")
    try:
        rec = records_db.upsert_registration(
            record.url, record.looking_for, record.intents, owner_id=user["id"]
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    logger.info(
        f"[/api/records] 登记 url={rec['url']} intents={rec.get('intents')} "
        f"verified={rec['verified']}"
    )
    return {"record": rec, "snippet": records_db.badge_snippet(rec)}


@app.get("/api/me/records")
def my_records(authorization: str = Header(None)):
    """当前账号名下的所有认证记录（一个账号可以有多个网站）。"""
    user = _auth_user(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="未登录")
    recs = records_db.fetch_records_by_owner(user["id"])
    return {
        "records": [
            {"record": r, "snippet": records_db.badge_snippet(r)} for r in recs
        ]
    }


@app.post("/api/records/verify")
def verify_record(req: VerifyIn):
    """他挂好代码之后来点一下：我们抓他的站，看那段代码在不在。

    找到 → `verified=True`（进池子）。
    找不到 → **把原因说清楚**（没挂上？没部署？抓不到？），别只说"验证失败"。
    """
    rec = records_db.get_record(req.id)
    if rec is None:
        raise HTTPException(status_code=404, detail="没有这条登记")

    url = rec.get("url") or ""
    token = rec.get("verify_token") or ""

    ok, err = readsite.find_token(url, token)
    if not ok:
        raise HTTPException(status_code=422, detail=err)

    # 顺手把站名和**邮箱**读回来 ——
    #   站名：原来要他自己填，现在他不用填了
    #   邮箱：回答「联系谁」（⚠️ 从他站上读，不是他填的 —— 验证通过 = 站是他的）
    read = readsite.read_site(url)
    name = read.title if read.ok else ""
    emails = read.emails if read.ok else []

    updated = records_db.mark_verified(req.id, name, emails)
    logger.info(f"[/api/records/verify] ✅ {url} name={name!r} emails={emails}")
    return {"record": updated, "snippet": records_db.badge_snippet(updated or rec)}


@app.get("/api/records/{record_id}")
def get_my_record(record_id: str):
    """按 id 读一条登记 —— 「我的站」靠它刷新验证状态。

    顺带把 `snippet`（要挂的那段代码）一起给出去，
    免得前端自己拼 —— 那段代码的格式只该有一个出处。

    ⚠️ 没有登录，所以**谁拿到 id 谁就能读**。id 是 uuid4，猜不到；
       本地调试够用，**上线前要重新想**（比如换成更长的私有 token）。
    """
    rec = records_db.get_record(record_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="没有这条登记")
    return {**rec, "snippet": records_db.badge_snippet(rec)}


@app.get("/api/records")
def list_records():
    """列出池子里所有记录（调试用；**含抓来的**）"""
    return records_db.fetch_records()


@app.get("/api/search/local")
def search_local(
    q: str = "",
    industry: str = "",
    filing: str = "",
    agent: str = "",
    status: str = "",
    page: int = 1,
    size: int = 10,
):
    """自研本地搜索 —— 自己的索引，不依赖外部搜索 API。

    · 关键词召回：SQLite FTS5 + BM25（中文先用 jieba 切好）
    · 结构化过滤：industry / filing(个人|公司) / agent(有|无) / status
    · 返回：站点 + 原文片段（命中词用【】标出）+ 出处链接

    数据来自 seeds.json / records.json / data/text/（抓取后）。
    """
    result = local_search.search(
        q=q, industry=industry, filing=filing,
        has_agent=agent, status=status, page=page, size=size,
    )
    if page == 1 and not (industry or filing or agent or status):
        result["trace_id"] = lab.capture(q, "local", result.get("items", []), result.get("took_ms", 0))
    return result


MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10MB：需求文档够用，再大就该让人自己精简


@app.post("/api/upload")
async def upload_attachment(file: UploadFile = File(...)):
    """上传一份需求材料，抽成纯文本交回前端（塞进输入框）。

    为什么要在服务端抽：
      · 浏览器里读 PDF/Word 要么装库、要么不准；服务端一行代码的事
      · 原文件留档（data/uploads/），将来出问题能回看用户到底给了什么

    支持：txt / md / csv / json / pdf。图片和 docx 暂不支持，会明确告知。
    """
    import uuid
    from pathlib import Path

    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件超过 10MB，请精简后再传")

    name = (file.filename or "upload").strip()[:120]
    suffix = Path(name).suffix.lower()
    up_dir = Path(__file__).resolve().parent / "data" / "uploads"
    up_dir.mkdir(parents=True, exist_ok=True)
    saved = up_dir / f"{uuid.uuid4().hex[:8]}-{name}"
    saved.write_bytes(raw)

    text, note = "", ""
    try:
        if suffix in (".txt", ".md", ".csv", ".json", ".log"):
            text = raw.decode("utf-8", errors="ignore")
        elif suffix == ".pdf":
            try:
                import io

                from pypdf import PdfReader

                reader = PdfReader(io.BytesIO(raw))
                text = "\n".join((p.extract_text() or "") for p in reader.pages[:30])
            except Exception as e:
                note = f"PDF 解析失败：{type(e).__name__}"
        elif suffix in (".png", ".jpg", ".jpeg", ".webp"):
            note = "图片暂不支持自动识别，请把图里的关键文字打出来"
        elif suffix in (".doc", ".docx"):
            note = "Word 暂不支持，请另存为 PDF 或直接粘贴文字"
        else:
            note = f"不支持的文件类型 {suffix or '（无扩展名）'}"
    except Exception as e:
        note = f"读取失败：{type(e).__name__}"

    text = text.strip()[:8000]
    return {
        "ok": bool(text) or not note,
        "filename": name,
        "chars": len(text),
        "text": text,
        "note": note,
        "saved_as": str(saved.relative_to(Path(__file__).resolve().parent)),
    }


@app.get("/api/evolution/report")
def evolution_report():
    return lab.latest()


@app.get("/api/evolution/replay")
def evolution_replay():
    return lab.demo()


@app.post("/api/feedback")
def post_feedback(payload: dict):
    """用户对一条结果的反馈 —— 自进化的唯一输入源。

    body: {query, host, ok, wanted, reason, attribution, mode, results}
    新版校验搜索凭据，旧版仍写反馈文件。
    """
    if "trace_id" in payload:
        try:
            return lab.feedback(payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    from services.evolve import feedback as fb

    evt = fb.record(payload or {})
    logger.info(f"[/api/feedback] ok={evt['ok']} host={evt['host']} q={evt['query'][:30]!r}")
    return {"ok": True, "event": evt}


@app.get("/api/feedback/summary")
def feedback_summary():
    """反馈总览：好/坏比例、归因分布、已生效的规则数。"""
    from services.evolve import feedback as fb

    return fb.summary()


@app.get("/api/p/{record_id}")
def get_public_profile(record_id: str):
    """**公开**资料页的数据 —— 徽章点进来的 `/p/<id>` 用它。**不用登录。**

    ⚠️ 只给 `records_db.public_profile()` 里列的那些字段 ——
       校验码 `verify_token` 之类**在这一层被挡掉**，不会漏出去。
       （内部用的那条 `GET /api/records/{id}` 是会给 verify_token 的，
         因为它要给站主自己看"我该挂哪段代码"。两条路别搞混。）
    """
    rec = records_db.get_record(record_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="没有这个人")
    return records_db.public_profile(rec)


@app.get("/api/wall")
def get_wall():
    """网站墙 —— 轮播展示用。**只列已验证的**。

    ⚠️ **抓来的那些不能上墙** —— 他们不知道自己在池子里。
       能对外露的只有「自己登记 + 挂码验证过」的人。
       所以池子里 1551 条，墙上现在只有 1 个 —— **这是诚实的，不是 bug**。
    """
    return [records_db.public_profile(r) for r in records_db.fetch_verified()]


# ═══════════════════════════════════════════════════════════════════
# 同行（/api/projects/*）—— 项目墙
#
# 和「登记」是两件事，别混：
#   登记  = 关于【人】  这个站是谁的、他愿意被找到        → 单向：他被搜到
#   项目  = 关于【事】  在做什么、卡在哪、谁愿意一起       → 双向：一起做事
#
# ⭐ 「卡在哪」是最值钱的字段 —— 第 3 层，公网搜不到，而且它天然在邀请人。
# 详见 `db/projects.py` 的说明。本地自用，不挂 auth。
# ═══════════════════════════════════════════════════════════════════


class ProjectIn(BaseModel):
    """挂一个项目。

    `stuck`（卡在哪）**必填** —— 没有卡点的项目，别人不知道能帮上什么。
    """
    name: str
    what: str
    where: str = ""
    stuck: str
    join: str
    by: str = ""
    url: str = ""
    repo: str = ""


@app.get("/api/projects")
def list_projects():
    """所有项目，新的在前。"""
    return projects_db.fetch_projects()


@app.post("/api/projects")
def add_project(project: ProjectIn):
    """挂一个新项目。

    ⚠️ 现在**不验证归属** —— 谁都能发一条。本地调试够用；
       以后要复用「登记」那套挂码验证（把「这个站是我的」换成「这个项目是我的」）。
    """
    try:
        # 从他填的链接上读邮箱 —— 回答「怎么联系他」
        # ⚠️ 抓网页是 service 的事，db 层只负责存（不然分层就乱了）
        emails: list[str] = []
        if project.url:
            read = readsite.read_site(project.url)
            emails = read.emails if read.ok else []

        created = projects_db.create_project(project.model_dump(), emails)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    logger.info(f"[/api/projects] 新项目 {created['name']!r} by {created['by']!r} emails={emails}")
    return created


@app.post("/api/chat", response_model=ChatResponse)
def chat(request: ChatRequest, user_id: str | None = Depends(get_optional_user)):
    """
    核心对话接口。（需认证）

    渐进式需求澄清流程（不设轮次上限）：
    1. 调用 LLM 从对话中提取结构化需求画像
    2. 如果需求不完整，生成引导追问消息
    3. 如果需求完整，执行多维度 OPC 匹配
    4. 用户可继续对话调整需求，自动重新匹配
    5. 保存对话记录到数据库
    6. 返回 AI 回复 + 需求画像 + 匹配结果
    """
    session_id = request.session_id
    messages = request.messages

    try:
        # 统计用户发言轮次（提供给 LLM 作为上下文，不再作为强制收束条件）
        user_round = sum(1 for m in messages if m.role == "user")

        # 记录最后一条用户消息，便于排查
        last_user_msg = messages[-1].content if messages and messages[-1].role == "user" else "(空)"
        logger.info(f"[/api/chat] session={session_id} round={user_round} msg={last_user_msg[:80]}")

        # ── Step 1: 提取需求画像 ──────────────────────
        try:
            demand_profile = extraction.extract_demand_profile(messages, user_round)
        except Exception as e:
            raise RuntimeError(f"[Step1-LLM提取] {type(e).__name__}: {e}") from e
        demand_profile.session_id = session_id

        # 用代码兜底计算 is_complete，不依赖 LLM 是否正确设置
        demand_profile.is_complete = bool(demand_profile.project_type)
        logger.info(
            f"[/api/chat] 提取结果: project_type={demand_profile.project_type!r} "
            f"is_complete={demand_profile.is_complete} "
            f"industry={demand_profile.industry!r} "
            f"skills_required={demand_profile.skills_required} "
            f"llm_is_complete={bool(demand_profile.project_type)}"
        )

        # ── Step 2: 匹配（需求识别出来立刻匹配）─────
        matches: list[OPCMatch] = []
        is_matching_complete = False
        if demand_profile.is_complete:
            try:
                try:
                    opc_profiles = fetch_opc_profiles()
                except Exception as e:
                    raise RuntimeError(f"[Step2-获取OPC] {type(e).__name__}: {e}") from e
                logger.info(f"[/api/chat] 获取到 {len(opc_profiles)} 个 OPC 画像")
                try:
                    matches = match_opc_profiles(
                        demand_profile,
                        opc_profiles,
                        top_k=config.MATCH_TOP_K,
                        min_score=config.MATCH_MIN_SCORE,
                    )
                except Exception as e:
                    raise RuntimeError(f"[Step2-关键词匹配] {type(e).__name__}: {e}") from e
                is_matching_complete = True
                logger.info(
                    f"[/api/chat] 匹配结果: {len(matches)} 个匹配, "
                    f"top_scores={[m.match_rate for m in matches[:3]]}"
                )

                # 保存需求画像
                try:
                    save_demand_profile({
                        "session_id": session_id,
                        "user_id": user_id,
                        "project_type": demand_profile.project_type,
                        "project_scope": demand_profile.project_scope,
                        "budget_min": demand_profile.budget_min,
                        "budget_max": demand_profile.budget_max,
                        "timeline": demand_profile.timeline,
                        "skills_required": ",".join(demand_profile.skills_required),
                        "target_users": demand_profile.target_users,
                        "constraints": demand_profile.constraints,
                        "description": demand_profile.description,
                        "collaboration_mode": demand_profile.collaboration_mode,
                        "industry": demand_profile.industry,
                        "service_expectations": demand_profile.service_expectations,
                        "status": "active",
                    })
                except Exception:
                    pass
            except Exception as match_err:
                logger.error(f"[/api/chat] 匹配失败: {match_err}\n{traceback.format_exc()}")

        # ── Step 3: 生成 AI 回复（传入匹配结果）──────
        try:
            assistant_message = extraction.generate_assistant_message(
                messages, demand_profile, user_round, matches if is_matching_complete else None
            )
        except Exception as e:
            raise RuntimeError(f"[Step3-生成回复] {type(e).__name__}: {e}") from e
        logger.info(
            f"[/api/chat] AI 回复 (前80字): {assistant_message[:80]}..."
            if len(assistant_message) > 80
            else f"[/api/chat] AI 回复: {assistant_message}"
        )

        # ── Step 4: 保存对话记录 ──────────────────────
        try:
            if messages and messages[-1].role == "user":
                save_conversation_message({
                    "user_id": user_id,
                    "session_id": session_id,
                    "role": "user",
                    "content": messages[-1].content,
                })
            save_conversation_message({
                "user_id": user_id,
                "session_id": session_id,
                "role": "assistant",
                "content": assistant_message,
            })
        except Exception:
            pass

        return ChatResponse(
            session_id=session_id,
            assistant_message=assistant_message,
            demand_profile=demand_profile,
            matches=matches,
            is_matching_complete=is_matching_complete,
        )

    except Exception as e:
        tb = traceback.format_exc()
        logger.error(f"[/api/chat] 处理失败: {e}\n{tb}")

        # 提取可读的错误步骤信息给前端
        err_detail = str(e)
        return ChatResponse(
            session_id=session_id,
            assistant_message=(
                f"抱歉，处理您的请求时遇到了一些问题（{err_detail}），请稍后重试或换个方式描述您的需求。"
            ),
            demand_profile=DemandProfileOut(session_id=session_id),
            matches=[],
            is_matching_complete=False,
        )


@app.get("/api/debug-match")
def debug_match():
    """调试端点：检查 OPC 画像数量和匹配状态（无需认证）"""
    import traceback
    result = {"status": "ok", "opc_count": 0, "errors": []}

    try:
        from db.pg import fetch_opc_profiles
        opc_profiles = fetch_opc_profiles()
        result["opc_count"] = len(opc_profiles)
        if opc_profiles:
            result["sample"] = {
                "name": opc_profiles[0].get("name"),
                "role": opc_profiles[0].get("role"),
                "skills": (opc_profiles[0].get("skills") or "")[:80],
            }
    except Exception as e:
        result["status"] = "error"
        result["errors"].append(f"fetch_opc_profiles: {e}\n{traceback.format_exc()}")

    try:
        from services.matching import match_opc_profiles as keyword_match_debug
        from models.schemas import DemandProfileOut
        profile = DemandProfileOut(
            session_id="debug",
            project_type="AI客服",
            description="想用AI接住所有客户咨询",
            skills_required=["AI客服系统", "自然语言处理"],
            is_complete=True,
        )
        matches = keyword_match_debug(profile, opc_profiles, top_k=3)
        result["match_count"] = len(matches)
        result["top_match"] = {
            "name": matches[0].name,
            "role": matches[0].role,
            "score": matches[0].match_rate,
        } if matches else None
    except Exception as e:
        result["errors"].append(f"match_opc_profiles: {e}\n{traceback.format_exc()}")

    try:
        from config import config
        key_masked = (config.SUPABASE_SERVICE_KEY[:10] + "..." + config.SUPABASE_SERVICE_KEY[-4:]) if config.SUPABASE_SERVICE_KEY else "(empty)"
        result["config"] = {
            "SUPABASE_URL": config.SUPABASE_URL,
            "SUPABASE_KEY_masked": key_masked,
            "SUPABASE_KEY_len": len(config.SUPABASE_SERVICE_KEY),
            "MATCH_MIN_SCORE": config.MATCH_MIN_SCORE,
            "MATCH_TOP_K": config.MATCH_TOP_K,
        }
    except Exception as e:
        result["errors"].append(f"config: {e}")

    return result


@app.post("/api/match", response_model=MatchResponse)
def match(request: ChatRequest, user_id: str | None = Depends(get_optional_user)):
    """独立的匹配接口：基于已提取的需求进行匹配（需认证）"""
    demand_profile = extraction.extract_demand_profile(request.messages)
    demand_profile.session_id = request.session_id

    opc_profiles = fetch_opc_profiles()
    matches = match_opc_profiles(
        demand_profile,
        opc_profiles,
        top_k=config.MATCH_TOP_K,
        min_score=config.MATCH_MIN_SCORE,
    )

    return MatchResponse(
        session_id=request.session_id,
        demand_profile=demand_profile,
        matches=matches,
    )


@app.post("/api/chat-v2", response_model=ChatResponseV2)
def chat_v2(request: ChatRequest, user_id: str | None = Depends(get_optional_user)):
    """
    V2 对话接口 —— 单次 LLM 调用（提取需求+生成回复合并）。

    流程：
    1. 一次 LLM 调用同时提取需求画像 + 生成 AI 回复
    2. 需求完整时执行关键词匹配
    3. 匹配结果模板拼接到回复末尾
    4. 保存对话记录
    """
    session_id = request.session_id
    messages = request.messages

    try:
        user_round = sum(1 for m in messages if m.role == "user")
        last_user_msg = messages[-1].content if messages and messages[-1].role == "user" else "(空)"
        logger.info(f"[/api/chat-v2] session={session_id} round={user_round} msg={last_user_msg[:80]}")

        # ── Step 1: 一次调用提取需求 + 生成回复 ────────
        demand_profile, assistant_message = extraction.extract_and_reply(messages, user_round)
        demand_profile.session_id = session_id
        demand_profile.is_complete = bool(demand_profile.project_type)

        # ── Step 2: 关键词匹配 ────────────────────────
        opc_matches: list[OPCMatch] = []
        is_matching_complete = False
        if demand_profile.is_complete:
            try:
                # 优先检索登记池（网站主主动登记），空则回退 Supabase
                opc_profiles = fetch_records()
                if not opc_profiles:
                    try:
                        opc_profiles = fetch_opc_profiles()
                    except Exception:
                        opc_profiles = []
                logger.info(f"[/api/chat-v2] 获取到 {len(opc_profiles)} 个登记/OPC")
                opc_matches = match_opc_profiles(
                    demand_profile, opc_profiles,
                    top_k=config.MATCH_TOP_K,
                    min_score=config.MATCH_MIN_SCORE,
                )
                is_matching_complete = len(opc_matches) > 0
            except Exception as e:
                logger.error(f"[/api/chat-v2] 匹配失败: {e}")

        # ── Step 3: 模板拼装匹配结果 ─────────────────
        if is_matching_complete and opc_matches:
            match_lines = []
            for m in opc_matches[:5]:
                match_lines.append(f"- {m.name}（{m.role}）匹配度 {m.match_rate}%")
            match_text = "\n\n为你匹配到以下 OPC：\n" + "\n".join(match_lines)
            assistant_message += match_text

        # ── Step 4: 保存对话记录 ─────────────────────
        try:
            if messages and messages[-1].role == "user":
                save_conversation_message({
                    "user_id": user_id, "session_id": session_id,
                    "role": "user", "content": messages[-1].content,
                })
            save_conversation_message({
                "user_id": user_id, "session_id": session_id,
                "role": "assistant", "content": assistant_message,
            })
        except Exception:
            pass

        # 转换为 V2 格式
        v2_matches = [
            EnhancedOPCMatch(
                opc_id=m.id, name=m.name, avatar_url=m.avatar_url,
                role=m.role, description=m.description, skills=m.skills,
                match_score=m.match_rate, match_reasons=m.match_reasons,
                is_available=m.is_available,
            )
            for m in opc_matches
        ]

        return ChatResponseV2(
            session_id=session_id,
            assistant_message=assistant_message,
            demand_profile=None,
            matches=v2_matches,
            is_matching_complete=is_matching_complete,
        )

    except Exception as e:
        logger.error(f"[/api/chat-v2] 处理失败: {e}\n{traceback.format_exc()}")
        return ChatResponseV2(
            session_id=session_id,
            assistant_message=f"抱歉，处理请求时遇到问题，请稍后重试。",
            is_matching_complete=False,
        )


# ═══════════════════════════════════════════════════════════════════
# 建站陪跑（/api/build/*）
#
# 把「建站」skill 的步骤知识搬到 web 端。知识是复制件，源头不动。
# 本地自用，故**不挂 auth**（也免去无谓触发 Supabase）。
# ═══════════════════════════════════════════════════════════════════


@app.get("/api/build/steps")
def get_build_steps():
    """返回完整的步骤知识文档 {_meta, steps}（前端只读渲染）。"""
    try:
        return build_knowledge.load_steps_document()
    except Exception as e:
        logger.error(f"[/api/build/steps] 加载失败: {e}")
        raise HTTPException(status_code=500, detail=f"步骤知识加载失败：{e}") from e


@app.post("/api/build/chat", response_model=BuildChatResponse)
def build_chat(request: BuildChatRequest):
    """建站陪跑：针对「当前这一步」的答疑。

    注意：这里**故意不学 /api/chat-v2 把异常塞进 200**——失败就返回非 2xx，
    好让前端能区分"AI 答了"和"AI 挂了"。
    """
    step = build_knowledge.get_step(request.step_id)
    if step is None:
        raise HTTPException(status_code=404, detail=f"未知的 step_id：{request.step_id}")

    if not request.messages or request.messages[-1].role != "user":
        raise HTTPException(status_code=400, detail="messages 不能为空，且最后一条必须是 user")

    try:
        reply = build_coach.reply_for_step(step, request.messages)
    except Exception as e:
        logger.error(f"[/api/build/chat] step={request.step_id} {type(e).__name__}: {e}")
        raise HTTPException(status_code=502, detail=f"AI 服务调用失败：{e}") from e

    return BuildChatResponse(
        session_id=request.session_id,
        step_id=request.step_id,
        assistant_message=reply,
    )


# ═══════════════════════════════════════════════════════════════════
# 搜索链（/api/search/*）
#
# 「一个输入框 → 需求卡 → 用户确认 → 搜池子 → 结果卡（带出口）」
# 设计稿：~/私人/思考/项目/SuperOPCHub-搜索设计-v1.md
#
# 和 /api/chat-v2 的区别：
#   - 不分轮澄清，**一次输入出一张卡**
#   - **卡要用户确认**（确认是合规分界线，也是体验的分水岭）
#   - 匹配是 LLM 精排，不是关键词打分（后者实测是坏的）
#
# 错误处理学 /api/build/*（失败返回非 2xx），**不学 /api/chat-v2 把异常塞进 200**。
# 本地自用，故不挂 auth。
# ═══════════════════════════════════════════════════════════════════


def _fallback_demand_card(text: str):
    """演示兜底：模型不可用时不报错，用规则从原话里抽一张粗略的需求卡。

    ⚠️ 这是降级路径——只保证演示流程能走下去，不做语义理解。
    """
    import re

    from models.schemas import DemandCardOut

    t = text.strip()
    parts = [p for p in re.split(r"[，。！？、,.!?；;：:\s]+", t) if len(p) >= 2]
    keywords = parts[:5] or [t[:8]]
    return DemandCardOut(
        target=t[:40],
        keywords=keywords,
        must=[],
        prefer=[],
        exclude=[],
        verify=[],
        ask=["预算大概多少？", "希望什么时候要？"],
        search_hints=keywords[:3],
        evidence_from_text=t,
        evidence_from_site=None,
    )


@app.post("/api/search/demand", response_model=SearchDemandResponse)
def create_search_demand(request: SearchDemandRequest, authorization: str = Header(None)):
    """一句话 → 需求卡。

    ⚠️ **这一步不落库** —— 用户确认之前，什么都不存。
       确认之后才会带着这张卡去搜，那时也仍然不存"来搜的人"。
    """
    if not request.text or not request.text.strip():
        raise HTTPException(status_code=400, detail="text 不能为空")

    if request.sites:
        from services.search.requester import contextual_card

        user = _auth_user(authorization)
        if not user:
            raise HTTPException(status_code=401, detail="请重新登录后选择认证网站")
        return SearchDemandResponse(card=contextual_card(request, user["id"]))

    try:
        card = search_demand.make_demand_card(request.text)
    except Exception as e:
        logger.error(
            f"[/api/search/demand] {type(e).__name__}: {e}｜已降级为规则抽取（演示兜底）"
        )
        card = _fallback_demand_card(request.text)

    logger.info(f"[/api/search/demand] target={card.target!r} keywords={card.keywords}")
    return SearchDemandResponse(card=card)


@app.post("/api/search/match", response_model=SearchMatchResponse)
def run_search_match(request: SearchMatchRequest):
    """用户**确认过**的需求卡 → 候选卡（只给事实，不给分数）。

    注意入参是 `card` 而不是 `text` —— 这本身就是"用户确认"这个动作的技术体现：
    前端把用户改过的卡传回来，后端不做二次解读。

    ⚠️ 池子由 `SEARCH_POOL` 决定：
       prod → 只搜 `fetch_verified()`（验证过的、愿意被找到的人）
       test → 全搜（含抓来的）—— **只在本地测算法用，不能对外**
    """
    records = _search_records()

    try:
        candidates, note = search_rank.rank_candidates(request.card, records)
    except Exception as e:
        logger.error(f"[/api/search/match] {type(e).__name__}: {e}")
        raise HTTPException(status_code=502, detail=f"AI 服务调用失败：{e}") from e

    logger.info(
        f"[/api/search/match] 池子={len(records)} 命中={len(candidates)} "
        f"target={request.card.target!r}"
    )
    return SearchMatchResponse(
        candidates=candidates,
        note=note,
        notice=search_prompts.NO_EVALUATION_NOTICE,
        pool=SEARCH_POOL,
    )




@app.post("/api/search/agent", response_model=SearchMatchResponse)
def run_search_agent(request: SearchMatchRequest):
    """需求卡 → **Agent 自己决定搜什么、读哪个、什么时候停** → 候选卡。

    和 `/api/search/match` 的区别：
      - match：池子全量塞给模型，一次精排（池子一大就塞不进去）
      - agent：先召回、再读站、再判断，**模型决定"看什么"**

    搜索源优先级：
      1. 配了搜索 API key → 全网搜
      2. 没配 → 退回池内召回（本地可用、不花钱）
    """
    card = request.card

    source = "pool"
    try:
        searcher = make_live_searcher()
        source = "web"
    except Exception as e:
        logger.info(f"[/api/search/agent] 没配搜索 key（{e}），退回池内召回")
        searcher = PoolSearcher(_search_records())

    try:
        hits, trace = search_agent.run(card, searcher)
    except search_agent.AgentUnavailable as e:
        # ⚠️ 这是「我们挂了」，不是「全网没人」—— 必须分开说，否则用户会误判
        logger.error(f"[/api/search/agent] 检索不可用：{type(e).__name__}")
        raise HTTPException(
            status_code=503,
            detail="AI 服务暂时不可用（模型或搜索额度/鉴权异常）。这不是「没找到人」，请稍后重试。",
        ) from e
    except Exception as e:
        logger.error(f"[/api/search/agent] {type(e).__name__}")
        raise HTTPException(status_code=502, detail="检索服务暂时不可用，请稍后重试。") from e

    if not hits:
        logger.info(f"[/api/search/agent] 没有命中 target={card.target!r} source={source}")
        return SearchMatchResponse(
            candidates=[],
            note="这次没有找到符合的人。换个说法，或者把要求放宽一点再试。",
            notice=search_prompts.NO_EVALUATION_NOTICE,
            pool=SEARCH_POOL,
            trace=trace,
            source=source,
        )

    try:
        candidates, note = search_rank.rank_candidates(card, hits[:20])
    except Exception as e:
        logger.error(f"[/api/search/agent] 精排失败 {type(e).__name__}")
        raise HTTPException(status_code=502, detail="检索服务暂时不可用，请稍后重试。") from e

    logger.info(
        f"[/api/search/agent] source={source} 命中={len(hits)} 候选={len(candidates)} "
        f"target={card.target!r}"
    )
    return SearchMatchResponse(
        candidates=candidates,
        note=note,
        notice=search_prompts.NO_EVALUATION_NOTICE,
        pool=SEARCH_POOL,
        trace=trace,
        source=source,
    )


@app.post("/api/search/agent/stream")
def run_search_agent_stream(request: SearchMatchRequest):
    """同 `/api/search/agent`，但把每一步**实时推给前端**（SSE）。

    为什么要它：Agent 一次要跑 20~30 秒，前端如果只是转圈，用户不知道它在干什么。
    这里每做一步就推一行，前端在对话框里实时显示「正在搜… / 正在读…」。

    事件（每行 `data: <json>`）：
      {"type": "step",   "text": "第 1 步：[搜索] 后端 独立开发者 → 5 条"}
      {"type": "result", "data": {…SearchMatchResponse…}}
      {"type": "error",  "message": "…"}
    """
    card = request.card

    def events():
        q: "queue.Queue[dict | None]" = queue.Queue()

        def emit(e: dict) -> None:
            q.put(e)

        def work() -> None:
            started = time.monotonic()
            try:
                source = "pool"
                try:
                    searcher = make_live_searcher()
                    source = "web"
                except Exception as e:
                    logger.info(f"[/api/search/agent/stream] 退回池内召回（{e}）")
                    searcher = PoolSearcher(_search_records())

                hits, trace = search_agent.run(card, searcher, on_event=emit)

                if not hits:
                    resp = SearchMatchResponse(
                        candidates=[],
                        note="这次没有找到符合的人。换个说法，或者把要求放宽一点再试。",
                        notice=search_prompts.NO_EVALUATION_NOTICE,
                        pool=SEARCH_POOL,
                        trace=trace,
                        source=source,
                    )
                else:
                    candidates, note = search_rank.rank_candidates(card, hits[:20])
                    resp = SearchMatchResponse(
                        candidates=candidates,
                        note=note,
                        notice=search_prompts.NO_EVALUATION_NOTICE,
                        pool=SEARCH_POOL,
                        trace=trace,
                        source=source,
                    )
                data = resp.model_dump()
                data["trace_id"] = lab.capture(
                    card.target, source, data["candidates"], int((time.monotonic() - started) * 1000), len(trace)
                )
                if source in ("web", "pool"):
                    try:
                        from services.evolve.discovery import observe
                        observe(data["trace_id"], card.target, data["candidates"])
                    except Exception:
                        logger.warning("discovery observation skipped")
                q.put({"type": "result", "data": data})
            except search_agent.AgentUnavailable as e:
                lab.capture(card.target, source, [], int((time.monotonic() - started) * 1000), failed=True)
                logger.error(f"[/api/search/agent/stream] 检索不可用：{type(e).__name__}")
                q.put({
                    "type": "error",
                    "message": "AI 服务暂时不可用（模型或搜索额度/鉴权异常）。这不是「没找到人」，请稍后重试。",
                })
            except Exception as e:
                lab.capture(card.target, source, [], int((time.monotonic() - started) * 1000), failed=True)
                logger.error(f"[/api/search/agent/stream] {type(e).__name__}")
                q.put({"type": "error", "message": "检索服务暂时不可用，请稍后重试。"})
            finally:
                q.put(None)

        threading.Thread(target=work, daemon=True).start()
        while True:
            try:
                item = q.get(timeout=10)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if item is None:
                break
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
