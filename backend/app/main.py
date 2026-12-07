"""FastAPI 入口：产品键编辑、译者工作区、审核、预填、发布、样例渲染、审计日志。"""

from __future__ import annotations

import json
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import i18n_template as tpl
from . import services as svc
from . import term_services as tsvc
from .config import LANGUAGES, PREFILL_STRATEGIES
from .database import Base, engine, get_db
from .deps import SESSIONS, get_current_user
from .models import EventLog, MessageKey, ReleaseBatch, ReleaseItem, User
from .schemas import (
    KeyCreateIn,
    KeyUpdateIn,
    LoginIn,
    PrefillIn,
    ReleaseCreateIn,
    RenderIn,
    ReviewIn,
    TranslationIn,
)
from .term_api import router as term_router

app = FastAPI(title="产品本地化译审平台 API", version="1.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    Base.metadata.create_all(engine)


@app.exception_handler(svc.ServiceError)
def _service_error_handler(_request, exc: svc.ServiceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.exception_handler(tsvc.TermError)
def _term_error_handler(_request, exc: tsvc.TermError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


def current_user(username: str | None = None) -> User:
    """通过 X-Username 识别当前登录用户（前端登录后保存）。"""
    if not username:
        raise HTTPException(401, "未登录")
    user = SESSIONS.get(username)
    if not user:
        raise HTTPException(401, "会话已失效，请重新登录")
    return user


app.include_router(term_router)


# ---------- 认证与常量 ----------

@app.post("/api/auth/login")
def login(payload: LoginIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    user = db.scalar(select(User).where(User.username == payload.username, User.is_active == True))  # noqa: E712
    if not user or user.password != payload.password:
        raise HTTPException(401, "账号或密码错误")
    SESSIONS[user.username] = user
    return {
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "roles": user.role.split(","),
    }


@app.post("/api/auth/logout")
def logout(x_username: str | None = Header(default=None)) -> dict[str, str]:
    if x_username:
        SESSIONS.pop(x_username, None)
    return {"status": "ok"}


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    return {
        "languages": [{"code": c, "name": n} for c, n in LANGUAGES.items()],
        "prefill_strategies": [{"code": c, "name": n} for c, n in PREFILL_STRATEGIES.items()],
        "statuses": {
            "empty": "空（未翻译）",
            "draft": "草稿/建议（待处理）",
            "submitted": "待审核",
            "approved": "已批准",
        },
    }


# ---------- 产品键管理 ----------

@app.get("/api/keys")
def list_keys(
    page_code: str | None = None,
    include_deleted: bool = False,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    stmt = select(MessageKey).order_by(MessageKey.key)
    if not include_deleted:
        stmt = stmt.where(MessageKey.is_deleted == False)  # noqa: E712
    if page_code:
        from .models import Page

        page = db.scalar(select(Page).where(Page.code == page_code))
        if page:
            stmt = stmt.where(MessageKey.page_id == page.id)
    return [svc.serialize_key(k) for k in db.scalars(stmt)]


@app.post("/api/keys", status_code=201)
def create_key(
    payload: KeyCreateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if "pm" not in user.role.split(","):
        raise HTTPException(403, "只有产品经理（pm）可以录入消息键")
    return svc.create_key(db, user.username, payload.model_dump())


@app.patch("/api/keys/{key_id}")
def update_key(
    key_id: int,
    payload: KeyUpdateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if "pm" not in user.role.split(","):
        raise HTTPException(403, "只有产品经理（pm）可以修改消息键")
    data = {k: v for k, v in payload.model_dump().items() if v is not None}
    return svc.update_key(db, user.username, key_id, data)


@app.delete("/api/keys/{key_id}")
def delete_key(
    key_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if "pm" not in user.role.split(","):
        raise HTTPException(403, "只有产品经理（pm）可以删除消息键")
    return svc.delete_key(db, user.username, key_id)


@app.get("/api/keys/{key_id}/history")
def key_history(
    key_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return svc.key_history(db, key_id)


# ---------- 模板校验 / 渲染 ----------

@app.post("/api/templates/validate")
def validate_template(
    payload: RenderIn, _user: User = Depends(get_current_user)
) -> dict[str, Any]:
    try:
        parsed = tpl.parse_template(payload.template)
        if parsed["type"] == "plain":
            ph = parsed["placeholders"]
        else:
            ph = {
                b: parsed["branches"][b]["placeholders"] for b in ("one", "other")
            }
            ph["__countVar__"] = parsed["count_var"]
        return {"valid": True, "type": parsed["type"], "placeholders": ph}
    except tpl.TemplateError as exc:
        return JSONResponse(status_code=422, content={"valid": False, "detail": str(exc)})


@app.post("/api/templates/render")
def render_template(
    payload: RenderIn, _user: User = Depends(get_current_user)
) -> dict[str, Any]:
    try:
        text = tpl.render(payload.template, payload.variables)
        return {"text": text, "html_escaped": text.replace("<", "&lt;").replace(">", "&gt;")}
    except (tpl.TemplateError, tpl.RenderError) as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})


# ---------- 译者工作区 ----------

@app.get("/api/translations")
def translations(
    language: str,
    status: str | None = None,
    page_code: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return svc.list_translations(db, language, status, page_code)


@app.get("/api/stats")
def stats(
    language: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return svc.stats(db, language)


@app.put("/api/translations/{translation_id}/draft")
def save_draft(
    translation_id: int,
    payload: TranslationIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return svc.save_draft(db, user, translation_id, payload.target_template)


@app.post("/api/translations/{translation_id}/submit")
def submit(
    translation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return svc.submit(db, user, translation_id)


@app.post("/api/translations/{translation_id}/review")
def review(
    translation_id: int,
    payload: ReviewIn,
    approve: bool,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return svc.review(db, user, translation_id, approve, payload.comment)


@app.post("/api/prefill")
def prefill(
    payload: PrefillIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if not svc.has_role(user, "translator"):
        raise HTTPException(403, "预填由译者在工作区触发")
    return svc.prefill(db, user, payload.language, payload.strategy)


@app.get("/api/suggestions")
def suggestions(
    language: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return svc.list_suggestions(db, language)


# ---------- 发布 ----------

@app.post("/api/releases", status_code=201)
def create_release(
    payload: ReleaseCreateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if "pm" not in user.role.split(","):
        raise HTTPException(403, "发布由产品经理（pm）执行")
    return svc.create_release(db, user, payload.language)


@app.get("/api/releases")
def list_releases(
    db: Session = Depends(get_db), _user: User = Depends(get_current_user)
) -> list[dict[str, Any]]:
    return svc.list_releases(db)


@app.get("/api/releases/{batch_id}")
def get_release(
    batch_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return svc.get_release(db, batch_id)


@app.get("/api/releases/{batch_id}/package")
def release_package(
    batch_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return svc.release_package(db, batch_id)


# ---------- 样例页面：实际加载所选批次 ----------

@app.get("/api/sample-pages/{page_code}")
def sample_page(
    page_code: str,
    batch_id: int,
    variables: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """从指定发布批次取该页全部键并按变量渲染，模拟产品页面真实加载语言包。"""
    batch = db.get(ReleaseBatch, batch_id)
    if not batch:
        raise HTTPException(404, "发布批次不存在")
    try:
        vars_dict = json.loads(variables) if variables else {}
    except json.JSONDecodeError:
        raise HTTPException(422, "variables 必须是 JSON 对象字符串")

    items = db.scalars(
        select(ReleaseItem).where(
            ReleaseItem.batch_id == batch_id, ReleaseItem.page_code == page_code
        )
    )
    rendered: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for it in sorted(items, key=lambda x: x.key):
        row: dict[str, Any] = {
            "key": it.key,
            "context_tag": it.context_tag,
            "is_fallback": it.is_fallback,
            "source_revision": it.source_revision,
            "raw_template": json.loads(it.target_template),
        }
        try:
            row["text"] = tpl.render(json.loads(it.target_template), vars_dict)
        except tpl.RenderError as exc:
            row["text"] = None
            row["error"] = str(exc)
            errors.append({"key": it.key, "error": str(exc)})
        rendered.append(row)
    return {
        "page_code": page_code,
        "batch_no": batch.batch_no,
        "language": batch.language,
        "variables": vars_dict,
        "items": rendered,
        "errors": errors,
    }


# ---------- 审计日志 ----------

@app.get("/api/events")
def events(
    limit: int = 100,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(EventLog).order_by(EventLog.id.desc()).limit(limit))
    return [
        {
            "id": r.id,
            "actor": r.actor,
            "action": r.action,
            "target": r.target,
            "detail": r.detail,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
