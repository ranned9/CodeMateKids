"""跨层共享的标识符与内容版本正则。

字符串形式给 pydantic 的 `Field(pattern=...)`，编译形式给运行时校验。
两者从同一份字符串派生，改一处两层同时生效。
"""

from __future__ import annotations

import re

IDENTIFIER_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
IDENTIFIER_RE = re.compile(IDENTIFIER_PATTERN)

CONTENT_VERSION_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
CONTENT_VERSION_RE = re.compile(CONTENT_VERSION_PATTERN)
