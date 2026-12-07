"""数据模型：用户、消息键（含历史版本）、语境、译稿、审核结论、预填建议、事件日志、发布批次。"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(128))
    # 虚构平台，密码仅作演示，不做真实鉴权强度承诺。
    password: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16))  # pm / translator / reviewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Page(Base):
    """虚构产品页面（文件页 / 促销页）。"""

    __tablename__ = "pages"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    context_tag: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text, default="")


class MessageKey(Base):
    """消息键。键在项目内唯一；原文改字不换键，历史版本保留在 KeyRevision。"""

    __tablename__ = "message_keys"
    __table_args__ = (UniqueConstraint("key", name="uq_message_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(128), index=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("pages.id"))
    # 当前语境标签；键移到新语境后旧批次仍保留快照里的旧标签。
    context_tag: Mapped[str] = mapped_column(String(64), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    sample_data: Mapped[str] = mapped_column(Text, default="{}")  # JSON 字符串
    current_revision: Mapped[int] = mapped_column(Integer, default=1)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    page: Mapped[Page] = relationship()
    revisions: Mapped[list["KeyRevision"]] = relationship(
        back_populates="message_key", cascade="all, delete-orphan"
    )
    translations: Mapped[list["Translation"]] = relationship(
        back_populates="message_key", cascade="all, delete-orphan"
    )


class KeyRevision(Base):
    """原文版本快照。每次原文/语境变化新增一行，译稿与发布批次引用具体版本号。"""

    __tablename__ = "key_revisions"
    __table_args__ = (
        UniqueConstraint("key_id", "revision", name="uq_key_revision"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    source_template: Mapped[str] = mapped_column(Text)  # 规范 JSON
    context_tag: Mapped[str] = mapped_column(String(64))
    page_id: Mapped[int] = mapped_column(ForeignKey("pages.id"))
    change_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    message_key: Mapped[MessageKey] = relationship(back_populates="revisions")


class Translation(Base):
    """某键某目标语言的译稿与审核状态。

    状态机：empty -> draft -> submitted -> approved；退回回到 draft；
    源文版本变化时若曾批准则回到 submitted（重开审核），草稿保持 draft 并标记过期。
    """

    __tablename__ = "translations"
    __table_args__ = (
        UniqueConstraint("key_id", "language", name="uq_translation_key_language"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    language: Mapped[str] = mapped_column(String(16), index=True)
    target_template: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="empty", index=True)
    source_revision: Mapped[int] = mapped_column(Integer, default=1)
    suggested: Mapped[bool] = mapped_column(Boolean, default=False)  # 当前译文是否来自预填建议
    last_translator: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_reviewer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    message_key: Mapped[MessageKey] = relationship(back_populates="translations")


class ReviewRecord(Base):
    """审核结论流水：批准/退回都留痕，可追到具体原文版本与发布批次之外的历史。"""

    __tablename__ = "review_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    translation_id: Mapped[int] = mapped_column(ForeignKey("translations.id"), index=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    language: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(16))  # approved / rejected
    source_revision: Mapped[int] = mapped_column(Integer)
    target_template: Mapped[str] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(String(64))
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PrefillSuggestion(Base):
    """预填建议记录（建议永不自动通过，只生成待审 draft）。"""

    __tablename__ = "prefill_suggestions"

    id: Mapped[int] = mapped_column(primary_key=True)
    target_key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    source_key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"))
    language: Mapped[str] = mapped_column(String(16), index=True)
    strategy: Mapped[str] = mapped_column(String(32))  # cross_context / context_bound
    target_template: Mapped[str] = mapped_column(Text)
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EventLog(Base):
    """平台操作审计日志。"""

    __tablename__ = "event_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    target: Mapped[str] = mapped_column(String(256), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ReleaseBatch(Base):
    """发布批次：按目标语言冻结快照，未审稿不得进包，缺译按固定规则回退原文并标识。"""

    __tablename__ = "release_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_no: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    language: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="published")  # published
    total_keys: Mapped[int] = mapped_column(Integer, default=0)
    translated_count: Mapped[int] = mapped_column(Integer, default=0)
    fallback_count: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # 术语规则快照清单（JSON）：逐概念记录发布时的已批准版本号，旧包永远保当时规则。
    term_manifest: Mapped[str | None] = mapped_column(Text, nullable=True)

    items: Mapped[list["ReleaseItem"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )


class ReleaseItem(Base):
    """批次内逐键快照：当时原文、语境、译文、版本号、是否回退，保证新旧原文不混入同一批次。"""

    __tablename__ = "release_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("release_batches.id"), index=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"))
    key: Mapped[str] = mapped_column(String(128))
    page_code: Mapped[str] = mapped_column(String(64))
    context_tag: Mapped[str] = mapped_column(String(64))
    source_revision: Mapped[int] = mapped_column(Integer)
    source_template: Mapped[str] = mapped_column(Text)
    target_template: Mapped[str] = mapped_column(Text)
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewer: Mapped[str | None] = mapped_column(String(64), nullable=True)

    batch: Mapped[ReleaseBatch] = relationship(back_populates="items")


# ===================== 概念术语治理 =====================
# 设计要点：
# - 词形相同不是语义相同的证据：Port 在网络语境是“端口”，在旅游语境是“港口”，
#   分属两个稳定概念（TermConcept），同一概念可登记多个明确原文写法（TermForm）。
# - 检查只落在“消息键内具体一处原文用法（TermOccurrence）+ 对应译稿片段（TermTargetSegment）”，
#   绝不做全局替换；同句两个同形异义 Port 是两条独立用法。
# - 术语条目经负责人批准后冻结成只读版本快照（TermRuleVersion），正式检查只认已批准版本；
#   发布批次再把当时版本号写入清单，旧包永远保当时规则，规则收窄只生成逐项候选不静默换字。
# - 每条例外（TermException）只对“一个键 + 一种语言 + 一个概念”生效，不能一条解释解除全库禁用。


class TermConcept(Base):
    """术语概念：稳定概念号 + 解释 + 适用产品范围。同形异义拆成不同概念。"""

    __tablename__ = "term_concepts"

    id: Mapped[int] = mapped_column(primary_key=True)
    concept_no: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # 稳定概念号，如 CONC-0001
    name: Mapped[str] = mapped_column(String(128))  # 概念短名
    explanation: Mapped[str] = mapped_column(Text, default="")
    # 适用产品范围：页面 code 列表（JSON 数组字符串）；空数组表示不限制页面（仍以逐处确认为准）。
    scope_pages: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)  # draft / approved / archived
    current_version: Mapped[int] = mapped_column(Integer, default=0)  # 0=尚未批准过
    created_by: Mapped[str] = mapped_column(String(64))
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    forms: Mapped[list["TermForm"]] = relationship(
        back_populates="concept", cascade="all, delete-orphan"
    )
    rules: Mapped[list["TermLanguageRule"]] = relationship(
        back_populates="concept", cascade="all, delete-orphan"
    )
    versions: Mapped[list["TermRuleVersion"]] = relationship(
        back_populates="concept", cascade="all, delete-orphan"
    )


class TermForm(Base):
    """概念登记的明确原文写法（一个概念可有多个词形；同词形也可被不同概念登记）。"""

    __tablename__ = "term_forms"
    __table_args__ = (UniqueConstraint("concept_id", "form", name="uq_term_concept_form"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    concept_id: Mapped[int] = mapped_column(ForeignKey("term_concepts.id"), index=True)
    form: Mapped[str] = mapped_column(String(128), index=True)  # 精确词形，如 Port
    match_type: Mapped[str] = mapped_column(String(16), default="word")  # word（整词，大小写不敏感）/ exact（精确子串）
    note: Mapped[str] = mapped_column(Text, default="")

    concept: Mapped[TermConcept] = relationship(back_populates="forms")


class TermLanguageRule(Base):
    """某概念在某目标语言的现行规则：允许译法与禁用词。批准后由快照固化，本表只存最新编辑态。"""

    __tablename__ = "term_language_rules"
    __table_args__ = (
        UniqueConstraint("concept_id", "language", name="uq_term_concept_language"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    concept_id: Mapped[int] = mapped_column(ForeignKey("term_concepts.id"), index=True)
    language: Mapped[str] = mapped_column(String(16), index=True)
    # JSON 数组字符串：允许译法，如 ["端口"]；一个概念可登记多个合法译法。
    allowed_terms: Mapped[str] = mapped_column(Text, default="[]")
    # JSON 数组字符串：禁用词，如 ["接口号"]。
    forbidden_terms: Mapped[str] = mapped_column(Text, default="[]")
    note: Mapped[str] = mapped_column(Text, default="")

    concept: Mapped[TermConcept] = relationship(back_populates="rules")


class TermRuleVersion(Base):
    """术语规则的只读批准快照。正式检查与发布清单只引用具体版本号，规则收窄不影响历史包。"""

    __tablename__ = "term_rule_versions"
    __table_args__ = (
        UniqueConstraint("concept_id", "version", name="uq_term_concept_version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    concept_id: Mapped[int] = mapped_column(ForeignKey("term_concepts.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(128))
    explanation: Mapped[str] = mapped_column(Text, default="")
    scope_pages: Mapped[str] = mapped_column(Text, default="[]")
    # 完整快照：{forms:[{form,match_type}], rules:{lang:{allowed:[],forbidden:[]}}}
    snapshot: Mapped[str] = mapped_column(Text)
    approved_by: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    concept: Mapped[TermConcept] = relationship(back_populates="versions")


class TermOccurrence(Base):
    """消息键当前原文里的一处术语用法（码点范围）。两条路线共用：
    scan 路线先建 pending_candidate，explicit 路线直接建 active；同句同形异义是各自独立的一行。"""

    __tablename__ = "term_occurrences"
    __table_args__ = (
        UniqueConstraint("key_id", "revision", "branch", "start", "end", name="uq_term_occurrence_span"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer, index=True)  # 标注时的原文版本
    branch: Mapped[str] = mapped_column(String(16), default="text")  # text / one / other
    # Python 字符串下标（码点），半开区间 [start,end)；源文前插字会使摘录失配。
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    excerpt: Mapped[str] = mapped_column(Text)  # 标注时该范围摘录，用于失配校验
    context_text: Mapped[str] = mapped_column(Text, default="")  # 所在分支整句，便于人工判断
    matched_form: Mapped[str] = mapped_column(String(128))  # 命中的登记词形
    route: Mapped[str] = mapped_column(String(16), index=True)  # scan / explicit
    # pending_candidate（扫描待确认）/ active（已核语义，正式检查只看它）/
    # rejected（人工判定为同形普通词）/ broken（源文变化致范围失配，待产品重挂）
    status: Mapped[str] = mapped_column(String(24), default="pending_candidate", index=True)
    concept_id: Mapped[int | None] = mapped_column(ForeignKey("term_concepts.id"), nullable=True, index=True)
    confirmed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decision_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    segments: Mapped[list["TermTargetSegment"]] = relationship(
        back_populates="occurrence", cascade="all, delete-orphan"
    )


class TermTargetSegment(Base):
    """一处用法在某语言译稿里“明确划出/经译者确认”的对应译文片段。
    检查只针对该片段，消息别处恰好出现允许词不能掩盖本处仍错。"""

    __tablename__ = "term_target_segments"
    __table_args__ = (
        UniqueConstraint("occurrence_id", "language", name="uq_term_segment_occ_lang"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    occurrence_id: Mapped[int] = mapped_column(ForeignKey("term_occurrences.id"), index=True)
    language: Mapped[str] = mapped_column(String(16), index=True)
    segment: Mapped[str] = mapped_column(Text)  # 明确划出的译文片段（译稿子串）
    confirmed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)  # 译者确认署名
    # pending（待译者确认对应关系）/ confirmed（已确认，可正式核查）
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    # 确认/核查时所依据的概念规则版本；概念批准新版本后旧值视为过期，须逐项再确认。
    rule_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    occurrence: Mapped[TermOccurrence] = relationship(back_populates="segments")


class TermException(Base):
    """逐项例外：只对“一个键 + 一种语言 + 一个概念”生效（可再限定到具体用法）。
    不能一条解释解除全库禁用；撤销后规则立即重新适用。"""

    __tablename__ = "term_exceptions"
    __table_args__ = (
        UniqueConstraint(
            "concept_id", "key_id", "language", "occurrence_id", name="uq_term_exception"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    concept_id: Mapped[int] = mapped_column(ForeignKey("term_concepts.id"), index=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    occurrence_id: Mapped[int | None] = mapped_column(
        ForeignKey("term_occurrences.id"), nullable=True
    )  # 可空=键级例外（仍只限该键该语言该概念）
    language: Mapped[str] = mapped_column(String(16), index=True)
    approved_text: Mapped[str] = mapped_column(Text)  # 被特批的品牌写法/译文片段
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)  # active / revoked
    approved_by: Mapped[str] = mapped_column(String(64))
    rule_version: Mapped[int] = mapped_column(Integer)  # 批准例外时的概念规则版本
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class TermCheckRun(Base):
    """一次术语检查的汇总（按语言）。结论严格区分：无报错 ≠ 全部用法已核实。"""

    __tablename__ = "term_check_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    language: Mapped[str] = mapped_column(String(16), index=True)
    route: Mapped[str] = mapped_column(String(16))  # scan / explicit
    active_usages: Mapped[int] = mapped_column(Integer, default=0)
    findings_count: Mapped[int] = mapped_column(Integer, default=0)
    # 未完成项：待确认候选 / 失配 / 待确认片段 / 缺片段 / 无已批规则
    pending_count: Mapped[int] = mapped_column(Integer, default=0)
    ready: Mapped[bool] = mapped_column(Boolean, default=False)  # 仅当全部用法已核且无违规才为真
    blockers: Mapped[str] = mapped_column(Text, default="[]")  # JSON 数组：未就绪原因
    run_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    findings: Mapped[list["TermCheckFinding"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class TermCheckFinding(Base):
    """单条检查命中：可定位到概念、具体用法（消息键+码点）和不合规词。"""

    __tablename__ = "term_check_findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("term_check_runs.id"), index=True)
    language: Mapped[str] = mapped_column(String(16))
    concept_id: Mapped[int] = mapped_column(ForeignKey("term_concepts.id"))
    concept_no: Mapped[str] = mapped_column(String(32))
    concept_name: Mapped[str] = mapped_column(String(128))
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"))
    key: Mapped[str] = mapped_column(String(128))
    occurrence_id: Mapped[int] = mapped_column(ForeignKey("term_occurrences.id"))
    branch: Mapped[str] = mapped_column(String(16))
    rule_version: Mapped[int] = mapped_column(Integer)
    severity: Mapped[str] = mapped_column(String(16))  # violation（禁用词/越界）/ uncovered（未覆盖）
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open / resolved
    # 命中的不合规词或问题说明，如“禁用词‘接口号’”
    bad_term: Mapped[str | None] = mapped_column(String(256), nullable=True)
    message: Mapped[str] = mapped_column(Text)
    source_excerpt: Mapped[str] = mapped_column(Text)
    target_segment: Mapped[str | None] = mapped_column(Text, nullable=True)
    allowed_terms: Mapped[str] = mapped_column(Text, default="[]")
    forbidden_terms: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    run: Mapped[TermCheckRun] = relationship(back_populates="findings")
