"""辅导共用词表：动作清单、个人隐私词与能力诊断禁用措辞。

决策（错因分级与提示阶梯）随 `/tutor/hints` 一起下线，
这里只保留对话路径仍在使用的常量和判定。
"""

from __future__ import annotations

TUTOR_ACTIONS = (
    "ask_question",
    "hint",
    "point_to_block",
    "show_execution",
    "analogy",
    "break_down",
    "explain",
    "offer_variant",
)

PERSONAL_TOKENS = ("密码", "住址", "家庭地址", "电话", "手机号", "联系方式", "学校", "班级", "身份证")


def is_diagnostic_text(text: str) -> bool:
    tokens = ("你不会", "已掌握", "已经掌握", "不擅长", "能力不足", "学习障碍", "做不好")
    return any(token in text for token in tokens)
