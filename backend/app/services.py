"""业务服务层：键版本、译稿状态机、预填、审核、发布快照。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import i18n_template as tpl
from . import term_services as tsvc
from .config import LANGUAGES, ST_APPROVED, ST_DRAFT, ST_EMPTY, ST_SUBMITTED
from .models import (
    EventLog,
    KeyRevision,
    MessageKey,
    Page,
    PrefillSuggestion,
    ReleaseBatch,
    ReleaseItem,
    ReviewRecord,
    Translation,
    User,
)


class ServiceError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def has_role(user: User, role: str) -> bool:
    return role in (user.role or "").split(",")


# ---------- 工具 ----------

def log_event(db: Session, actor: str, action: str, target: str = "", detail: str = "") -> None:
    db.add(EventLog(actor=actor, action=action, target=target, detail=detail))


def _canonical(raw: Any) -> str:
    try:
        return tpl.canonical_json(raw)
    except tpl.TemplateError as exc:
        raise ServiceError(422, str(exc)) from exc


def _loads(s: str | None) -> Any:
    return json.loads(s) if s else None


def _page_by_code(db: Session, page_code: str) -> Page:
    page = db.scalar(select(Page).where(Page.code == page_code))
    if not page:
        raise ServiceError(404, f"页面 {page_code} 不存在")
    return page


def serialize_key(k: MessageKey) -> dict[str, Any]:
    page = k.page
    return {
        "id": k.id,
        "key": k.key,
        "page_code": page.code,
        "page_name": page.name,
        "context_tag": k.context_tag,
        "description": k.description,
        "sample_data": json.loads(k.sample_data or "{}"),
        "source_template": _loads(k.revisions[-1].source_template) if k.revisions else None,
        "current_revision": k.current_revision,
        "is_deleted": k.is_deleted,
    }


def serialize_translation(db: Session, tr: Translation) -> dict[str, Any]:
    k = tr.message_key
    rev = db.scalar(
        select(KeyRevision).where(
            KeyRevision.key_id == k.id, KeyRevision.revision == tr.source_revision
        )
    )
    return {
        "id": tr.id,
        "key_id": k.id,
        "key": k.key,
        "page_code": k.page.code,
        "context_tag": k.context_tag,
        "language": tr.language,
        "target_template": _loads(tr.target_template) if tr.target_template else None,
        "status": tr.status,
        "source_revision": tr.source_revision,
        "current_revision": k.current_revision,
        "stale": tr.source_revision != k.current_revision,
        "suggested": tr.suggested,
        "last_translator": tr.last_translator,
        "last_reviewer": tr.last_reviewer,
        "source_template": _loads(rev.source_template) if rev else None,
        "sample_data": json.loads(k.sample_data or "{}"),
    }


# ---------- 键管理 ----------

def create_key(db: Session, actor: str, payload: dict[str, Any]) -> dict[str, Any]:
    key = (payload.get("key") or "").strip()
    if not key:
        raise ServiceError(422, "消息键不能为空")
    exists = db.scalar(select(MessageKey).where(MessageKey.key == key))
    if exists:
        raise ServiceError(409, f"消息键 {key} 已存在（id={exists.id}），键在项目内唯一，原文改字不换键")
    page = _page_by_code(db, payload["page_code"])
    context_tag = (payload.get("context_tag") or "").strip()
    if not context_tag:
        raise ServiceError(422, "语境标签不能为空")
    canonical = _canonical(payload["source_template"])

    mk = MessageKey(
        key=key,
        page_id=page.id,
        context_tag=context_tag,
        description=payload.get("description", ""),
        sample_data=json.dumps(payload.get("sample_data") or {}, ensure_ascii=False),
        current_revision=1,
    )
    db.add(mk)
    db.flush()
    db.add(
        KeyRevision(
            key_id=mk.id,
            revision=1,
            source_template=canonical,
            context_tag=context_tag,
            page_id=page.id,
            change_note="初始录入",
        )
    )
    for lang in LANGUAGES:
        db.add(Translation(key_id=mk.id, language=lang, status=ST_EMPTY, source_revision=1))
    log_event(db, actor, "key.create", key, f"page={page.code} context={context_tag}")
    db.commit()
    db.refresh(mk)
    return serialize_key(mk)


def update_key(db: Session, actor: str, key_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    mk = db.get(MessageKey, key_id)
    if not mk or mk.is_deleted:
        raise ServiceError(404, "消息键不存在或已删除")

    if payload.get("description") is not None:
        mk.description = payload["description"]
    if payload.get("sample_data") is not None:
        mk.sample_data = json.dumps(payload["sample_data"], ensure_ascii=False)

    new_context = payload.get("context_tag")
    new_page_code = payload.get("page_code")
    new_source_raw = payload.get("source_template")
    context_changed = new_context is not None and new_context != mk.context_tag
    page_changed = new_page_code is not None and new_page_code != mk.page.code
    source_changed = new_source_raw is not None

    if not (context_changed or page_changed or source_changed):
        log_event(db, actor, "key.update_meta", mk.key, "仅描述/示例数据变化，不产生新版本")
        db.commit()
        db.refresh(mk)
        return serialize_key(mk)

    new_page = _page_by_code(db, new_page_code) if page_changed else mk.page
    if context_changed and not new_context.strip():
        raise ServiceError(422, "语境标签不能为空")
    final_context = new_context.strip() if context_changed else mk.context_tag
    canonical = _canonical(new_source_raw) if source_changed else mk.revisions[-1].source_template

    new_rev = mk.current_revision + 1
    mk.current_revision = new_rev
    mk.context_tag = final_context
    mk.page_id = new_page.id
    db.add(
        KeyRevision(
            key_id=mk.id,
            revision=new_rev,
            source_template=canonical,
            context_tag=final_context,
            page_id=new_page.id,
            change_note="; ".join(
                bits
                for bits in (
                    "原文改字" if source_changed else "",
                    f"语境迁移->{final_context}" if context_changed else "",
                    f"页面迁移->{new_page.code}" if page_changed else "",
                )
                if bits
            ),
        )
    )

    reopened: list[str] = []
    for tr in mk.translations:
        # 保留译稿实际所依据的 source_revision：stale=基线版本≠当前版本，
        # 审核接口据此要求先按新原文更新，发布接口也只收录当前版本的已批译稿。
        if tr.status == ST_APPROVED:
            # 旧批准只对旧原文有效：重开审核，旧语言包快照不受影响。
            tr.status = ST_SUBMITTED
            reopened.append(f"{tr.language}:approved->submitted")
    # 术语用法标注绑定旧原文码点：源文一改，旧范围一律失配，停止沿旧位置核查并交产品重挂。
    drift_count = tsvc.mark_drift_on_source_change(db, mk.id, new_rev) if source_changed else 0
    log_event(
        db,
        actor,
        "key.revision",
        mk.key,
        f"revision={new_rev}; "
        + ("; ".join(reopened) if reopened else "无已审译稿，草稿标记过期")
        + (f"; 术语标注失配={drift_count}，待产品重挂" if drift_count else ""),
    )
    db.commit()
    db.refresh(mk)
    return serialize_key(mk)


def delete_key(db: Session, actor: str, key_id: int) -> dict[str, Any]:
    mk = db.get(MessageKey, key_id)
    if not mk or mk.is_deleted:
        raise ServiceError(404, "消息键不存在或已删除")
    mk.is_deleted = True
    # 软删除：译稿、KeyRevision、历史 ReleaseItem 全部保留，发布引用不断。
    log_event(db, actor, "key.delete", mk.key, "软删除，历史发布引用与审核流水保留")
    db.commit()
    return {"id": mk.id, "key": mk.key, "is_deleted": True}


def key_history(db: Session, key_id: int) -> dict[str, Any]:
    mk = db.get(MessageKey, key_id)
    if not mk:
        raise ServiceError(404, "消息键不存在")
    revisions = [
        {
            "revision": r.revision,
            "source_template": _loads(r.source_template),
            "context_tag": r.context_tag,
            "change_note": r.change_note,
            "created_at": r.created_at.isoformat(),
        }
        for r in sorted(mk.revisions, key=lambda r: r.revision)
    ]
    records = [
        {
            "action": r.action,
            "language": r.language,
            "source_revision": r.source_revision,
            "target_template": _loads(r.target_template),
            "reviewer": r.reviewer,
            "comment": r.comment,
            "created_at": r.created_at.isoformat(),
        }
        for r in db.scalars(
            select(ReviewRecord)
            .where(ReviewRecord.key_id == mk.id)
            .order_by(ReviewRecord.id.desc())
        )
    ]
    return {"key": mk.key, "revisions": revisions, "review_records": records}


# ---------- 译稿工作区 ----------

def list_translations(
    db: Session, language: str, status: str | None = None, page_code: str | None = None
) -> list[dict[str, Any]]:
    stmt = select(Translation).join(MessageKey).where(
        Translation.language == language, MessageKey.is_deleted == False  # noqa: E712
    )
    if status:
        stmt = stmt.where(Translation.status == status)
    if page_code:
        stmt = stmt.join(Page, Page.id == MessageKey.page_id).where(Page.code == page_code)
    out = [serialize_translation(db, tr) for tr in db.scalars(stmt.order_by(MessageKey.key))]
    return out


def _get_translation(db: Session, translation_id: int) -> Translation:
    tr = db.get(Translation, translation_id)
    if not tr or tr.message_key.is_deleted:
        raise ServiceError(404, "译稿不存在或其消息键已删除")
    return tr


def _current_source_canonical(db: Session, mk: MessageKey) -> str:
    rev = db.scalar(
        select(KeyRevision).where(
            KeyRevision.key_id == mk.id, KeyRevision.revision == mk.current_revision
        )
    )
    return rev.source_template


def save_draft(db: Session, actor: User, translation_id: int, target_raw: Any) -> dict[str, Any]:
    tr = _get_translation(db, translation_id)
    if not has_role(actor, "translator"):
        raise ServiceError(403, "只有译者账号可以编辑译稿（职责分离）")
    mk = tr.message_key
    source_canonical = _current_source_canonical(db, mk)
    try:
        tpl.validate_against_source(json.loads(source_canonical), target_raw)
        target_canonical = tpl.canonical_json(target_raw)
    except tpl.TemplateError as exc:
        # 结构错误由程序阻断，错义才留给审核人判断。
        raise ServiceError(422, f"译稿被阻断：{exc}") from exc

    tr.target_template = target_canonical
    tr.status = ST_DRAFT
    tr.source_revision = mk.current_revision
    tr.suggested = False  # 人工录入/改写后不再是建议
    tr.last_translator = actor.username
    log_event(
        db,
        actor.username,
        "translation.save_draft",
        mk.key,
        f"lang={tr.language} rev={mk.current_revision}",
    )
    db.commit()
    db.refresh(tr)
    return serialize_translation(db, tr)


def submit(db: Session, actor: User, translation_id: int) -> dict[str, Any]:
    tr = _get_translation(db, translation_id)
    if not has_role(actor, "translator"):
        raise ServiceError(403, "只有译者可以提交译稿")
    if not tr.target_template or tr.status not in (ST_DRAFT,):
        raise ServiceError(409, "只有草稿状态的译稿可以提交")
    mk = tr.message_key
    try:
        tpl.validate_against_source(
            json.loads(_current_source_canonical(db, mk)), json.loads(tr.target_template)
        )
    except tpl.TemplateError as exc:
        raise ServiceError(422, f"提交被阻断：{exc}") from exc
    tr.status = ST_SUBMITTED
    tr.source_revision = mk.current_revision
    log_event(db, actor.username, "translation.submit", mk.key, f"lang={tr.language}")
    db.commit()
    db.refresh(tr)
    return serialize_translation(db, tr)


def review(
    db: Session, actor: User, translation_id: int, approve: bool, comment: str
) -> dict[str, Any]:
    tr = _get_translation(db, translation_id)
    if not has_role(actor, "reviewer"):
        raise ServiceError(403, "只有审核人账号可以审核")
    if tr.status != ST_SUBMITTED:
        raise ServiceError(409, f"译稿当前状态为 {tr.status}，只有待审译稿可以审核")
    mk = tr.message_key
    if tr.source_revision != mk.current_revision:
        raise ServiceError(
            409,
            f"原文已变更到第 {mk.current_revision} 版，该译稿基于第 {tr.source_revision} 版，请退回译者按新原文更新",
        )
    if approve:
        # 审核人与译者不能是同一账号。
        if tr.last_translator and tr.last_translator == actor.username:
            raise ServiceError(
                409,
                f"职责分离冲突：审核人 {actor.username} 就是该译稿的最后译者，必须由另一位审核人批准",
            )
        try:
            tpl.validate_against_source(
                json.loads(_current_source_canonical(db, mk)), json.loads(tr.target_template)
            )
        except tpl.TemplateError as exc:
            raise ServiceError(422, f"批准被阻断：{exc}") from exc
        tr.status = ST_APPROVED
        tr.last_reviewer = actor.username
        action = "review.approve"
    else:
        tr.status = ST_DRAFT
        action = "review.reject"
    db.add(
        ReviewRecord(
            translation_id=tr.id,
            key_id=mk.id,
            language=tr.language,
            action="approved" if approve else "rejected",
            source_revision=tr.source_revision,
            target_template=tr.target_template,
            reviewer=actor.username,
            comment=comment,
        )
    )
    log_event(
        db,
        actor.username,
        action,
        mk.key,
        f"lang={tr.language} comment={comment!r} suggested={tr.suggested}",
    )
    db.commit()
    db.refresh(tr)
    return serialize_translation(db, tr)


# ---------- 预填 ----------

def prefill(db: Session, actor: User, language: str, strategy: str) -> dict[str, Any]:
    if language not in LANGUAGES:
        raise ServiceError(422, f"不支持的目标语言 {language}")
    if strategy not in ("cross_context", "context_bound"):
        raise ServiceError(422, "strategy 只能是 cross_context 或 context_bound")

    targets = [
        tr
        for tr in db.scalars(
            select(Translation)
            .join(MessageKey)
            .where(
                Translation.language == language,
                Translation.status == ST_EMPTY,
                MessageKey.is_deleted == False,  # noqa: E712
            )
            .order_by(MessageKey.key)
        )
    ]
    # 已审 donor 池：批准且针对其当前原文版本。
    donors = [
        tr
        for tr in db.scalars(
            select(Translation)
            .join(MessageKey)
            .where(
                Translation.language == language,
                Translation.status == ST_APPROVED,
                MessageKey.is_deleted == False,  # noqa: E712
            )
        )
        if tr.source_revision == tr.message_key.current_revision
    ]

    suggestions: list[dict[str, Any]] = []
    skipped = 0
    for target in targets:
        target_mk = target.message_key
        target_source = _current_source_canonical(db, target_mk)
        match = None
        for donor in donors:
            dmk = donor.message_key
            if dmk.id == target_mk.id:
                continue
            if _current_source_canonical(db, dmk) != target_source:
                continue
            if strategy == "context_bound" and dmk.context_tag != target_mk.context_tag:
                continue
            match = donor
            break
        if not match:
            skipped += 1
            continue
        target.target_template = match.target_template
        target.status = ST_DRAFT
        target.suggested = True
        target.source_revision = target_mk.current_revision
        # 建议不署名译者：它必须逐键人工审核，永不自动通过。
        target.last_translator = None
        db.add(
            PrefillSuggestion(
                target_key_id=target_mk.id,
                source_key_id=match.message_key.id,
                language=language,
                strategy=strategy,
                target_template=match.target_template,
            )
        )
        suggestions.append(
            {
                "target_key": target_mk.key,
                "donor_key": match.message_key.key,
                "context_tag": target_mk.context_tag,
                "target_template": _loads(match.target_template),
            }
        )

    log_event(
        db,
        actor.username,
        "prefill.run",
        strategy,
        f"lang={language} suggested={len(suggestions)} skipped={skipped}",
    )
    db.commit()
    return {
        "strategy": strategy,
        "suggested": len(suggestions),
        "skipped_already_filled": skipped,
        "suggestions": suggestions,
    }


def list_suggestions(db: Session, language: str) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(PrefillSuggestion)
        .where(PrefillSuggestion.language == language)
        .order_by(PrefillSuggestion.id)
    )
    out = []
    for r in rows:
        target = db.get(MessageKey, r.target_key_id)
        donor = db.get(MessageKey, r.source_key_id)
        out.append(
            {
                "target_key": target.key if target else f"id={r.target_key_id}",
                "donor_key": donor.key if donor else f"id={r.source_key_id}",
                "language": r.language,
                "strategy": r.strategy,
                "target_template": _loads(r.target_template),
                "applied": r.applied,
                "created_at": r.created_at.isoformat(),
            }
        )
    return out


# ---------- 发布 ----------

def create_release(db: Session, actor: User, language: str) -> dict[str, Any]:
    if language not in LANGUAGES:
        raise ServiceError(422, f"不支持的目标语言 {language}")
    # 术语就绪闸门：存在术语数据时，扫描与显式两条路线都必须真正就绪；
    # 有待确认候选/失配/未覆盖/违规，就不能让该批宣称术语检查完成（无报错≠已核实）。
    gate = tsvc.release_gate(db, language)
    if not gate["ready"]:
        scan_b = gate["scan"]["blockers"]
        expl_b = gate["explicit"]["blockers"]
        sample = (scan_b + expl_b)[:5]
        raise ServiceError(
            409,
            "术语检查尚未就绪，禁止发布："
            + "；".join(sample)
            + (f"……共 {len(scan_b) + len(expl_b)} 项待处理" if len(scan_b) + len(expl_b) > 5 else ""),
        )
    keys = list(
        db.scalars(
            select(MessageKey)
            .where(MessageKey.is_deleted == False)  # noqa: E712
            .order_by(MessageKey.key)
        )
    )
    import uuid

    batch_no = (
        "REL-"
        + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        + "-"
        + language
        + "-"
        + uuid.uuid4().hex[:6]
    )
    batch = ReleaseBatch(
        batch_no=batch_no, language=language, created_by=actor.username, total_keys=len(keys),
        term_manifest=json.dumps(tsvc.build_term_manifest(db), ensure_ascii=False),
    )
    db.add(batch)
    db.flush()

    translated = 0
    fallback = 0
    missing: list[dict[str, str]] = []
    for mk in keys:
        rev = db.scalar(
            select(KeyRevision).where(
                KeyRevision.key_id == mk.id, KeyRevision.revision == mk.current_revision
            )
        )
        tr = next((t for t in mk.translations if t.language == language), None)
        usable = (
            tr
            and tr.status == ST_APPROVED
            and tr.source_revision == mk.current_revision
            and tr.target_template
        )
        if usable:
            target_template = tr.target_template
            is_fallback = False
            reviewer = tr.last_reviewer
            translated += 1
        else:
            # 缺译（含未提交、未批准、源文变更后旧批准失效）固定回退当前原文，并明确标识。
            target_template = rev.source_template
            is_fallback = True
            reviewer = None
            fallback += 1
            reason = (
                "源文已变更，旧批准失效，需按新版本重审"
                if tr and tr.status == ST_APPROVED and tr.source_revision != mk.current_revision
                else f"无当前版本已批译文（状态={tr.status if tr else 'missing'}）"
            )
            missing.append({"key": mk.key, "reason": reason})
        db.add(
            ReleaseItem(
                batch_id=batch.id,
                key_id=mk.id,
                key=mk.key,
                page_code=mk.page.code,
                context_tag=rev.context_tag,
                source_revision=mk.current_revision,
                source_template=rev.source_template,
                target_template=target_template,
                is_fallback=is_fallback,
                reviewer=reviewer,
            )
        )

    batch.translated_count = translated
    batch.fallback_count = fallback
    log_event(
        db,
        actor.username,
        "release.create",
        batch_no,
        f"lang={language} total={len(keys)} approved={translated} fallback={fallback}",
    )
    db.commit()
    db.refresh(batch)
    payload = serialize_release(batch)
    payload["missing_keys"] = missing
    return payload


def serialize_release(batch: ReleaseBatch) -> dict[str, Any]:
    return {
        "id": batch.id,
        "batch_no": batch.batch_no,
        "language": batch.language,
        "total_keys": batch.total_keys,
        "translated_count": batch.translated_count,
        "fallback_count": batch.fallback_count,
        "created_by": batch.created_by,
        "created_at": batch.created_at.isoformat(),
        "term_manifest": json.loads(batch.term_manifest) if batch.term_manifest else [],
        "items": [
            {
                "key": it.key,
                "page_code": it.page_code,
                "context_tag": it.context_tag,
                "source_revision": it.source_revision,
                "source_template": _loads(it.source_template),
                "target_template": _loads(it.target_template),
                "is_fallback": it.is_fallback,
                "reviewer": it.reviewer,
            }
            for it in sorted(batch.items, key=lambda x: x.key)
        ],
    }


def list_releases(db: Session) -> list[dict[str, Any]]:
    batches = db.scalars(select(ReleaseBatch).order_by(ReleaseBatch.id.desc()))
    return [serialize_release(b) for b in batches]


def get_release(db: Session, batch_id: int) -> dict[str, Any]:
    batch = db.get(ReleaseBatch, batch_id)
    if not batch:
        raise ServiceError(404, "发布批次不存在")
    return serialize_release(batch)


def release_package(db: Session, batch_id: int) -> dict[str, Any]:
    payload = get_release(db, batch_id)
    return {
        "batch_no": payload["batch_no"],
        "language": payload["language"],
        "messages": {it["key"]: it["target_template"] for it in payload["items"]},
        "fallback_keys": [it["key"] for it in payload["items"] if it["is_fallback"]],
        # 发布包冻结当时术语规则版本；后续规则收窄不影响历史包。
        "term_manifest": payload.get("term_manifest", []),
    }


# ---------- 统计 ----------

def stats(db: Session, language: str) -> dict[str, Any]:
    rows = list_translations(db, language)
    by_status = {ST_EMPTY: 0, ST_DRAFT: 0, ST_SUBMITTED: 0, ST_APPROVED: 0}
    stale_total = 0
    suggested_open = 0
    for r in rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
        if r["stale"]:
            stale_total += 1
        if r["suggested"] and r["status"] != ST_APPROVED:
            suggested_open += 1
    return {
        "language": language,
        "total": len(rows),
        "by_status": by_status,
        "stale_count": stale_total,
        "open_suggestions": suggested_open,
    }
