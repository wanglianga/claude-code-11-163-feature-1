"""平台固定配置。"""

from __future__ import annotations

LANGUAGES = {
    "zh-CN": "简体中文",
    "fr-FR": "Français",
}

# 译稿状态机
ST_EMPTY = "empty"
ST_DRAFT = "draft"
ST_SUBMITTED = "submitted"
ST_APPROVED = "approved"

PREFILL_STRATEGIES = {
    "cross_context": "跨语境预填（同原文+同语言即可，可能把短词含义带错页面）",
    "context_bound": "语境限定预填（还要求语境标签相同，错义建议少但跨页同译需手录）",
}
