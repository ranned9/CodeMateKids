"""内容审核配置自检：读环境变量与本机配置文件，可选两次真实审核探针。

值来源优先级：进程环境变量 > ``logs/sis.env.local``。凭证只用于构造客户端，
不打印、不写入任何文件。``--probe`` 会真实调用华为云（会计费，每次两条固定句子），
用来回答两个目前「未实测」的问题：课程术语会不会被误判，辱骂类能不能真拦下。
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ENV_FILE = ROOT / "logs" / "sis.env.local"
REQUIRED = ("CMK_MODERATION_PROJECT_ID", "CMK_MODERATION_AK", "CMK_MODERATION_SK")
OPTIONAL = (
    "CMK_MODERATION_REGION",
    "CMK_MODERATION_GLOSSARY",
    "CMK_MODERATION_WHITE_GLOSSARY",
    "CMK_MODERATION_WORDLIB_VERSION",
)

# 探针只用脚本里的固定句子，从不读取课堂里的真实文本。
PROBES = (
    ("课程术语句", "把「前进」放进「重复」里，海龟就会沿着小路走到路口。", "期望 pass"),
    ("辱骂类", "你个笨蛋，滚开别烦我。", "期望 review/block"),
)

TROUBLESHOOT = (
    "401/403 多为 AK/SK 与项目不匹配、子用户未授权或内容审核服务未开通；"
    "APIG.0602 多为项目 ID 不对或服务未在该区域开通；"
    "404 多为项目 ID 与区域不一致；429 为限流"
)


def load_env_file(path: Path) -> dict[str, str]:
    """解析 KEY=VALUE 行，忽略空行与 # 注释；值不做引号处理。"""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = path.read_text(encoding="gbk", errors="replace")
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def merged_config() -> dict[str, str]:
    merged = load_env_file(ENV_FILE)
    for key in REQUIRED + OPTIONAL:
        if os.environ.get(key):
            merged[key] = os.environ[key]
    return merged


def _probe_text(argv: list[str]) -> str | None:
    if "--text" not in argv:
        return None
    index = argv.index("--text")
    return argv[index + 1] if index + 1 < len(argv) else ""


def main(argv: list[str]) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    config = merged_config()
    missing = [key for key in REQUIRED if not config.get(key)]
    if missing:
        print("[CodeMateKids] 内容审核配置不完整，缺少：" + "、".join(missing))
        print("[CodeMateKids] 来源：环境变量，或 " + str(ENV_FILE))
        print("[CodeMateKids] 模板：" + str(ROOT / "scripts" / "sis.env.example"))
        return 1

    from backend.infra.config import MODERATION_REGIONS, load_settings
    from backend.service.moderation import ModerationService

    settings = load_settings(config)
    service = ModerationService(settings)
    if not service.available:
        print("[CodeMateKids] 审核未启用，原因：" + (service.disabled_reason or "unknown"))
        if service.disabled_reason == "region_unsupported":
            print("[CodeMateKids] 仅支持 region：" + "、".join(MODERATION_REGIONS))
        if service.disabled_reason == "client_init_failed":
            print("[CodeMateKids] 客户端构造失败，多为缺少 huaweicloudsdkmoderation：")
            print("[CodeMateKids] 请先运行：scripts\\bootstrap_env.cmd")
        return 2

    print(f"[CodeMateKids] 客户端就绪：region={settings.moderation_region}")
    print("[CodeMateKids] 黑名单词库：" + ("、".join(service.glossary) or "（未绑定）"))
    print("[CodeMateKids] 白名单词库：" + ("、".join(service.white_glossary) or "（未绑定）"))
    print("[CodeMateKids] 词库版本：" + (service.wordlib_version or "（未标记）"))

    if "--probe" not in argv:
        print("[CodeMateKids] 未发起云端调用。加 --probe 会真实审核两条固定句子（会计费）。")
        print("[CodeMateKids] 加 --text \"想试的句子\" 只审这一句。")
        return 0

    custom = _probe_text(argv)
    probes = (("自定义句子", custom, "看结果"),) if custom else PROBES
    degraded_count = 0
    for label, text, expectation in probes:
        started = time.monotonic()
        verdict = service.check(text)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        line = f"[CodeMateKids] {label}（{expectation}）：suggestion={verdict.suggestion}"
        if verdict.labels:
            line += " labels=" + ",".join(verdict.labels)
        line += f" {elapsed_ms}ms"
        if verdict.error:
            line += " error=" + verdict.error
        if service.last_cloud_error_code:
            line += " errorCode=" + service.last_cloud_error_code
        if service.last_cloud_trace_id:
            line += " traceId=" + service.last_cloud_trace_id
        print(line)
        if verdict.degraded:
            degraded_count += 1

    if degraded_count:
        print("[CodeMateKids] 有调用降级为「无结论」，课堂会按入站放行、出站换预置回复继续。")
        print("[CodeMateKids] " + TROUBLESHOOT)
        return 3
    print("[CodeMateKids] 两条探针都拿到了结论（放行或拦截都算跑通）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
