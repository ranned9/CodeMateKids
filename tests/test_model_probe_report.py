"""离线报表的口径验收：降级、未询问与命中率必须按定义分开统计。"""

from __future__ import annotations

import json
from pathlib import Path

from scripts.model_probe_report import load_records, render, summarize


def _record(category: str, duration: int = 1000, revision: int = 1) -> dict:
    return {
        "event": "tutor_chat",
        "modelCategory": category,
        "modelSource": "model" if category == "model" else "mock",
        "modelRevision": revision,
        "durationMs": duration,
        "appVersion": "0.1.0",
    }


def test_hit_rate_excludes_turns_that_never_asked_the_model() -> None:
    records = [
        _record("model", 800),
        _record("model", 1200),
        _record("invalid_response", 3000),
        _record("mock"),
        _record("mock"),
        _record("unconfigured"),
    ]
    summary = summarize(records)
    assert summary["turns"] == 6
    assert summary["modelTurns"] == 3, "mock 与 unconfigured 不进分母"
    assert summary["modelHits"] == 2
    assert summary["hitRate"] == 0.667
    assert summary["degraded"] == {"invalid_response": 1}
    assert summary["notAsked"] == 3
    assert summary["notAskedBreakdown"] == {"mock": 2, "unconfigured": 1}


def test_summary_handles_an_empty_log() -> None:
    summary = summarize([])
    assert summary["turns"] == 0
    assert summary["hitRate"] is None
    assert summary["durationP50"] is None
    assert "没有找到 tutor_chat 记录" in render(summary, Path("run.jsonl"))


def test_duration_percentiles_cover_asked_turns_only() -> None:
    records = [
        _record("model", 100),
        _record("model", 200),
        _record("model", 300),
        _record("timeout", 9000),
        _record("mock", 5),
    ]
    summary = summarize(records)
    assert summary["modelTurns"] == 4
    assert summary["durationP50"] == 300, "mock 轮的 5ms 若被计入，中位数会变成 200"
    assert summary["durationP95"] == 9000
    assert summary["degraded"] == {"timeout": 1}


def test_load_records_skips_broken_and_foreign_lines(tmp_path) -> None:
    path = tmp_path / "run.jsonl"
    lines = [
        json.dumps(_record("model"), ensure_ascii=False),
        '{"event":"tutor_chat","modelCategory":"mod',  # 并发追加时的半行
        json.dumps({"event": "speech_recognize"}, ensure_ascii=False),
        "",
        json.dumps(_record("endpoint"), ensure_ascii=False),
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    records = load_records(path)
    assert [item["modelCategory"] for item in records] == ["model", "endpoint"]


def test_load_records_returns_empty_for_a_missing_file(tmp_path) -> None:
    assert load_records(tmp_path / "absent.jsonl") == []
