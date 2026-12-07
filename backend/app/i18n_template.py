"""消息模板解析、校验与渲染（本题固定规则，不调用任何翻译服务）。

模板以 JSON 形式输入：
- 普通消息：JSON 字符串，如 "Hello, {name}"
- 复数消息：仅含 countVar / one / other 三个字段的对象，例如
  {"countVar": "count", "one": "You have 1 item", "other": "You have {count} items"}

规则：
1. 花括号只表示具名占位符；未闭合、变量名非法、孤立右花括号一律拒绝，不支持转义。
2. 复数消息两个分支都必填，且不允许嵌套分支（分支值必须是字符串）。
3. 译稿每个分支的占位符“名称 + 出现次数”必须与对应原文分支完全一致。
4. 渲染只替换已声明变量；缺变量直接抛错，绝不输出 undefined，也不静默吞字。
5. 渲染结果是纯文本字符串，不做任何 HTML 解释/执行。
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

_VAR_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PLURAL_FIELDS = ("countVar", "one", "other")


class TemplateError(ValueError):
    """模板结构或占位符非法。"""


class RenderError(ValueError):
    """渲染期错误（缺变量、count 非非负整数等）。"""


def _scan_placeholders(text: str) -> list[str]:
    """返回文本中按出现顺序排列的占位符名；非法结构直接拒绝。"""
    names: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "}":
            raise TemplateError("存在未配对的右花括号 '}'，花括号只能用于具名占位符且不支持转义")
        if ch != "{":
            i += 1
            continue
        close = text.find("}", i + 1)
        if close == -1:
            raise TemplateError("存在未闭合的花括号 '{'，具名占位符必须写成 {变量名}")
        name = text[i + 1:close]
        if not name or not _VAR_RE.match(name):
            raise TemplateError(
                f"非法占位符名 {{{name}}}：变量名须匹配 [A-Za-z_][A-Za-z0-9_]*"
            )
        names.append(name)
        i = close + 1
    return names


def placeholder_counts(text: str) -> dict[str, int]:
    return dict(Counter(_scan_placeholders(text)))


def parse_template(raw: Any) -> dict[str, Any]:
    """把外部输入解析为规范化结构：
    普通: {"type": "plain", "text": str, "placeholders": {name: count}}
    复数: {"type": "plural", "count_var": str, "branches": {"one": {...}, "other": {...}}}
    """
    if isinstance(raw, str):
        # 字符串本身可能是 JSON 编码后的字符串，调用方通常已 json.loads；此处兼容直接传入。
        return {
            "type": "plain",
            "text": raw,
            "placeholders": placeholder_counts(raw),
        }
    if isinstance(raw, dict):
        keys = set(raw.keys())
        missing = [f for f in PLURAL_FIELDS if f not in raw]
        extra = sorted(keys - set(PLURAL_FIELDS))
        if missing or extra:
            bits = []
            if missing:
                bits.append(f"缺少字段 {missing}")
            if extra:
                bits.append(f"不允许的额外字段 {extra}（禁止嵌套分支）")
            raise TemplateError("复数消息对象只能包含 countVar/one/other：" + "；".join(bits))
        count_var = raw["countVar"]
        if not isinstance(count_var, str) or not _VAR_RE.match(count_var):
            raise TemplateError("countVar 必须是合法变量名字符串")
        branches: dict[str, dict[str, Any]] = {}
        for branch in ("one", "other"):
            text = raw[branch]
            if not isinstance(text, str):
                raise TemplateError(f"复数分支 {branch} 必须是字符串，不允许嵌套对象/分支")
            branches[branch] = {
                "text": text,
                "placeholders": placeholder_counts(text),
            }
        return {"type": "plural", "count_var": count_var, "branches": branches}
    raise TemplateError("模板必须是 JSON 字符串或 countVar/one/other 对象")


def canonical_json(raw: Any) -> str:
    """解析通过后以稳定 JSON 文本落库。"""
    parse_template(raw)
    return json.dumps(raw, ensure_ascii=False, sort_keys=False)


def validate_against_source(source_raw: Any, target_raw: Any) -> None:
    """校验译稿结构与占位符是否与原文逐分支一致，不一致抛 TemplateError。"""
    src = parse_template(source_raw)
    tgt = parse_template(target_raw)
    if src["type"] != tgt["type"]:
        raise TemplateError(
            f"译稿类型必须与原文一致：原文为 {src['type']}，译稿为 {tgt['type']}"
        )
    if src["type"] == "plain":
        _assert_same_placeholders(
            src["placeholders"], tgt["placeholders"], "普通消息"
        )
        return
    if src["count_var"] != tgt["count_var"]:
        raise TemplateError(
            f"译稿 countVar 必须与原文一致：原文 {src['count_var']!r}，译稿 {tgt['count_var']!r}"
        )
    for branch in ("one", "other"):
        _assert_same_placeholders(
            src["branches"][branch]["placeholders"],
            tgt["branches"][branch]["placeholders"],
            f"复数分支 {branch}",
        )


def _assert_same_placeholders(
    src_counts: dict[str, int], tgt_counts: dict[str, int], where: str
) -> None:
    src_names = set(src_counts)
    tgt_names = set(tgt_counts)
    missing = sorted(src_names - tgt_names)
    extra = sorted(tgt_names - src_names)
    if missing:
        raise TemplateError(f"{where}缺少占位符 {missing}（名称与出现次数须与原文完全一致）")
    if extra:
        raise TemplateError(f"{where}出现原文没有的占位符 {extra}（名称与出现次数须与原文完全一致）")
    diff = [name for name in sorted(src_names) if src_counts[name] != tgt_counts[name]]
    if diff:
        details = ", ".join(
            f"{name}: 原文 {src_counts[name]} 次 / 译稿 {tgt_counts[name]} 次" for name in diff
        )
        raise TemplateError(f"{where}占位符出现次数不一致：{details}")


def _substitute(text: str, variables: dict[str, Any], required: dict[str, int]) -> str:
    missing = sorted(name for name in required if name not in variables or variables[name] is None)
    if missing:
        raise RenderError(f"缺少示例变量：{missing}")
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch != "{":
            out.append(ch)
            i += 1
            continue
        close = text.find("}", i + 1)
        name = text[i + 1:close]
        value = variables[name]
        if isinstance(value, bool):
            # bool 是 int 的子类，但业务变量不应被静默当作布尔文本。
            out.append("true" if value else "false")
        else:
            out.append(str(value))
        i = close + 1
    return "".join(out)


def render(raw: Any, variables: dict[str, Any] | None = None) -> str:
    """按示例变量渲染纯文本；变量缺失或 count 非法时抛 RenderError。"""
    tpl = parse_template(raw)
    variables = variables or {}
    if tpl["type"] == "plain":
        return _substitute(tpl["text"], variables, tpl["placeholders"])

    count_var = tpl["count_var"]
    if count_var not in variables or variables[count_var] is None:
        raise RenderError(f"缺少数量变量 {count_var!r}，它必须是非负整数")
    count = variables[count_var]
    if isinstance(count, bool) or not isinstance(count, int):
        raise RenderError(f"数量变量 {count_var!r} 必须是非负整数，收到 {count!r}")
    if count < 0:
        raise RenderError(f"数量变量 {count_var!r} 必须是非负整数，收到 {count}")
    branch = "one" if count == 1 else "other"
    node = tpl["branches"][branch]
    return _substitute(node["text"], variables, node["placeholders"])
