"""离线统计脚本：读脱敏运行日志，输出模型命中率与降级分布。

定位：这是给开发/测试人员看的命令行报表，不是课堂界面。
- 只读已经存在的 `run.jsonl`，不写日志目录、不改任何运行状态。
- 不 import `backend.*`，只用标准库；课堂请求路径上不会执行到这里。
- 学生上课时在另一个终端运行，与课堂互不影响。

用法：
    python scripts\\model_probe_report.py
    python scripts\\model_probe_report.py --log-dir logs\\probe
    python scripts\\model_probe_report.py --log-dir logs --json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TUTOR_EVENT = "tutor_chat"

# 与 backend/service/tutor_turn.py 的 modelCategory 取值对应：
#   model        这一轮真的走通了模型
#   mock        这一轮根本没问模型（社交寒暄、本地教学回复直接命中）
#   unconfigured 系统没配置模型
#   其他         问了模型但降级了（invalid_response / timeout / endpoint / ...）
MODEL_HIT = "model"
NOT_ASKED = ("mock", "unconfigured")


def load_records(path: Path) -> list[dict]:
    """逐行解析日志；课堂正在追加时最后一行可能只有半截 JSON，跳过即可。"""
    if not path.exists():
        return []
    records: list[dict] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and record.get("event") == TUTOR_EVENT:
            records.append(record)
    return records


def _percentile(values: list[int], ratio: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round((len(ordered) - 1) * ratio)))
    return ordered[index]


def summarize(records: list[dict]) -> dict:
    asked = [item for item in records if item.get("modelCategory") not in NOT_ASKED]
    hits = [item for item in asked if item.get("modelCategory") == MODEL_HIT]
    degraded = Counter(
        str(item.get("modelCategory") or "unknown")
        for item in asked
        if item.get("modelCategory") != MODEL_HIT
    )
    not_asked = Counter(
        str(item.get("modelCategory") or "unknown")
        for item in records
        if item.get("modelCategory") in NOT_ASKED
    )
    durations = [int(item.get("durationMs") or 0) for item in asked]
    return {
        "turns": len(records),
        "modelTurns": len(asked),
        "modelHits": len(hits),
        "hitRate": round(len(hits) / len(asked), 3) if asked else None,
        "degraded": dict(degraded.most_common()),
        "notAsked": len(records) - len(asked),
        "notAskedBreakdown": dict(not_asked.most_common()),
        "durationP50": _percentile(durations, 0.5),
        "durationP95": _percentile(durations, 0.95),
        "revisions": len({str(item.get("modelRevision", "")) for item in records}),
        "appVersions": dict(Counter(str(item.get("appVersion", "")) for item in records).most_common()),
    }


def render(summary: dict, log_file: Path) -> str:
    if not summary["turns"]:
        return (
            f"模型辅导报表  {log_file}\n"
            "没有找到 tutor_chat 记录。先跑一轮课堂对话，或检查 --log-dir 是否指向正确的日志目录。"
        )
    hit_rate = "—" if summary["hitRate"] is None else f"{summary['hitRate'] * 100:.1f}%"
    degraded = " · ".join(f"{name} {count}" for name, count in summary["degraded"].items()) or "无"
    not_asked = " · ".join(
        f"{name} {count}" for name, count in summary["notAskedBreakdown"].items()
    ) or "无"
    durations = (
        "—" if summary["durationP50"] is None
        else f"{summary['durationP50']}ms / {summary['durationP95']}ms"
    )
    return "\n".join([
        f"模型辅导报表  {log_file}",
        f"累计对话轮次        {summary['turns']}",
        f"问模型轮次          {summary['modelTurns']}",
        f"模型命中            {summary['modelHits']}    命中率 {hit_rate}",
        f"降级分布            {degraded}",
        f"未询问轮次          {summary['notAsked']}    （{not_asked}）",
        f"耗时 p50 / p95      {durations}",
        f"模型配置修订数      {summary['revisions']}",
    ])


def _force_utf8_stdout() -> None:
    """Windows 控制台默认代码页会让中文报表变乱码；能改就改成 UTF-8。"""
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
        description="离线统计 tutor_chat 日志，输出模型命中率与降级分布。不参与运行时。",
    )
    parser.add_argument("--log-dir", default=str(PROJECT_ROOT / "logs"),
                        help="日志目录；默认项目 logs/，基线探测可用 logs/probe")
    parser.add_argument("--json", action="store_true", help="改为输出 JSON，便于两次运行比对")
    args = parser.parse_args(argv)

    log_file = Path(args.log_dir) / "run.jsonl"
    records = load_records(log_file)
    summary = summarize(records)
    if args.json:
        print(json.dumps({"logFile": str(log_file), **summary}, ensure_ascii=False, indent=2))
    else:
        print(render(summary, log_file))
    return 0


if __name__ == "__main__":
    sys.exit(main())
