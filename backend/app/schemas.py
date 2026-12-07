"""请求/响应模式。模板字段统一接收“已 JSON 解析”的 Python 对象（字符串或对象）。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    role: str


class KeyCreateIn(BaseModel):
    key: str
    page_code: str
    context_tag: str
    description: str = ""
    sample_data: dict[str, Any] = Field(default_factory=dict)
    source_template: Any  # JSON 字符串或复数对象


class KeyUpdateIn(BaseModel):
    description: str | None = None
    sample_data: dict[str, Any] | None = None
    source_template: Any | None = None
    context_tag: str | None = None
    page_code: str | None = None


class KeyOut(BaseModel):
    id: int
    key: str
    page_code: str
    page_name: str
    context_tag: str
    description: str
    sample_data: dict[str, Any]
    source_template: Any
    current_revision: int
    is_deleted: bool


class TranslationIn(BaseModel):
    target_template: Any


class TranslationOut(BaseModel):
    id: int
    key_id: int
    key: str
    page_code: str
    context_tag: str
    language: str
    target_template: Any | None
    status: str
    source_revision: int
    current_revision: int
    stale: bool
    suggested: bool
    last_translator: str | None
    last_reviewer: str | None
    source_template: Any
    sample_data: dict[str, Any]


class ReviewIn(BaseModel):
    comment: str = ""


class PrefillIn(BaseModel):
    language: str
    strategy: str  # cross_context / context_bound


class PrefillResult(BaseModel):
    strategy: str
    suggested: int
    skipped_already_filled: int
    suggestions: list[dict[str, Any]]


class RenderIn(BaseModel):
    template: Any
    variables: dict[str, Any] = Field(default_factory=dict)


class ReleaseCreateIn(BaseModel):
    language: str


class ReleaseItemOut(BaseModel):
    key: str
    page_code: str
    context_tag: str
    source_revision: int
    source_template: Any
    target_template: Any
    is_fallback: bool
    reviewer: str | None


class ReleaseOut(BaseModel):
    id: int
    batch_no: str
    language: str
    total_keys: int
    translated_count: int
    fallback_count: int
    created_by: str
    created_at: str
    items: list[ReleaseItemOut]


class EventOut(BaseModel):
    id: int
    actor: str
    action: str
    target: str
    detail: str
    created_at: str


# ---------- 概念术语治理 ----------

class TermFormIn(BaseModel):
    form: str
    match_type: str = "word"  # word / exact
    note: str = ""


class TermLanguageRuleIn(BaseModel):
    allowed_terms: list[str] = Field(default_factory=list)
    forbidden_terms: list[str] = Field(default_factory=list)
    note: str = ""


class TermConceptIn(BaseModel):
    name: str
    explanation: str = ""
    scope_pages: list[str] = Field(default_factory=list)
    forms: list[TermFormIn]
    rules: dict[str, TermLanguageRuleIn] = Field(default_factory=dict)


class TermConceptUpdateIn(BaseModel):
    name: str | None = None
    explanation: str | None = None
    scope_pages: list[str] | None = None
    forms: list[TermFormIn] | None = None
    rules: dict[str, TermLanguageRuleIn] | None = None


class TermApproveIn(BaseModel):
    reason: str = ""


class TermAnnotateIn(BaseModel):
    key_id: int
    branch: str
    start: int
    end: int
    concept_id: int


class TermConfirmIn(BaseModel):
    concept_id: int
    note: str = ""


class TermRejectIn(BaseModel):
    note: str = ""


class TermReattachIn(BaseModel):
    branch: str
    start: int
    end: int


class TermSegmentProposeIn(BaseModel):
    language: str


class TermSegmentManualIn(BaseModel):
    language: str
    segment_text: str


class TermSegmentConfirmIn(BaseModel):
    segment_text: str | None = None


class TermExceptionIn(BaseModel):
    concept_id: int
    key_id: int
    language: str
    approved_text: str
    reason: str
    occurrence_id: int | None = None


class TermCheckIn(BaseModel):
    language: str
    route: str  # scan / explicit
