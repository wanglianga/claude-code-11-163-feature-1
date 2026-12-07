"""种子数据：账号、两个虚构页面、40 个 Save/Reset 核心键、模板演示键。

核心布局（题目固定）：
- 文件页 file / 促销页 promo，每页 10 个 Save 键 + 10 个 Reset 键，同页语境标签一致。
- file.save.01 译“保存”、file.reset.01 译“重置”，二者 zh-CN 已审；其余 38 键为空。
- 促销 Save 的正确含义是“节省”，两页 Reset 都是“重置”——这些结论留给译审流程产出，种子不写死。
"""

from __future__ import annotations

import json

from sqlalchemy import select

from .database import Base, SessionLocal, engine
from .models import (
    EventLog,
    KeyRevision,
    MessageKey,
    Page,
    ReviewRecord,
    Translation,
    User,
)

USERS = [
    ("pm", "PM 产品经理", "pm123", "pm"),
    ("trans", "小译（译者）", "trans123", "translator"),
    ("rev", "小审（审核人）", "rev123", "reviewer"),
    # 同时具备译者与审核人角色，用于验证“审核人与译者同一账号”必须被阻断。
    ("dual", "双职账号（译+审）", "dual123", "translator,reviewer"),
    # 术语负责人：概念/译法/禁用词批准、逐项例外；不参与普通译稿的译与审。
    ("term", "术语负责人", "term123", "terminologist"),
]

PAGES = [
    ("file", "文件工作台", "file-page", "文档管理产品里的文件操作页面"),
    ("promo", "促销活动页", "promo-page", "营销促销产品里的折扣活动页面"),
]


def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


DEMO_KEYS = [
    # (key, page, context, 描述, 示例数据, 原文模板)
    (
        "file.welcome",
        "file",
        "file-page",
        "页面欢迎语，含具名占位符 {name}",
        {"name": "Ada"},
        "Welcome back, {name}",
    ),
    (
        "file.item_count",
        "file",
        "file-page",
        "文件数量复数消息，countVar=count，含 {count} 与 {name}",
        {"count": 3, "name": "Ada"},
        {
            "countVar": "count",
            "one": "You have 1 file, {name}",
            "other": "You have {count} files, {name}",
        },
    ),
    (
        "promo.offer",
        "promo",
        "promo-page",
        "促销省钱文案，含 {amount} 与 {name}（这里的 Save 是节省）",
        {"amount": "¥20", "name": "Ada"},
        "Save {amount} today, {name}!",
    ),
    (
        "promo.bonus_count",
        "promo",
        "promo-page",
        "剩余奖励复数消息，countVar=count",
        {"count": 1},
        {"countVar": "count", "one": "Only 1 bonus left", "other": "Only {count} bonuses left"},
    ),
]


def seed() -> None:
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        if db.scalar(select(User).where(User.username == "pm")):
            print("seed: 已存在数据，跳过")
            return

        for username, display, pwd, role in USERS:
            db.add(User(username=username, display_name=display, password=pwd, role=role))

        page_map: dict[str, Page] = {}
        for code, name, ctx, desc in PAGES:
            p = Page(code=code, name=name, context_tag=ctx, description=desc)
            db.add(p)
            db.flush()
            page_map[code] = p

        def add_key(key: str, page_code: str, ctx: str, desc: str, sample: dict, source) -> MessageKey:
            mk = MessageKey(
                key=key,
                page_id=page_map[page_code].id,
                context_tag=ctx,
                description=desc,
                sample_data=_j(sample),
                current_revision=1,
            )
            db.add(mk)
            db.flush()
            db.add(
                KeyRevision(
                    key_id=mk.id,
                    revision=1,
                    source_template=_j(source),
                    context_tag=ctx,
                    page_id=page_map[page_code].id,
                    change_note="初始录入",
                )
            )
            for lang in ("zh-CN", "fr-FR"):
                db.add(Translation(key_id=mk.id, language=lang, status="empty", source_revision=1))
            return mk

        # 40 个核心键
        for page_code, ctx, save_meaning in (
            ("file", "file-page", "保存文件动作"),
            ("promo", "promo-page", "节省费用动作"),
        ):
            for i in range(1, 11):
                suffix = f"{i:02d}"
                add_key(
                    f"{page_code}.save.{suffix}",
                    page_code,
                    ctx,
                    f"{page_code} 页面 Save（{save_meaning}）第 {i} 个键",
                    {},
                    "Save",
                )
                add_key(
                    f"{page_code}.reset.{suffix}",
                    page_code,
                    ctx,
                    f"{page_code} 页面 Reset（重置）第 {i} 个键",
                    {},
                    "Reset",
                )

        for key, page_code, ctx, desc, sample, source in DEMO_KEYS:
            add_key(key, page_code, ctx, desc, sample, source)

        # 两条已审译文：file.save.01=保存，file.reset.01=重置（zh-CN）
        approved = [("file.save.01", "保存"), ("file.reset.01", "重置")]
        for key, text in approved:
            mk = db.scalar(select(MessageKey).where(MessageKey.key == key))
            tr = db.scalar(
                select(Translation).where(
                    Translation.key_id == mk.id, Translation.language == "zh-CN"
                )
            )
            tr.target_template = _j(text)
            tr.status = "approved"
            tr.source_revision = 1
            tr.last_translator = "trans"
            tr.last_reviewer = "rev"
            db.add(
                ReviewRecord(
                    translation_id=tr.id,
                    key_id=mk.id,
                    language="zh-CN",
                    action="approved",
                    source_revision=1,
                    target_template=_j(text),
                    reviewer="rev",
                    comment="种子数据：页面样例确认通过",
                )
            )

        db.add(
            EventLog(
                actor="system",
                action="seed",
                target="init",
                detail="40 个 Save/Reset 核心键 + 4 个模板演示键；2 条 zh-CN 已审，其余为空",
            )
        )
        db.commit()
        print("seed: 完成（44 键 / 5 用户 / 2 页面；术语 Port 演示数据由 /api/term/demo-fixture 按需载入）")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
