"""概念术语治理服务层。

核心原则（题目强制）：
1. 词形相同不是语义相同的证据：Port 网络义=端口、旅游义=港口，分属两个稳定概念；
   检查只落在“消息键内具体一处原文用法 + 对应译稿片段”，绝不全局替换已审译文。
2. 两条命中组织路线：
   - scan 扫描：程序扫描登记词形，新出现都生成待确认候选交产品/译者确认概念，
     找得全但同形普通词会产生无关提醒；
   - explicit 显式：产品先在原文稳定码点范围标注概念，检查只看已核语义用法，
     提醒精确，但原文新增/改动后必须补标，并公开哪些消息尚未完成覆盖。
3. 程序没报错 ≠ 全部用法已核实：就绪判定同时要求“无违规命中”和“无待确认/失配/未覆盖”。
4. 规则经负责人批准冻结成只读版本快照；发布批次保当时版本，收窄可用译法只生成逐项
   再确认候选，不静默全局换字；例外逐键+逐语言+逐概念批准，不能一条解释解除全库禁用。
"""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import i18n_template as tpl
from .config import LANGUAGES
from .models import (
    EventLog,
    KeyRevision,
    MessageKey,
    Page,
    TermCheckFinding,
    TermCheckRun,
    TermConcept,
    TermException,
    TermForm,
    TermLanguageRule,
    TermOccurrence,
    TermRuleVersion,
    TermTargetSegment,
    Translation,
    User,
)

OCC_PENDING = "pending_candidate"
OCC_ACTIVE = "active"
OCC_REJECTED = "rejected"
OCC_BROKEN = "broken"
SEG_PENDING = "pending"
SEG_CONFIRMED = "confirmed"

_ROUTE_SCAN = "scan"
_ROUTE_EXPLICIT = "explicit"


class TermError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def has_role(user: User, role: str) -> bool:
    return role in (user.role or "").split(",")


def _log(db: Session, actor: str, action: str, target: str = "", detail: str = "") -> None:
    db.add(EventLog(actor=actor, action=action, target=target, detail=detail))


def _loads(s: str | None, default: Any = None) -> Any:
    if not s:
        return [] if default is None else default
    return json.loads(s)


# ---------- 原文/译文文本与码点工具 ----------

def template_branch_texts(raw: Any) -> dict[str, str]:
    """把模板拆成 {branch: 纯文本}。普通消息为 text，复数为 one/other。"""
    parsed = tpl.parse_template(raw)
    if parsed["type"] == "plain":
        return {"text": parsed["text"]}
    return {b: parsed["branches"][b]["text"] for b in ("one", "other")}


def _current_source_raw(db: Session, mk: MessageKey) -> Any:
    rev = db.scalar(
        select(KeyRevision).where(
            KeyRevision.key_id == mk.id, KeyRevision.revision == mk.current_revision
        )
    )
    return json.loads(rev.source_template)


def _word_spans(text: str, word: str) -> list[tuple[int, int]]:
    """整词、大小写不敏感匹配，返回 Python 码点半开区间 [start,end)。"""
    spans: list[tuple[int, int]] = []
    pattern = re.compile(r"(?<!\w)" + re.escape(word) + r"(?!\w)", re.IGNORECASE)
    for m in pattern.finditer(text):
        spans.append((m.start(), m.end()))
    return spans


