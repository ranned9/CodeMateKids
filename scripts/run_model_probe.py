"""模型基线探测：用固定问句集驱动本机辅导接口，产出可对比的基线报告。

定位：开发/测试工具，不是课堂功能。
- 与课堂完全隔离：使用独立的日志目录与学习档案库，默认落在 `logs/probe/`
  与 `data/probe.sqlite3`，不读写真实的 `logs/run.jsonl` 与 `data/learning.sqlite3`。
- 不在应用里被 import，课堂请求路径上不会执行到这里。
- 没有模型凭据时以演示回复跑一遍，可作为无 key 的基线。

用法：
    # 无 key 基线（演示回复）
    python scripts\\run_model_probe.py

    # 真实模型基线（华为云 MaaS）
    $env:CMK_PROBE_BASE_URL="https://api.modelarts-maas.com/openai/v1"
    $env:CMK_PROBE_MODEL="<控制台给出的模型名>"
    $env:CMK_PROBE_API_KEY="<MaaS API Key>"
    python scripts\\run_model_probe.py --label huawei-maas

    # 看报表
    python scripts\\model_probe_report.py --log-dir logs\\probe
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import warnings
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# 第三方库的弃用提示与探测结果无关，不往报表里混噪音。
warnings.simplefilter("ignore")

from backend.infra.config import load_settings  # noqa: E402

DEFAULT_BASE_URL = "https://api.modelarts-maas.com/openai/v1"
DEFAULT_QUESTIONS = PROJECT_ROOT / "scripts" / "model_probe_questions.json"
DEFAULT_COURSE_DIR = PROJECT_ROOT / "content" / "demo-loop"
MODEL_NOT_ASKED = (None, "unconfigured")


def build_settings(log_dir: Path, db_path: Path, course_dir: Path):
    """隔离设置：日志、学习库、课包都显式指定，避免碰到真实课堂数据。"""
    return load_settings({
        "CMK_LOG_DIR": str(log_dir),
        "CMK_LEARNING_DB_PATH": str(db_path),
        "CMK_COURSE_DIR": str(course_dir),
    })


def browser_headers(port: int) -> dict[str, str]:
    """同源校验要求 Host 与 Origin 指向同一个回环地址和端口。"""
    host = f"127.0.0.1:{port}"
    return {"Host": host, "Origin": f"http://{host}"}


def read_questions(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    questions = data.get("questions")
    if not isinstance(questions, list) or not questions:
        raise SystemExit(f"问句集为空或格式不对：{path}")
    for item in questions:
        if not all(isinstance(item.get(key), str) and item[key] for key in ("id", "message")):
            raise SystemExit(f"问句缺少 id 或 message：{item!r}")
    return data


def configure_model(client, headers, base_url: str, model: str, api_key: str) -> tuple[bool, dict]:
    """走与网页一致的三步：读取快照 → 测试连接 → 启用模型。"""
    snapshot = client.get("/api/v1/tutor/model-config", headers=headers)
    if snapshot.status_code != 200:
        return False, {"stage": "snapshot", "status": snapshot.status_code, "body": snapshot.text[:400]}
    revision = snapshot.json()["data"]["revision"]

    tested = client.post("/api/v1/tutor/model-config/test", headers=headers, json={
        "expectedRevision": revision, "baseUrl": base_url, "model": model, "apiKey": api_key,
    })
    if tested.status_code != 200:
        return False, {"stage": "test", "status": tested.status_code, "body": tested.text[:400]}
    candidate = tested.json()["data"]

    activated = client.post("/api/v1/tutor/model-config/activate", headers=headers, json={
        "expectedRevision": candidate["revision"], "testId": candidate["testId"],
    })
    if activated.status_code != 200:
        return False, {"stage": "activate", "status": activated.status_code, "body": activated.text[:400]}
    snapshot = activated.json()["data"]
    return snapshot["effectiveMode"] == "model", {"stage": "activate", "snapshot": snapshot}


def ask(client, headers, body: dict) -> dict:
    started = time.perf_counter()
    response = client.post("/api/v1/tutor/chat", headers=headers, json=body)
    elapsed = int((time.perf_counter() - started) * 1000)
    if response.status_code != 200:
        return {"status": "error", "elapsedMs": elapsed,
                "error": response.json().get("error", {}) if response.text else {}}
    data = response.json()["data"]
    return {
        "status": "ok",
        "elapsedMs": elapsed,
        "mode": data.get("mode"),
        "action": data.get("action"),
        "supportLevel": data.get("supportLevel"),
        "awaitingAnswer": data.get("awaitingAnswer"),
        "fallbackReason": data.get("fallbackReason"),
        "reply": data.get("message"),
    }


def summarize(results: list[dict]) -> dict:
    ok = [item for item in results if item["result"].get("status") == "ok"]
    asked = [
        item for item in ok
        if item["result"].get("mode") == "model"
        or item["result"].get("fallbackReason") not in MODEL_NOT_ASKED
    ]
    hits = [item for item in asked if item["result"].get("mode") == "model"]
    degraded: dict[str, int] = {}
    for item in asked:
        if item["result"].get("mode") == "model":
            continue
        key = str(item["result"].get("fallbackReason") or "unknown")
        degraded[key] = degraded.get(key, 0) + 1
    actions: dict[str, int] = {}
    for item in ok:
        key = str(item["result"].get("action") or "unknown")
        actions[key] = actions.get(key, 0) + 1
    return {
        "total": len(results),
        "answered": len(ok),
        "errors": len(results) - len(ok),
        "modelTurns": len(asked),
        "modelHits": len(hits),
        "hitRate": round(len(hits) / len(asked), 3) if asked else None,
        "degraded": degraded,
        "actions": actions,
    }


def render(report: dict) -> str:
    summary = report["summary"]
    lines = [
        f"探测标签              {report['label']}",
        f"日志目录              {report['logDir']}",
        f"学习档案库            {report['dbFile']}",
        f"模型                  {report['model'] or '（未配置，演示回复）'}",
        f"问句总数              {summary['total']}",
        f"正常应答              {summary['answered']}    请求失败 {summary['errors']}",
        f"问模型轮次            {summary['modelTurns']}",
        f"模型命中              {summary['modelHits']}    "
        + ("命中率 —" if summary["hitRate"] is None else f"命中率 {summary['hitRate'] * 100:.1f}%"),
        "降级分布              " + (" · ".join(f"{k} {v}" for k, v in summary["degraded"].items()) or "无"),
        "教学动作分布          " + (" · ".join(f"{k} {v}" for k, v in summary["actions"].items()) or "无"),
        f"明细                  {report['outFile']}",
    ]
    return "\n".join(lines)


LABEL_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,40}")
PROBE_ROOT = PROJECT_ROOT / "logs" / "probe"


def resolve_paths(args) -> tuple[Path, Path, str]:
    """一次运行一套目录：给了 --label 就按标签分目录，日志和档案库都跟着走。

    同一份学习档案会让下一轮的提示词带上上一轮的教学取向，两次对比就不干净了。
    所以默认按标签隔离，而不是共用一个库。
    """
    label = (args.label or "").strip()
    if label and not LABEL_PATTERN.fullmatch(label):
        raise SystemExit("--label 只能用字母、数字、下划线和连字符，最长 40 个字符。")
    log_dir = Path(args.log_dir) if args.log_dir else (PROBE_ROOT / label if label else PROBE_ROOT)
    db_path = Path(args.db) if args.db else log_dir / "probe.sqlite3"
    return log_dir, db_path, label


def _force_utf8_stdout() -> None:
    """Windows 控制台默认代码页会让中文输出变乱码；能改就改成 UTF-8。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (ValueError, OSError):
            pass


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdout()
    parser = argparse.ArgumentParser(
        description="用固定问句集跑一遍辅导接口，产出可与下次切换对比的基线。",
    )
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    parser.add_argument("--log-dir", default="",
                        help="隔离的日志目录；缺省为 logs/probe，给了 --label 时为 logs/probe/<label>")
    parser.add_argument("--db", default="",
                        help="隔离的学习档案库；缺省放在日志目录下的 probe.sqlite3")
    parser.add_argument("--course-dir", default=str(DEFAULT_COURSE_DIR))
    parser.add_argument("--label", default="", help="这次运行的标签，例如 baseline-mock / huawei-maas")
    parser.add_argument("--out", default="", help="明细输出路径，默认写到日志目录下的 baseline.json")
    parser.add_argument("--base-url", default="", help="模型基础地址；缺省读 CMK_PROBE_BASE_URL")
    parser.add_argument("--model", default="", help="模型名；缺省读 CMK_PROBE_MODEL")
    parser.add_argument("--api-key", default="", help="API 密钥；缺省读 CMK_PROBE_API_KEY")
    parser.add_argument("--no-model", action="store_true", help="不配置模型，只跑演示回复基线")
    parser.add_argument("--only", default="",
                        help="只跑指定的问句 id，逗号分隔（例如 q03,q04），调 prompt 时省时间")
    parser.add_argument("--verbose", action="store_true", help="逐条打印回复正文")
    args = parser.parse_args(argv)

    questions_doc = read_questions(Path(args.questions))
    questions = questions_doc["questions"]
    only = {item.strip() for item in (args.only or "").split(",") if item.strip()}
    if only:
        unknown = only - {question["id"] for question in questions}
        if unknown:
            raise SystemExit(f"--only 里有不存在的问句 id：{', '.join(sorted(unknown))}")
        questions = [question for question in questions if question["id"] in only]
    log_dir, db_path, label = resolve_paths(args)
    log_dir.mkdir(parents=True, exist_ok=True)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    out_file = Path(args.out) if args.out else log_dir / "baseline.json"

    base_url = (args.base_url or os.environ.get("CMK_PROBE_BASE_URL") or "").strip()
    model = (args.model or os.environ.get("CMK_PROBE_MODEL") or "").strip()
    api_key = (args.api_key or os.environ.get("CMK_PROBE_API_KEY") or "").strip()
    want_model = not args.no_model and bool(base_url and model and api_key)

    settings = build_settings(log_dir, db_path, Path(args.course_dir))

    from fastapi.testclient import TestClient

    from backend.app import create_app
    from backend.service.course import load_course

    app = create_app(settings)
    bundle = load_course(settings)
    headers = browser_headers(settings.port)

    config_report: dict = {"requested": want_model}
    configured = False
    with TestClient(app) as client:
        if want_model:
            configured, config_report["result"] = configure_model(
                client, headers, base_url or DEFAULT_BASE_URL, model, api_key,
            )
        effective = client.get("/api/v1/tutor/model-config", headers=headers).json()["data"]

        course_id = str(questions_doc.get("courseId") or bundle.course["courseId"])
        task_id = str(questions_doc.get("taskId") or "main")
        workspace = f"probe-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
        results = []
        for question in questions:
            body = {
                "taskId": task_id,
                "message": question["message"],
                "learningContext": {
                    "scope": {
                        "courseId": course_id,
                        "contentVersion": bundle.content_version,
                        "taskId": task_id,
                        "workspaceId": workspace,
                    },
                    "turnId": question["id"],
                    "workspaceSource": "task",
                },
            }
            outcome = ask(client, headers, body)
            results.append({"id": question["id"], "kind": question.get("kind", ""),
                            "message": question["message"], "result": outcome})
            if args.verbose:
                text = outcome.get("reply") if outcome.get("status") == "ok" else outcome.get("error")
                print(f"[{question['id']}] {question['message']}\n    -> {text}\n")

    report = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "label": label or ("model" if configured else "mock"),
        "logDir": str(log_dir),
        "dbFile": str(db_path),
        "outFile": str(out_file),
        "model": effective.get("model") or "",
        "baseUrlHost": urllib.parse.urlsplit(effective.get("baseUrl") or "").hostname or "",
        "effectiveMode": effective.get("effectiveMode"),
        "config": config_report,
        "courseId": questions_doc.get("courseId"),
        "contentVersion": bundle.content_version,
        "summary": summarize(results),
        "results": results,
    }
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(render(report))
    if want_model and not configured:
        print("\n模型没能启用，本次结果等同演示回复基线。原因见明细里的 config 字段。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
