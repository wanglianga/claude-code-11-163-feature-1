"""概念术语治理路由：概念管理、用法确认、译文片段、例外、覆盖度、检查与发布闸门。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from . import term_services as tsvc
from .database import get_db
from .deps import get_current_user
from .models import User
from .schemas import (
    TermAnnotateIn,
    TermApproveIn,
    TermCheckIn,
    TermConceptIn,
    TermConceptUpdateIn,
    TermConfirmIn,
    TermExceptionIn,
    TermReattachIn,
    TermRejectIn,
    TermSegmentConfirmIn,
    TermSegmentManualIn,
    TermSegmentProposeIn,
)

router = APIRouter(prefix="/api/term", tags=["terminology"])


# ---------- 概念与译法（术语负责人） ----------

@router.get("/concepts")
def get_concepts(
    db: Session = Depends(get_db), _user: User = Depends(get_current_user)
) -> list[dict[str, Any]]:
    return tsvc.list_concepts(db)


@router.post("/concepts", status_code=201)
def create_concept(
    payload: TermConceptIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.create_concept(db, user, payload.model_dump())


@router.patch("/concepts/{concept_id}")
def update_concept(
    concept_id: int,
    payload: TermConceptUpdateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    data = {k: v for k, v in payload.model_dump().items() if v is not None}
    return tsvc.update_concept(db, user, concept_id, data)


@router.post("/concepts/{concept_id}/approve")
def approve_concept(
    concept_id: int,
    payload: TermApproveIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.approve_concept(db, user, concept_id, payload.reason)


# ---------- 用法：扫描 / 显式标注 / 确认 / 排除 / 重挂 ----------

@router.post("/scan")
def scan(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict[str, Any]:
    return tsvc.scan_candidates(db, user)


@router.post("/annotate")
def annotate(
    payload: TermAnnotateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.annotate_explicit(
        db, user, payload.key_id, payload.branch, payload.start, payload.end, payload.concept_id
    )


@router.get("/occurrences")
def occurrences(
    status: str | None = None,
    route: str | None = None,
    key_id: int | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return tsvc.list_occurrences(db, status, route, key_id)


@router.post("/occurrences/{occurrence_id}/confirm")
def confirm_occurrence(
    occurrence_id: int,
    payload: TermConfirmIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.confirm_occurrence(db, user, occurrence_id, payload.concept_id, payload.note)


@router.post("/occurrences/{occurrence_id}/reject")
def reject_occurrence(
    occurrence_id: int,
    payload: TermRejectIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.reject_occurrence(db, user, occurrence_id, payload.note)


@router.post("/occurrences/{occurrence_id}/reattach")
def reattach_occurrence(
    occurrence_id: int,
    payload: TermReattachIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.reattach_occurrence(
        db, user, occurrence_id, payload.branch, payload.start, payload.end
    )


# ---------- 译文片段（译者逐处确认/纠正） ----------

@router.post("/occurrences/{occurrence_id}/segments/propose")
def propose_segment(
    occurrence_id: int,
    payload: TermSegmentProposeIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.propose_segments(db, user, occurrence_id, payload.language)


@router.post("/occurrences/{occurrence_id}/segments/manual")
def manual_segment(
    occurrence_id: int,
    payload: TermSegmentManualIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.add_manual_segment(
        db, user, occurrence_id, payload.language, payload.segment_text
    )


@router.post("/segments/{segment_id}/confirm")
def confirm_segment(
    segment_id: int,
    payload: TermSegmentConfirmIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.confirm_segment(db, user, segment_id, payload.segment_text)


# ---------- 例外（术语负责人逐项批准/撤销） ----------

@router.get("/exceptions")
def exceptions(
    db: Session = Depends(get_db), _user: User = Depends(get_current_user)
) -> list[dict[str, Any]]:
    return tsvc.list_exceptions(db)


@router.post("/exceptions", status_code=201)
def grant_exception(
    payload: TermExceptionIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.grant_exception(
        db,
        user,
        payload.concept_id,
        payload.key_id,
        payload.language,
        payload.approved_text,
        payload.reason,
        payload.occurrence_id,
    )


@router.post("/exceptions/{exception_id}/revoke")
def revoke_exception(
    exception_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.revoke_exception(db, user, exception_id)


# ---------- 覆盖度 / 检查 / 发布闸门 ----------

@router.get("/coverage")
def coverage(
    language: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.coverage(db, language)


@router.get("/uncovered")
def uncovered(
    language: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return tsvc.uncovered_spans(db, language)


@router.post("/checks")
def run_check(
    payload: TermCheckIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.run_check(db, user, payload.language, payload.route)


@router.get("/checks")
def list_checks(
    db: Session = Depends(get_db), _user: User = Depends(get_current_user)
) -> list[dict[str, Any]]:
    return tsvc.list_check_runs(db)


@router.get("/release-gate")
def release_gate(
    language: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return tsvc.release_gate(db, language)


# ---------- 演示夹具 ----------

@router.post("/demo-fixture", status_code=201)
def demo_fixture(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict[str, Any]:
    if "pm" not in user.role.split(","):
        from fastapi import HTTPException

        raise HTTPException(403, "演示数据由产品经理（pm）载入")
    result = tsvc.load_demo_fixture(db)
    db.commit()
    return result
