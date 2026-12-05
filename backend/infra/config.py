"""读取启动配置。网页模型配置由运行时存储单独管理。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

BASE_DIR = Path(__file__).resolve().parents[2]

APP_VERSION = "0.1.0"
EXPECTED_PYTHON = "3.12"

SIS_REGION_ENDPOINTS: dict[str, str] = {
    "cn-north-4": "sis-ext.cn-north-4.myhuaweicloud.com",
    "cn-east-3": "sis-ext.cn-east-3.myhuaweicloud.com",
}
SIS_DEFAULT_REGION = "cn-north-4"
SIS_DEFAULT_TTS_VOICE = "chinese_huaxiaorui_common"

# 内容审核 Moderation 的可用区域，只收 SDK 明确支持的值；未列出的按 region_unsupported 停用。
MODERATION_REGIONS: tuple[str, ...] = (
    "cn-north-4",
    "cn-east-3",
    "cn-north-1",
    "cn-southwest-2",
    "ap-southeast-3",
)
MODERATION_DEFAULT_REGION = "cn-north-4"


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    run_wall_ms: int
    run_memory_mb: int
    run_output_bytes: int
    run_recursion_depth: int
    tutor_timeout_ms: int
    course_dir: Path
    log_dir: Path
    app_version: str = APP_VERSION
    learning_db_path: Path = BASE_DIR / "data" / "learning.sqlite3"
    practice_enabled: bool = True
    practice_timeout_ms: int = 10000
    sis_region: str = SIS_DEFAULT_REGION
    sis_project_id: str = ""
    sis_ak: str = ""
    sis_sk: str = ""
    sis_tts_voice: str = SIS_DEFAULT_TTS_VOICE
    moderation_region: str = MODERATION_DEFAULT_REGION
    moderation_project_id: str = ""
    moderation_ak: str = ""
    moderation_sk: str = ""
    moderation_glossary: tuple[str, ...] = ()
    moderation_white_glossary: tuple[str, ...] = ()
    moderation_wordlib_version: str = ""
    # 部署期模型覆盖：三项齐全才生效，优先于网页配置；网页只读展示。
    model_base_url: str = ""
    model_name: str = ""
    model_api_key: str = ""


def _int_env(env: Mapping[str, str], name: str, default: int, minimum: int = 1) -> int:
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    if value < minimum:
        return default
    return value


def _list_env(env: Mapping[str, str], name: str) -> tuple[str, ...]:
    """逗号分隔的名单型环境变量；空值视为未配置。"""
    raw = (env.get(name) or "").strip()
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    source = os.environ if env is None else env

    host = (source.get("CMK_HOST") or "127.0.0.1").strip()
    port = _int_env(source, "CMK_PORT", 8000)

    course_dir_raw = (source.get("CMK_COURSE_DIR") or "content/demo-loop").strip()
    course_dir = Path(course_dir_raw)
    if not course_dir.is_absolute():
        course_dir = BASE_DIR / course_dir

    log_dir_raw = (source.get("CMK_LOG_DIR") or "logs").strip()
    log_dir = Path(log_dir_raw)
    if not log_dir.is_absolute():
        log_dir = BASE_DIR / log_dir

    learning_db_path = BASE_DIR / (source.get("CMK_LEARNING_DB_PATH") or "data/learning.sqlite3")

    sis_region = (source.get("CMK_SIS_REGION") or SIS_DEFAULT_REGION).strip() or SIS_DEFAULT_REGION
    moderation_region = (
        (source.get("CMK_MODERATION_REGION") or MODERATION_DEFAULT_REGION).strip() or MODERATION_DEFAULT_REGION
    )
    practice_flag = (source.get("CMK_PRACTICE_ENABLED") or "1").strip().lower()

    return Settings(
        host=host,
        port=port,
        run_wall_ms=_int_env(source, "CMK_RUN_WALL_MS", 3000, 100),
        run_memory_mb=_int_env(source, "CMK_RUN_MEMORY_MB", 128, 16),
        run_output_bytes=_int_env(source, "CMK_RUN_OUTPUT_BYTES", 16384, 256),
        run_recursion_depth=_int_env(source, "CMK_RUN_RECURSION_DEPTH", 200, 10),
        tutor_timeout_ms=_int_env(source, "CMK_TUTOR_TIMEOUT_MS", 8000, 500),
        course_dir=course_dir,
        log_dir=log_dir,
        learning_db_path=learning_db_path,
        practice_enabled=practice_flag not in ("0", "false", "off", "no"),
        practice_timeout_ms=_int_env(source, "CMK_PRACTICE_TIMEOUT_MS", 10000, 1000),
        sis_region=sis_region,
        sis_project_id=(source.get("CMK_SIS_PROJECT_ID") or "").strip(),
        sis_ak=(source.get("CMK_SIS_AK") or "").strip(),
        sis_sk=(source.get("CMK_SIS_SK") or "").strip(),
        sis_tts_voice=(source.get("CMK_SIS_TTS_VOICE") or "").strip() or SIS_DEFAULT_TTS_VOICE,
        moderation_region=moderation_region,
        moderation_project_id=(source.get("CMK_MODERATION_PROJECT_ID") or "").strip(),
        moderation_ak=(source.get("CMK_MODERATION_AK") or "").strip(),
        moderation_sk=(source.get("CMK_MODERATION_SK") or "").strip(),
        moderation_glossary=_list_env(source, "CMK_MODERATION_GLOSSARY"),
        moderation_white_glossary=_list_env(source, "CMK_MODERATION_WHITE_GLOSSARY"),
        moderation_wordlib_version=(source.get("CMK_MODERATION_WORDLIB_VERSION") or "").strip(),
        model_base_url=(source.get("CMK_MODEL_BASE_URL") or "").strip(),
        model_name=(source.get("CMK_MODEL_NAME") or "").strip(),
        model_api_key=(source.get("CMK_MODEL_API_KEY") or "").strip(),
    )


DEFAULT_SETTINGS = load_settings()