def _exact_spans(text: str, sub: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    while True:
        idx = text.find(sub, start)
        if idx == -1:
            break
        spans.append((idx, idx + len(sub)))
        start = idx + len(sub)
    return spans


def find_form_spans(text: str, form: TermForm) -> list[tuple[int, int]]:
    if form.match_type == "exact":
        return _exact_spans(text, form.form)
    return _word_spans(text, form.form)


def _all_registered_forms(db: Session) -> list[tuple[TermForm, TermConcept]]:
    rows: list[tuple[TermForm, TermConcept]] = []
    concepts = db.scalars(select(TermConcept).where(TermConcept.status != "archived"))
    for concept in concepts:
        for form in concept.forms:
            rows.append((form, concept))
    return rows


# ---------- 概念管理 ----------

def _next_concept_no(db: Session) -> str:
    count = len(db.scalars(select(TermConcept)).all())
    return f"CONC-{count + 1:04d}"


def serialize_concept(db: Session, c: TermConcept) -> dict[str, Any]:
    return {
        "id": c.id,
        "concept_no": c.concept_no,
        "name": c.name,
        "explanation": c.explanation,
        "scope_pages": _loads(c.scope_pages, []),
        "status": c.status,
        "current_version": c.current_version,
        "approved_by": c.approved_by,
        "created_by": c.created_by,
        "forms": [
            {"id": f.id, "form": f.form, "match_type": f.match_type, "note": f.note}
            for f in sorted(c.forms, key=lambda x: x.id)
        ],
        "rules": [
            {
                "id": r.id,
                "language": r.language,
                "allowed_terms": _loads(r.allowed_terms, []),
                "forbidden_terms": _loads(r.forbidden_terms, []),
                "note": r.note,
            }
            for r in sorted(c.rules, key=lambda x: x.language)
        ],
        "versions": [
            {
                "version": v.version,
                "approved_by": v.approved_by,
                "reason": v.reason,
                "created_at": v.created_at.isoformat(),
            }
            for v in sorted(c.versions, key=lambda x: x.version)
        ],
    }


def list_concepts(db: Session) -> list[dict[str, Any]]:
    return [serialize_concept(db, c) for c in db.scalars(select(TermConcept).order_by(TermConcept.id))]


def create_concept(db: Session, actor: User, payload: dict[str, Any]) -> dict[str, Any]:
    if not has_role(actor, "terminologist"):
        raise TermError(403, "只有术语负责人可以管理概念条目")
    name = (payload.get("name") or "").strip()
    if not name:
        raise TermError(422, "概念名称不能为空")
    forms = [f for f in (payload.get("forms") or []) if str(f.get("form", "")).strip()]
    if not forms:
        raise TermError(422, "每个概念至少要登记一个明确原文写法")
    concept = TermConcept(
        concept_no=_next_concept_no(db),
        name=name,
        explanation=payload.get("explanation", ""),
        scope_pages=json.dumps(payload.get("scope_pages") or [], ensure_ascii=False),
        status="draft",
        current_version=0,
        created_by=actor.username,
    )
    db.add(concept)
    db.flush()
    for f in forms:
        db.add(
            TermForm(
                concept_id=concept.id,
                form=f["form"].strip(),
                match_type=f.get("match_type", "word"),
                note=f.get("note", ""),
            )
        )
    for lang, rule in (payload.get("rules") or {}).items():
        if lang not in LANGUAGES:
            raise TermError(422, f"不支持的目标语言 {lang}")
        db.add(
            TermLanguageRule(
                concept_id=concept.id,
                language=lang,
                allowed_terms=json.dumps(rule.get("allowed_terms") or [], ensure_ascii=False),
                forbidden_terms=json.dumps(rule.get("forbidden_terms") or [], ensure_ascii=False),
                note=rule.get("note", ""),
            )
        )
    _log(db, actor.username, "term.concept.create", concept.concept_no, f"name={name} forms={len(forms)}")
    db.commit()
    db.refresh(concept)
    return serialize_concept(db, concept)


def update_concept(db: Session, actor: User, concept_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    if not has_role(actor, "terminologist"):
        raise TermError(403, "只有术语负责人可以修改概念条目")
    concept = db.get(TermConcept, concept_id)
    if not concept:
        raise TermError(404, "概念不存在")
    if payload.get("name") is not None:
        concept.name = payload["name"].strip()
    if payload.get("explanation") is not None:
        concept.explanation = payload["explanation"]
    if payload.get("scope_pages") is not None:
        concept.scope_pages = json.dumps(payload["scope_pages"], ensure_ascii=False)
    # 编辑后回到草稿态，须重新批准才用于正式检查（已存在的历史版本快照不受影响）。
    if concept.status == "approved":
        concept.status = "draft"
    if payload.get("forms") is not None:
        fresh = [f for f in payload["forms"] if str(f.get("form", "")).strip()]
        if not fresh:
            raise TermError(422, "每个概念至少要登记一个明确原文写法")
        for old in list(concept.forms):
            db.delete(old)
        db.flush()
        for f in fresh:
            db.add(
                TermForm(
                    concept_id=concept.id,
                    form=f["form"].strip(),
                    match_type=f.get("match_type", "word"),
                    note=f.get("note", ""),
                )
            )
    if payload.get("rules") is not None:
        existing = {r.language: r for r in concept.rules}
        for lang, rule in payload["rules"].items():
            if lang not in LANGUAGES:
                raise TermError(422, f"不支持的目标语言 {lang}")
            row = existing.get(lang)
            if row:
                row.allowed_terms = json.dumps(rule.get("allowed_terms") or [], ensure_ascii=False)
                row.forbidden_terms = json.dumps(rule.get("forbidden_terms") or [], ensure_ascii=False)
                row.note = rule.get("note", "")
            else:
                db.add(
                    TermLanguageRule(
                        concept_id=concept.id,
                        language=lang,
                        allowed_terms=json.dumps(rule.get("allowed_terms") or [], ensure_ascii=False),
                        forbidden_terms=json.dumps(rule.get("forbidden_terms") or [], ensure_ascii=False),
                        note=rule.get("note", ""),
                    )
                )
        if concept.status == "approved":
            concept.status = "draft"
    _log(db, actor.username, "term.concept.update", concept.concept_no, "编辑后回到草稿，待重新批准")
    db.commit()
    db.refresh(concept)
    return serialize_concept(db, concept)


def _build_snapshot(concept: TermConcept) -> dict[str, Any]:
    return {
        "forms": [
            {"form": f.form, "match_type": f.match_type}
            for f in sorted(concept.forms, key=lambda x: x.id)
        ],
        "rules": {
            r.language: {
                "allowed_terms": _loads(r.allowed_terms, []),
                "forbidden_terms": _loads(r.forbidden_terms, []),
            }
            for r in sorted(concept.rules, key=lambda x: x.language)
        },
    }


def approve_concept(db: Session, actor: User, concept_id: int, reason: str) -> dict[str, Any]:
    """负责人批准：冻结只读版本快照。正式检查只认已批准版本。
    若相对上一版本收窄了某语言可用译法，受影响的已确认片段回到待确认，逐项人工再核。"""
    if not has_role(actor, "terminologist"):
        raise TermError(403, "只有术语负责人可以批准术语条目")
    concept = db.get(TermConcept, concept_id)
    if not concept:
        raise TermError(404, "概念不存在")
    if not concept.forms:
        raise TermError(422, "概念没有登记任何原文写法，不能批准")
    new_version = concept.current_version + 1
    prev_snapshot = None
    if concept.current_version:
        prev = db.scalar(
            select(TermRuleVersion).where(
                TermRuleVersion.concept_id == concept.id,
                TermRuleVersion.version == concept.current_version,
            )
        )
        prev_snapshot = json.loads(prev.snapshot) if prev else None

    db.add(
        TermRuleVersion(
            concept_id=concept.id,
            version=new_version,
            name=concept.name,
            explanation=concept.explanation,
            scope_pages=concept.scope_pages,
            snapshot=json.dumps(_build_snapshot(concept), ensure_ascii=False),
            approved_by=actor.username,
            reason=reason,
        )
    )
    concept.current_version = new_version
    concept.status = "approved"
    concept.approved_by = actor.username

    # 收窄判定：某语言允许译法集合变小（去掉旧允许词）即影响“用到被移除译法”的已确认片段，
    # 仅这些片段逐项重开；仍使用保留译法的片段不受影响，只把规则版本升到新版本。
    narrowed_langs: set[str] = set()
    removed_by_lang: dict[str, set[str]] = {}
    snapshot = _build_snapshot(concept)
    if prev_snapshot:
        for lang, cur in snapshot["rules"].items():
            old = prev_snapshot["rules"].get(lang)
            if old and not set(cur["allowed_terms"]).issuperset(set(old["allowed_terms"])):
                narrowed_langs.add(lang)
                removed_by_lang[lang] = set(old["allowed_terms"]) - set(cur["allowed_terms"])
    reopened: list[int] = []
    if narrowed_langs:
        occ_ids = [
            o.id
            for o in db.scalars(
                select(TermOccurrence).where(
                    TermOccurrence.concept_id == concept.id,
                    TermOccurrence.status == OCC_ACTIVE,
                )
            )
        ]
        if occ_ids:
            segs = db.scalars(
                select(TermTargetSegment).where(
                    TermTargetSegment.occurrence_id.in_(occ_ids),
                    TermTargetSegment.language.in_(narrowed_langs),
                    TermTargetSegment.status == SEG_CONFIRMED,
                )
            )
            for seg in segs:
                removed = removed_by_lang.get(seg.language, set())
                if any(term and term in seg.segment for term in removed):
                    # 受影响：译文用了被移除的译法，逐项回到待确认，绝不静默换字。
                    seg.status = SEG_PENDING
                    seg.confirmed_by = None
                    reopened.append(seg.id)
                else:
                    # 仍合规：保留确认结论，仅提升到新版本，避免被当作过期片段。
                    seg.rule_version = new_version

    _log(
        db,
        actor.username,
        "term.concept.approve",
        concept.concept_no,
        f"v{new_version}; 收窄语言={sorted(narrowed_langs)}; 受影响已确认片段重开={len(reopened)}",
    )
    db.commit()
    db.refresh(concept)
    payload = serialize_concept(db, concept)
    payload["narrowed_languages"] = sorted(narrowed_langs)
    payload["reopened_segments"] = reopened
    return payload


def approved_snapshot(db: Session, concept: TermConcept) -> dict[str, Any] | None:
    if not concept.current_version:
        return None
    ver = db.scalar(
        select(TermRuleVersion).where(
            TermRuleVersion.concept_id == concept.id,
            TermRuleVersion.version == concept.current_version,
        )
    )
    return json.loads(ver.snapshot) if ver else None


# ---------- 用法：扫描 / 显式标注 / 确认 / 失配重挂 ----------

def _get_key(db: Session, key_id: int) -> MessageKey:
    mk = db.get(MessageKey, key_id)
    if not mk or mk.is_deleted:
        raise TermError(404, "消息键不存在或已删除")
    return mk


def scan_candidates(db: Session, actor: User) -> dict[str, Any]:
    """扫描路线：扫描全部在用键当前原文里的登记词形，新出现生成待确认候选（不自动定概念）。"""
    if not (has_role(actor, "pm") or has_role(actor, "terminologist")):
        raise TermError(403, "扫描由产品或术语负责人触发")
    registered = _all_registered_forms(db)
    created = 0
    keys = db.scalars(
        select(MessageKey).where(MessageKey.is_deleted == False).order_by(MessageKey.key)  # noqa: E712
    )
    for mk in keys:
        source = _current_source_raw(db, mk)
        branches = template_branch_texts(source)
        existing = {
            (o.branch, o.start, o.end)
            for o in db.scalars(
                select(TermOccurrence).where(
                    TermOccurrence.key_id == mk.id,
                    TermOccurrence.revision == mk.current_revision,
                )
            )
        }
        seen_spans: set[tuple[str, int, int]] = set()
        for form, concept in registered:
            for branch, text in branches.items():
                for start, end in find_form_spans(text, form):
                    token = (branch, start, end)
                    if token in existing or token in seen_spans:
                        continue
                    seen_spans.add(token)
                    db.add(
                        TermOccurrence(
                            key_id=mk.id,
                            revision=mk.current_revision,
                            branch=branch,
                            start=start,
                            end=end,
                            excerpt=text[start:end],
                            context_text=text,
                            matched_form=form.form,
                            route=_ROUTE_SCAN,
                            status=OCC_PENDING,
                            concept_id=None,
                        )
                    )
                    created += 1
    _log(db, actor.username, "term.scan", "registered_forms", f"新增待确认候选={created}")
    db.commit()
    return {"created_candidates": created}


def annotate_explicit(
    db: Session, actor: User, key_id: int, branch: str, start: int, end: int, concept_id: int
) -> dict[str, Any]:
    """显式路线：产品在当前原文的稳定码点范围标注概念，直接成为已核语义用法。"""
    if not has_role(actor, "pm"):
        raise TermError(403, "显式概念标注由产品（pm）执行")
    mk = _get_key(db, key_id)
    concept = db.get(TermConcept, concept_id)
    if not concept:
        raise TermError(404, "概念不存在")
    branches = template_branch_texts(_current_source_raw(db, mk))
    if branch not in branches:
        raise TermError(422, f"分支 {branch} 不存在（可用 {sorted(branches)}）")
    text = branches[branch]
    if not (0 <= start < end <= len(text)):
        raise TermError(422, f"码点范围越界：文本长度 {len(text)}，收到 [{start},{end})")
    excerpt = text[start:end]
    form_names = {f.form.lower() for f in concept.forms}
    if excerpt.lower() not in form_names:
        raise TermError(
            422,
            f"摘录 {excerpt!r} 不属于概念 {concept.concept_no} 登记的词形 {sorted(form_names)}，不能标该概念",
        )
    dup = db.scalar(
        select(TermOccurrence).where(
            TermOccurrence.key_id == mk.id,
            TermOccurrence.revision == mk.current_revision,
            TermOccurrence.branch == branch,
            TermOccurrence.start == start,
            TermOccurrence.end == end,
        )
    )
    if dup:
        if dup.status == OCC_PENDING:
            dup.status = OCC_ACTIVE
            dup.concept_id = concept.id
            dup.route = _ROUTE_EXPLICIT
            dup.confirmed_by = actor.username
            db.commit()
            db.refresh(dup)
            return serialize_occurrence(db, dup)
        raise TermError(409, "该码点范围已存在用法标注")
    occ = TermOccurrence(
        key_id=mk.id,
        revision=mk.current_revision,
        branch=branch,
        start=start,
        end=end,
        excerpt=excerpt,
        context_text=text,
        matched_form=excerpt,
        route=_ROUTE_EXPLICIT,
        status=OCC_ACTIVE,
        concept_id=concept.id,
        confirmed_by=actor.username,
    )
    db.add(occ)
    _log(db, actor.username, "term.annotate", mk.key, f"{concept.concept_no} {branch}[{start}:{end}]={excerpt!r}")
    db.commit()
    db.refresh(occ)
    return serialize_occurrence(db, occ)


def confirm_occurrence(
    db: Session, actor: User, occurrence_id: int, concept_id: int, note: str = ""
) -> dict[str, Any]:
    """扫描候选人工确认概念（产品或译者）。同形普通词应走 reject。"""
    if not (has_role(actor, "pm") or has_role(actor, "translator") or has_role(actor, "terminologist")):
        raise TermError(403, "用法概念确认由产品/译者/术语负责人执行")
    occ = db.get(TermOccurrence, occurrence_id)
    if not occ:
        raise TermError(404, "用法不存在")
    concept = db.get(TermConcept, concept_id)
    if not concept:
        raise TermError(404, "概念不存在")
    if occ.excerpt.lower() not in {f.form.lower() for f in concept.forms}:
        raise TermError(422, "该摘录不属于所选概念登记的词形")
    occ.concept_id = concept.id
    occ.status = OCC_ACTIVE
    occ.confirmed_by = actor.username
    occ.decision_note = note
    _log(db, actor.username, "term.occurrence.confirm", f"occ#{occ.id}", f"->{concept.concept_no}")
    db.commit()
    db.refresh(occ)
    return serialize_occurrence(db, occ)


def reject_occurrence(db: Session, actor: User, occurrence_id: int, note: str) -> dict[str, Any]:
    """人工判定为同形普通词（旅游示例的 Port 不属于网络概念），排除出该概念检查。"""
    if not (has_role(actor, "pm") or has_role(actor, "translator") or has_role(actor, "terminologist")):
        raise TermError(403, "用法排除由产品/译者/术语负责人执行")
    occ = db.get(TermOccurrence, occurrence_id)
    if not occ:
        raise TermError(404, "用法不存在")
    occ.status = OCC_REJECTED
    occ.concept_id = None
    occ.decision_note = note or "同形普通词，排除出术语检查"
    for seg in list(occ.segments):
        db.delete(seg)
    _log(db, actor.username, "term.occurrence.reject", f"occ#{occ.id}", occ.decision_note)
    db.commit()
    db.refresh(occ)
    return serialize_occurrence(db, occ)


def reattach_occurrence(
    db: Session, actor: User, occurrence_id: int, branch: str, start: int, end: int
) -> dict[str, Any]:
    """源文变化导致范围失配后，产品在当前原文重新挂接，不猜相同下标还代表同词。"""
    if not has_role(actor, "pm"):
        raise TermError(403, "失配重挂由产品（pm）执行")
    occ = db.get(TermOccurrence, occurrence_id)
    if not occ:
        raise TermError(404, "用法不存在")
    mk = db.get(MessageKey, occ.key_id)
    branches = template_branch_texts(_current_source_raw(db, mk))
    if branch not in branches:
        raise TermError(422, f"分支 {branch} 不存在")
    text = branches[branch]
    if not (0 <= start < end <= len(text)):
        raise TermError(422, "码点范围越界")
    excerpt = text[start:end]
    if occ.concept_id:
        concept = db.get(TermConcept, occ.concept_id)
        if excerpt.lower() not in {f.form.lower() for f in concept.forms}:
            raise TermError(422, f"新摘录 {excerpt!r} 不属于原概念登记词形，请改走新标注")
    # 旧译文片段基于旧文本，重挂后一律作废，由译者按新原文重新确认对应片段。
    for seg in list(occ.segments):
        db.delete(seg)
    occ.revision = mk.current_revision
    occ.branch = branch
    occ.start = start
    occ.end = end
    occ.excerpt = excerpt
    occ.context_text = text
    occ.status = OCC_ACTIVE
    occ.decision_note = f"{actor.username} 在源文变化后重挂到 v{mk.current_revision}"
    _log(db, actor.username, "term.occurrence.reattach", f"occ#{occ.id}", f"{branch}[{start}:{end}]={excerpt!r}")
    db.commit()
    db.refresh(occ)
    return serialize_occurrence(db, occ)


def mark_drift_on_source_change(db: Session, key_id: int, new_revision: int) -> int:
    """原文改版：所有落在旧版本、尚未终结的用法标注一律置为失配，停止沿旧位置核查。"""
    rows = db.scalars(
        select(TermOccurrence).where(
            TermOccurrence.key_id == key_id,
            TermOccurrence.revision != new_revision,
            TermOccurrence.status.in_([OCC_ACTIVE, OCC_PENDING]),
        )
    )
    n = 0
    for occ in rows:
        occ.status = OCC_BROKEN
        occ.decision_note = f"原文变更到 v{new_revision}，旧码点范围失配，须产品重挂，不沿旧位置核查"
        n += 1
    return n


def serialize_occurrence(db: Session, o: TermOccurrence) -> dict[str, Any]:
    mk = db.get(MessageKey, o.key_id)
    concept = db.get(TermConcept, o.concept_id) if o.concept_id else None
    return {
        "id": o.id,
        "key_id": o.key_id,
        "key": mk.key if mk else f"id={o.key_id}",
        "page_code": mk.page.code if mk else "",
        "revision": o.revision,
        "current_revision": mk.current_revision if mk else o.revision,
        "branch": o.branch,
        "start": o.start,
        "end": o.end,
        "excerpt": o.excerpt,
        "context_text": o.context_text,
        "matched_form": o.matched_form,
        "route": o.route,
        "status": o.status,
        "concept_id": o.concept_id,
        "concept_no": concept.concept_no if concept else None,
        "concept_name": concept.name if concept else None,
        "confirmed_by": o.confirmed_by,
        "decision_note": o.decision_note,
        "segments": [
            {
                "id": s.id,
                "language": s.language,
                "segment": s.segment,
                "status": s.status,
                "confirmed_by": s.confirmed_by,
                "rule_version": s.rule_version,
            }
            for s in sorted(o.segments, key=lambda x: (x.language, x.id))
        ],
    }


def list_occurrences(
    db: Session, status: str | None = None, route: str | None = None, key_id: int | None = None
) -> list[dict[str, Any]]:
    stmt = select(TermOccurrence).order_by(TermOccurrence.id)
    if status:
        stmt = stmt.where(TermOccurrence.status == status)
    if route:
        stmt = stmt.where(TermOccurrence.route == route)
    if key_id:
        stmt = stmt.where(TermOccurrence.key_id == key_id)
    return [serialize_occurrence(db, o) for o in db.scalars(stmt)]


# ---------- 译文片段：译者逐处确认 ----------

def _translation_for(db: Session, occ: TermOccurrence, language: str) -> Translation | None:
    return db.scalar(
        select(Translation).where(
            Translation.key_id == occ.key_id, Translation.language == language
        )
    )


def propose_segments(db: Session, actor: User, occurrence_id: int, language: str) -> dict[str, Any]:
    """依据已批准允许译法，在当前译稿里预划候选片段；仍须译者确认，绝不据此自动判过。"""
    if not (has_role(actor, "translator") or has_role(actor, "pm")):
        raise TermError(403, "译文片段由译者处理")
    occ = db.get(TermOccurrence, occurrence_id)
    if not occ or occ.status != OCC_ACTIVE:
        raise TermError(409, "只有已核语义的活跃用法可以处理译文片段")
    concept = db.get(TermConcept, occ.concept_id)
    if not concept or not concept.current_version:
        raise TermError(409, "该概念尚未经负责人批准，没有可用译法规则")
    tr = _translation_for(db, occ, language)
    if not tr or not tr.target_template:
        raise TermError(409, "该语言还没有译稿，无法划片段")
    snapshot = approved_snapshot(db, concept)
    allowed = snapshot["rules"].get(language, {}).get("allowed_terms", [])
    target_branches = template_branch_texts(json.loads(tr.target_template))
    if any(s.language == language for s in occ.segments):
        raise TermError(409, "该用法在此语言已划有片段，请直接在原片段上确认/纠正")
    made: list[dict[str, Any]] = []
    joined = " ".join(target_branches.values())
    for word in allowed:
        if word and word in joined:
            seg = TermTargetSegment(
                occurrence_id=occ.id,
                language=language,
                segment=word,
                status=SEG_PENDING,
                rule_version=concept.current_version,
            )
            db.add(seg)
            made.append({"segment": word})
            break
    db.commit()
    db.refresh(occ)
    return {"proposed": made, "occurrence": serialize_occurrence(db, occ)}


def _target_branch_texts(db: Session, occ: TermOccurrence, language: str) -> dict[str, str] | None:
    tr = _translation_for(db, occ, language)
    if not tr or not tr.target_template:
        return None
    return template_branch_texts(json.loads(tr.target_template))


def add_manual_segment(
    db: Session, actor: User, occurrence_id: int, language: str, segment_text: str
) -> dict[str, Any]:
    """译者在当前译稿里手动划出对应片段（不依赖程序预划），确认后才纳入正式核查。"""
    if not has_role(actor, "translator"):
        raise TermError(403, "译文片段必须由译者划出并确认")
    occ = db.get(TermOccurrence, occurrence_id)
    if not occ or occ.status != OCC_ACTIVE:
        raise TermError(409, "只有已核语义的活跃用法可以划译文片段")
    concept = db.get(TermConcept, occ.concept_id)
    if not concept or not concept.current_version:
        raise TermError(409, "概念尚未批准，没有可用译法规则")
    if not segment_text.strip():
        raise TermError(422, "片段文本不能为空")
    branches = _target_branch_texts(db, occ, language)
    if branches is None:
        raise TermError(409, "该语言还没有译稿，无法划片段")
    if not any(segment_text in t for t in branches.values()):
        raise TermError(422, "划出的片段必须是当前译稿的子串，不能凭空指定消息里不存在的文本")
    existing = next((s for s in occ.segments if s.language == language), None)
    if existing:
        existing.segment = segment_text
        existing.status = SEG_CONFIRMED
        existing.confirmed_by = actor.username
        existing.rule_version = concept.current_version
        seg = existing
    else:
        seg = TermTargetSegment(
            occurrence_id=occ.id,
            language=language,
            segment=segment_text,
            status=SEG_CONFIRMED,
            confirmed_by=actor.username,
            rule_version=concept.current_version,
        )
        db.add(seg)
    _log(db, actor.username, "term.segment.manual", f"occ#{occ.id}", f"lang={language} text={segment_text!r}")
    db.commit()
    db.refresh(occ)
    return serialize_occurrence(db, occ)


def confirm_segment(
    db: Session, actor: User, segment_id: int, segment_text: str | None
) -> dict[str, Any]:
    if not has_role(actor, "translator"):
        raise TermError(403, "译文对应片段必须由译者确认（审核人/负责人不可代确认）")
    seg = db.get(TermTargetSegment, segment_id)
    if not seg:
        raise TermError(404, "译文片段不存在")
    occ = db.get(TermOccurrence, seg.occurrence_id)
    if occ.status != OCC_ACTIVE:
        raise TermError(409, "用法未处于活跃状态，不能确认片段")
    concept = db.get(TermConcept, occ.concept_id)
    text = segment_text if segment_text is not None else seg.segment
    if not text.strip():
        raise TermError(422, "片段文本不能为空")
    branches = _target_branch_texts(db, occ, seg.language)
    if branches is None:
        raise TermError(409, "译稿为空，无法确认片段")
    if not any(text in t for t in branches.values()):
        raise TermError(422, "划出的片段必须是当前译稿的子串，不能凭空指定消息里不存在的文本")
    seg.segment = text
    seg.status = SEG_CONFIRMED
    seg.confirmed_by = actor.username
    seg.rule_version = concept.current_version
    _log(db, actor.username, "term.segment.confirm", f"seg#{seg.id}", f"lang={seg.language} text={text!r}")
    db.commit()
    db.refresh(seg)
    return serialize_occurrence(db, occ)


# ---------- 例外：逐键+逐语言+逐概念 ----------

def grant_exception(
    db: Session,
    actor: User,
    concept_id: int,
    key_id: int,
    language: str,
    approved_text: str,
    reason: str,
    occurrence_id: int | None = None,
) -> dict[str, Any]:
    if not has_role(actor, "terminologist"):
        raise TermError(403, "术语例外只能由术语负责人批准")
    concept = db.get(TermConcept, concept_id)
    if not concept:
        raise TermError(404, "概念不存在")
    if not concept.current_version:
        raise TermError(409, "概念尚未批准，不能在其下登记例外")
    mk = db.get(MessageKey, key_id)
    if not mk:
        raise TermError(404, "消息键不存在")
    if language not in LANGUAGES:
        raise TermError(422, f"不支持的语言 {language}")
    if not reason.strip():
        raise TermError(422, "例外必须写明理由，不能一条解释解除全库禁用")
    if not approved_text.strip():
        raise TermError(422, "被特批的写法不能为空")
    existing = db.scalar(
        select(TermException).where(
            TermException.concept_id == concept_id,
            TermException.key_id == key_id,
            TermException.language == language,
            TermException.occurrence_id.is_(occurrence_id),
            TermException.status == "active",
        )
    )
    if existing:
        raise TermError(409, "该 键×语言×概念 已有生效例外，可先撤销再重新批准")
    exc = TermException(
        concept_id=concept_id,
        key_id=key_id,
        occurrence_id=occurrence_id,
        language=language,
        approved_text=approved_text,
        reason=reason,
        status="active",
        approved_by=actor.username,
        rule_version=concept.current_version,
    )
    db.add(exc)
    _log(
        db,
        actor.username,
        "term.exception.grant",
        mk.key,
        f"{concept.concept_no} lang={language} text={approved_text!r}（仅本键本语言本概念生效）",
    )
    db.commit()
    db.refresh(exc)
    return serialize_exception(db, exc)


def revoke_exception(db: Session, actor: User, exception_id: int) -> dict[str, Any]:
    if not has_role(actor, "terminologist"):
        raise TermError(403, "只有术语负责人可以撤销例外")
    exc = db.get(TermException, exception_id)
    if not exc:
        raise TermError(404, "例外不存在")
    exc.status = "revoked"
    from datetime import datetime, timezone

    exc.revoked_at = datetime.now(timezone.utc)
    _log(db, actor.username, "term.exception.revoke", f"exc#{exc.id}", "禁用词规则立即重新适用")
    db.commit()
    db.refresh(exc)
    return serialize_exception(db, exc)


def serialize_exception(db: Session, e: TermException) -> dict[str, Any]:
    mk = db.get(MessageKey, e.key_id)
    concept = db.get(TermConcept, e.concept_id)
    return {
        "id": e.id,
        "concept_id": e.concept_id,
        "concept_no": concept.concept_no if concept else None,
        "key_id": e.key_id,
        "key": mk.key if mk else f"id={e.key_id}",
        "occurrence_id": e.occurrence_id,
        "language": e.language,
        "approved_text": e.approved_text,
        "reason": e.reason,
        "status": e.status,
        "approved_by": e.approved_by,
        "rule_version": e.rule_version,
        "revoked_at": e.revoked_at.isoformat() if e.revoked_at else None,
    }


def list_exceptions(db: Session) -> list[dict[str, Any]]:
    return [
        serialize_exception(db, e)
        for e in db.scalars(select(TermException).order_by(TermException.id.desc()))
    ]


def _active_exception(
    db: Session, concept_id: int, key_id: int, language: str, occurrence_id: int
) -> TermException | None:
    # 先找用法级，再找键级；都严格限定 概念+键+语言，不会跨键生效。
    occ_level = db.scalar(
        select(TermException).where(
            TermException.concept_id == concept_id,
            TermException.key_id == key_id,
            TermException.language == language,
            TermException.occurrence_id == occurrence_id,
            TermException.status == "active",
        )
    )
    if occ_level:
        return occ_level
    return db.scalar(
        select(TermException).where(
            TermException.concept_id == concept_id,
            TermException.key_id == key_id,
            TermException.language == language,
            TermException.occurrence_id.is_(None),
            TermException.status == "active",
        )
    )


# ---------- 覆盖度：未标注/未覆盖消息 ----------

def uncovered_spans(db: Session, language: str | None = None) -> list[dict[str, Any]]:
    """显式路线视角：当前原文里出现登记词形、却没有活跃用法覆盖该码点的位置。
    同一码点可能被多个同词形概念登记，按位置去重并聚合候选概念。
    用于公开“哪些消息尚未完成术语覆盖核查”，新出现的第 11 处会在这里暴露。"""
    registered = _all_registered_forms(db)
    # 位置 -> 候选概念集合
    located: dict[tuple[int, str, int, int], dict[str, Any]] = {}
    keys = db.scalars(
        select(MessageKey).where(MessageKey.is_deleted == False).order_by(MessageKey.key)  # noqa: E712
    )
    for mk in keys:
        branches = template_branch_texts(_current_source_raw(db, mk))
        active_spans = {
            (o.branch, o.start, o.end)
            for o in db.scalars(
                select(TermOccurrence).where(
                    TermOccurrence.key_id == mk.id,
                    TermOccurrence.revision == mk.current_revision,
                    TermOccurrence.status == OCC_ACTIVE,
                )
            )
        }
        for form, concept in registered:
            for branch, text in branches.items():
                for start, end in find_form_spans(text, form):
                    if (branch, start, end) in active_spans:
                        continue
                    loc = (mk.id, branch, start, end)
                    entry = located.get(loc)
                    if entry is None:
                        entry = {
                            "key_id": mk.id,
                            "key": mk.key,
                            "page_code": mk.page.code,
                            "branch": branch,
                            "start": start,
                            "end": end,
                            "excerpt": text[start:end],
                            "context_text": text,
                            "matched_form": form.form,
                            "candidate_concept_ids": [],
                            "candidate_concept_nos": [],
                        }
                        located[loc] = entry
                    if concept.id not in entry["candidate_concept_ids"]:
                        entry["candidate_concept_ids"].append(concept.id)
                        entry["candidate_concept_nos"].append(concept.concept_no)
    out = list(located.values())
    for e in out:
        # 兼容单概念字段（取第一个候选）。
        e["candidate_concept_id"] = e["candidate_concept_ids"][0]
        e["candidate_concept_no"] = e["candidate_concept_nos"][0]
    return out


def _concept_enforced_for(concept: TermConcept, snapshot: dict[str, Any], language: str) -> bool:
    """该概念在某语言是否有真正生效的译法规则（有允许译法或禁用词）。"""
    rule = snapshot.get("rules", {}).get(language)
    if not rule:
        return False
    return bool(rule.get("allowed_terms") or rule.get("forbidden_terms"))


def _in_scope(concept: TermConcept, page_code: str) -> bool:
    scope = _loads(concept.scope_pages, [])
    return not scope or page_code in scope


def _explicit_uncovered_blocks(db: Session, language: str) -> list[str]:
    """显式路线的未覆盖阻塞，须同时满足：
    1) 命中位置落在某“已批准、对该语言有规则、产品范围含本页”的概念内；
    2) 该概念已被显式标注过至少一处（团队已 opt-in 覆盖它）——
       因此只标五处网络用法时，旅游页 Port 仅在覆盖页提示而不阻塞；
       而同范围内新增的第 11 处网络 Port 会精确阻塞。"""
    blocks: list[str] = []
    approved = [c for c in db.scalars(select(TermConcept)) if c.status == "approved" and c.current_version]
    snaps = {c.id: approved_snapshot(db, c) for c in approved}
    # 概念一旦拥有任意活跃用法（无论扫描确认还是显式标注），即视为团队已开始覆盖它，
    # 此后同范围内新出现却无活跃用法的码点才算未完成覆盖；完全没启用的概念不打扰。
    opted_in = {
        cid
        for (cid,) in db.execute(
            select(TermOccurrence.concept_id)
            .where(TermOccurrence.status == OCC_ACTIVE)
            .distinct()
        )
        if cid is not None
    }
    for span in uncovered_spans(db, language):
        for concept in approved:
            if concept.id not in opted_in:
                continue
            if not _in_scope(concept, span["page_code"]):
                continue
            if span["matched_form"].lower() not in {f.form.lower() for f in concept.forms}:
                continue
            if not _concept_enforced_for(concept, snaps[concept.id], language):
                continue
            blocks.append(
                f"消息 {span['key']} 的 {span['branch']}[{span['start']}:{span['end']}]={span['excerpt']!r} "
                f"属概念 {concept.concept_no} 产品范围但尚无显式标注，未完成覆盖（须补标或明确仍待覆盖）"
            )
            break
    return blocks


def coverage(db: Session, language: str) -> dict[str, Any]:
    occs = list(db.scalars(select(TermOccurrence)))
    by_status: dict[str, int] = {OCC_ACTIVE: 0, OCC_PENDING: 0, OCC_REJECTED: 0, OCC_BROKEN: 0}
    for o in occs:
        by_status[o.status] = by_status.get(o.status, 0) + 1
    uncov = uncovered_spans(db, language)
    # 译文片段进度（仅活跃用法）
    seg_total = 0
    seg_confirmed = 0
    for o in db.scalars(select(TermOccurrence).where(TermOccurrence.status == OCC_ACTIVE)):
        for _ in o.segments:
            seg_total += 1
        for s in o.segments:
            if s.status == SEG_CONFIRMED:
                seg_confirmed += 1
    return {
        "language": language,
        "occurrences_by_status": by_status,
        "active_usages": by_status[OCC_ACTIVE],
        "pending_candidates": by_status[OCC_PENDING],
        "rejected_ordinary": by_status[OCC_REJECTED],
        "broken_need_reattach": by_status[OCC_BROKEN],
        "uncovered_span_count": len(uncov),
        "uncovered_spans": uncov,
        "segment_total": seg_total,
        "segment_confirmed": seg_confirmed,
    }


# ---------- 检查引擎与就绪闸门 ----------

def _evaluate_occurrence(
    db: Session, occ: TermOccurrence, language: str, run: TermCheckRun
) -> tuple[list[TermCheckFinding], list[str]]:
    findings: list[TermCheckFinding] = []
    blockers: list[str] = []
    mk = db.get(MessageKey, occ.key_id)
    concept = db.get(TermConcept, occ.concept_id)
    if not concept or not concept.current_version:
        blockers.append(f"{mk.key} 的用法 {occ.excerpt!r} 所属概念尚未批准，无可用译法规则")
        return findings, blockers
    snapshot = approved_snapshot(db, concept)
    rule = snapshot["rules"].get(language, {"allowed_terms": [], "forbidden_terms": []})
    allowed = rule["allowed_terms"]
    forbidden = rule["forbidden_terms"]

    seg = next((s for s in occ.segments if s.language == language), None)
    tr = _translation_for(db, occ, language)
    if seg is None:
        if not tr or not tr.target_template:
            blockers.append(f"{mk.key}（{language}）缺译，无法核对术语 {concept.concept_no}")
        else:
            blockers.append(
                f"{mk.key}（{language}）术语 {concept.concept_no} 的对应译文片段尚未由译者确认"
            )
        return findings, blockers
    if seg.status != SEG_CONFIRMED:
        blockers.append(f"{mk.key}（{language}）片段 {seg.segment!r} 仍待译者确认对应关系")
        return findings, blockers
    if seg.rule_version != concept.current_version:
        blockers.append(
            f"{mk.key}（{language}）片段按规则 v{seg.rule_version} 确认，概念已收窄到 v{concept.current_version}，须逐项再确认"
        )
        return findings, blockers
    target_branches = _target_branch_texts(db, occ, language)
    if target_branches is None or not any(seg.segment in t for t in target_branches.values()):
        blockers.append(
            f"{mk.key}（{language}）译稿已改动，原确认片段 {seg.segment!r} 不再是当前译稿子串，须译者重新划出对应片段"
        )
        return findings, blockers

    exc = _active_exception(db, concept.id, mk.id, language, occ.id)
    if exc:
        # 逐项例外仅豁免这一键/语言/概念，其他位置的禁用词仍照常判违规。
        return findings, blockers

    bad = [w for w in forbidden if w and w in seg.segment]
    if bad:
        for w in bad:
            findings.append(
                TermCheckFinding(
                    run_id=run.id,
                    language=language,
                    concept_id=concept.id,
                    concept_no=concept.concept_no,
                    concept_name=concept.name,
                    key_id=mk.id,
                    key=mk.key,
                    occurrence_id=occ.id,
                    branch=occ.branch,
                    rule_version=concept.current_version,
                    severity="violation",
                    status="open",
                    bad_term=w,
                    message=f"禁用词 {w!r} 不合规；{concept.concept_no}（{language}）允许译法 {allowed}",
                    source_excerpt=occ.excerpt,
                    target_segment=seg.segment,
                    allowed_terms=json.dumps(allowed, ensure_ascii=False),
                    forbidden_terms=json.dumps(forbidden, ensure_ascii=False),
                )
            )
        return findings, blockers
    if allowed and not any(w and w in seg.segment for w in allowed):
        findings.append(
            TermCheckFinding(
                run_id=run.id,
                language=language,
                concept_id=concept.id,
                concept_no=concept.concept_no,
                concept_name=concept.name,
                key_id=mk.id,
                key=mk.key,
                occurrence_id=occ.id,
                branch=occ.branch,
                rule_version=concept.current_version,
                severity="violation",
                status="open",
                bad_term=None,
                message=f"片段 {seg.segment!r} 未使用任何允许译法 {allowed}",
                source_excerpt=occ.excerpt,
                target_segment=seg.segment,
                allowed_terms=json.dumps(allowed, ensure_ascii=False),
                forbidden_terms=json.dumps(forbidden, ensure_ascii=False),
            )
        )
    return findings, blockers


def _enforced_active(db: Session, language: str) -> tuple[list[TermOccurrence], list[str]]:
    """返回对该语言真正参与核查的活跃用法，以及“概念未批准”类阻塞。"""
    active: list[TermOccurrence] = []
    blockers: list[str] = []
    for occ in db.scalars(select(TermOccurrence).where(TermOccurrence.status == OCC_ACTIVE)):
        concept = db.get(TermConcept, occ.concept_id)
        mk = db.get(MessageKey, occ.key_id)
        if not concept or not concept.current_version:
            blockers.append(f"{mk.key} 的用法 {occ.excerpt!r} 所属概念尚未批准，无可用译法规则")
            continue
        snap = approved_snapshot(db, concept)
        if not _in_scope(concept, mk.page.code) or not _concept_enforced_for(concept, snap, language):
            continue
        active.append(occ)
    return active, blockers


def compute_readiness(db: Session, language: str, route: str) -> dict[str, Any]:
    """不写库的就绪计算，发布闸门与检查入口共用。"""
    if route not in (_ROUTE_SCAN, _ROUTE_EXPLICIT):
        raise TermError(422, "route 只能是 scan 或 explicit")
    blockers: list[str] = []
    # 仅评估“概念已批准、对该语言确有规则、产品范围含本页”的活跃用法；
    # 旅游概念对 zh-CN 不设此条规则时不参与该语言核查（“旅游概念不适用此条”）。
    active, not_approved = _enforced_active(db, language)
    blockers.extend(not_approved)

    if route == _ROUTE_SCAN:
        pending = list(
            db.scalars(
                select(TermOccurrence).where(TermOccurrence.status.in_([OCC_PENDING, OCC_BROKEN]))
            )
        )
        for o in pending:
            mk = db.get(MessageKey, o.key_id)
            if o.status == OCC_BROKEN:
                blockers.append(f"扫描用法 {mk.key} {o.excerpt!r} 因源文变化失配，待重挂/重新扫描")
            else:
                blockers.append(f"扫描候选 {mk.key} {o.excerpt!r} 尚未确认概念或排除为普通词")
    else:
        broken = list(db.scalars(select(TermOccurrence).where(TermOccurrence.status == OCC_BROKEN)))
        for o in broken:
            mk = db.get(MessageKey, o.key_id)
            blockers.append(f"显式标注 {mk.key} {o.excerpt!r} 因源文变化失配，须产品补标/重挂")
        blockers.extend(_explicit_uncovered_blocks(db, language))

    # 用一个临时 run 承载 finding（不提交），复用逐处评估逻辑。
    tmp = TermCheckRun(language=language, route=route, run_by="system")
    violation_count = 0
    preview: list[dict[str, Any]] = []
    for occ in active:
        findings, occ_blockers = _evaluate_occurrence(db, occ, language, tmp)
        blockers.extend(occ_blockers)
        for f in findings:
            violation_count += 1
            preview.append(
                {
                    "key": f.key,
                    "concept_no": f.concept_no,
                    "severity": f.severity,
                    "bad_term": f.bad_term,
                    "message": f.message,
                    "source_excerpt": f.source_excerpt,
                    "target_segment": f.target_segment,
                    "branch": f.branch,
                }
            )
    ready = not blockers and violation_count == 0
    return {
        "language": language,
        "route": route,
        "ready": ready,
        "active_usages": len(active),
        "violation_count": violation_count,
        "blocker_count": len(blockers),
        "blockers": blockers,
        "violations_preview": preview,
    }


def run_check(db: Session, actor: User, language: str, route: str) -> dict[str, Any]:
    if language not in LANGUAGES:
        raise TermError(422, f"不支持的语言 {language}")
    if route not in (_ROUTE_SCAN, _ROUTE_EXPLICIT):
        raise TermError(422, "route 只能是 scan 或 explicit")
    summary = compute_readiness(db, language, route)
    run = TermCheckRun(
        language=language,
        route=route,
        active_usages=summary["active_usages"],
        findings_count=summary["violation_count"],
        pending_count=summary["blocker_count"],
        ready=summary["ready"],
        blockers=json.dumps(summary["blockers"], ensure_ascii=False),
        run_by=actor.username,
    )
    db.add(run)
    db.flush()
    # 重新落库 findings（compute_readiness 里的对象未提交）；仅评估对该语言生效的用法。
    active, _ = _enforced_active(db, language)
    persisted: list[TermCheckFinding] = []
    for occ in active:
        findings, _ = _evaluate_occurrence(db, occ, language, run)
        for f in findings:
            db.add(f)
            persisted.append(f)
    _log(
        db,
        actor.username,
        "term.check.run",
        f"{route}/{language}",
        f"ready={run.ready} violations={run.findings_count} blockers={run.pending_count}",
    )
    db.commit()
    db.refresh(run)
    return {
        "run_id": run.id,
        "ready": run.ready,
        "language": language,
        "route": route,
        "active_usages": run.active_usages,
        "findings_count": run.findings_count,
        "pending_count": run.pending_count,
        "blockers": json.loads(run.blockers),
        "findings": [
            {
                "id": f.id,
                "key": f.key,
                "concept_no": f.concept_no,
                "concept_name": f.concept_name,
                "branch": f.branch,
                "severity": f.severity,
                "bad_term": f.bad_term,
                "message": f.message,
                "source_excerpt": f.source_excerpt,
                "target_segment": f.target_segment,
                "allowed_terms": _loads(f.allowed_terms, []),
                "forbidden_terms": _loads(f.forbidden_terms, []),
                "status": f.status,
            }
            for f in persisted
        ],
        "notice": "无报错只代表已核用法暂无违规；待确认/失配/未覆盖项仍会阻止该语言宣称术语检查完成",
    }


def list_check_runs(db: Session) -> list[dict[str, Any]]:
    out = []
    for r in db.scalars(select(TermCheckRun).order_by(TermCheckRun.id.desc())):
        out.append(
            {
                "id": r.id,
                "language": r.language,
                "route": r.route,
                "active_usages": r.active_usages,
                "findings_count": r.findings_count,
                "pending_count": r.pending_count,
                "ready": r.ready,
                "blockers": _loads(r.blockers, []),
                "run_by": r.run_by,
                "created_at": r.created_at.isoformat(),
            }
        )
    return out


# ---------- 发布闸门与规则清单 ----------

def release_gate(db: Session, language: str) -> dict[str, Any]:
    """发布前术语闸门：两条路线都必须真正就绪，未核用法存在即拒绝宣称完成。"""
    scan = compute_readiness(db, language, _ROUTE_SCAN)
    explicit = compute_readiness(db, language, _ROUTE_EXPLICIT)
    has_term_data = (
        db.scalar(select(TermOccurrence.id).limit(1)) is not None
        or db.scalar(select(TermConcept.id).limit(1)) is not None
    )
    ready = (not has_term_data) or (scan["ready"] and explicit["ready"])
    return {
        "language": language,
        "has_term_data": has_term_data,
        "ready": ready,
        "scan": {k: scan[k] for k in ("ready", "active_usages", "violation_count", "blocker_count", "blockers")},
        "explicit": {
            k: explicit[k]
            for k in ("ready", "active_usages", "violation_count", "blocker_count", "blockers")
        },
    }


def build_term_manifest(db: Session) -> list[dict[str, Any]]:
    """发布包冻结当时已批准概念版本；历史包不被后续规则收窄影响。"""
    out = []
    for c in db.scalars(select(TermConcept).where(TermConcept.status == "approved")):
        out.append(
            {
                "concept_no": c.concept_no,
                "name": c.name,
                "rule_version": c.current_version,
                "scope_pages": _loads(c.scope_pages, []),
            }
        )
    return out


# ---------- 演示夹具（十个 Port：五网络接口 / 五港口） ----------

DEMO_NET_SOURCES = [
    "Open the port to accept incoming traffic",
    "The service listens on port 8080 for requests",
    "Forward the request to the upstream port",
    "Each container exposes one network port",
    "Bind the port before starting the server",
]
DEMO_TRV_SOURCES = [
    "The cruise ship arrived at the port at dawn",
    "Our hotel is ten minutes from the old port",
    "Cargo is unloaded at the commercial port",
    "We booked a ferry leaving from the north port",
    "A new terminal opened at the coastal port",
]


def load_demo_fixture(db: Session) -> dict[str, Any]:
    """幂等装载：net/trv 两页面、十个 Port 键（各 5）、两个草稿概念。
    不预置任何用法/译文/批准，全部留给扫描或显式两条路线现场演示。"""
    if db.scalar(select(Page).where(Page.code == "net")):
        return {"loaded": False, "reason": "术语演示数据已存在，跳过"}

    net = Page(code="net", name="网络产品页", context_tag="net-page",
               description="网络配置产品：Port 指网络接口/端口")
    trv = Page(code="trv", name="旅游示例页", context_tag="travel-page",
               description="旅游产品示例：Port 指港口")
    db.add_all([net, trv])
    db.flush()

    def add_key(key: str, page: Page, ctx: str, source: str) -> None:
        mk = MessageKey(
            key=key, page_id=page.id, context_tag=ctx,
            description=f"{page.code} 页面 Port 用法", sample_data="{}", current_revision=1,
        )
        db.add(mk)
        db.flush()
        db.add(KeyRevision(
            key_id=mk.id, revision=1, source_template=json.dumps(source, ensure_ascii=False),
            context_tag=ctx, page_id=page.id, change_note="初始录入",
        ))
        for lang in LANGUAGES:
            db.add(Translation(key_id=mk.id, language=lang, status="empty", source_revision=1))

    for i, src in enumerate(DEMO_NET_SOURCES, 1):
        add_key(f"net.port.{i:02d}", net, "net-page", src)
    for i, src in enumerate(DEMO_TRV_SOURCES, 1):
        add_key(f"trv.port.{i:02d}", trv, "travel-page", src)

    net_concept = TermConcept(
        concept_no="CONC-0001", name="Port（网络接口）",
        explanation="网络产品里的 Port：通信端口/网络接口。准译“端口”，禁用“接口号”。",
        scope_pages=json.dumps(["net"], ensure_ascii=False),
        status="draft", current_version=0, created_by="system",
    )
    trv_concept = TermConcept(
        concept_no="CONC-0002", name="Port（港口）",
        explanation="旅游示例里的 Port：水运港口。与网络接口同形异义，分属不同概念。",
        scope_pages=json.dumps(["trv"], ensure_ascii=False),
        status="draft", current_version=0, created_by="system",
    )
    db.add_all([net_concept, trv_concept])
    db.flush()
    for concept in (net_concept, trv_concept):
        db.add(TermForm(concept_id=concept.id, form="Port", match_type="word"))
    db.add(TermLanguageRule(
        concept_id=net_concept.id, language="zh-CN",
        allowed_terms=json.dumps(["端口"], ensure_ascii=False),
        forbidden_terms=json.dumps(["接口号"], ensure_ascii=False),
    ))
    db.add(TermLanguageRule(
        concept_id=trv_concept.id, language="zh-CN",
        allowed_terms=json.dumps(["港口"], ensure_ascii=False),
        forbidden_terms=json.dumps([], ensure_ascii=False),
    ))
    _log(db, "system", "term.fixture.load", "port-demo", "net/trv 各 5 个 Port 键 + 2 个草稿概念")
    return {"loaded": True, "net_keys": 5, "travel_keys": 5, "concepts": ["CONC-0001", "CONC-0002"]}
