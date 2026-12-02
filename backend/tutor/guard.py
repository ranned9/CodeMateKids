"""辅导输出校验：长度、儿童安全与隐私措辞。"""

from __future__ import annotations

from typing import Any

from backend.infra.errors import child_message_is_safe
from backend.tutor.engine import PERSONAL_TOKENS, is_diagnostic_text

MAX_MESSAGE_CHARS = 120


def child_text_issue(value: Any, max_chars: int = MAX_MESSAGE_CHARS) -> str | None:
    if not isinstance(value, str) or len(value) > max_chars or not child_message_is_safe(value):
        return "unsafe_reference"
    if is_diagnostic_text(value):
        return "diagnostic_claim"
    if any(token in value for token in PERSONAL_TOKENS):
        return "personal_info_request"
    return None
