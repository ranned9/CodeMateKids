"""出题与验题计时：四类来源题型各抽 N 道，输出 p50/p95 与发布情况。

用法（在仓库根目录，用启动 Demo 的同一个 Python 3.12）：

    python scripts/practice_bench.py                  # 每类 20 道，难度 1/2/3 轮换
    python scripts/practice_bench.py --runs 3         # 快速自检
    python scripts/practice_bench.py --difficulty 2   # 钉死一档难度
    python scripts/practice_bench.py --json logs/practice-bench.json

计时口径与 `practice_created` 日志一致：`elapsedMs` 是端到端耗时（含查重、编译与候选重试），
`verifyElapsedMs` 才是验题本身。详细方案 9.2.3 表 9-4 的「单题耗时」应按这两个字段
分别复核，不能拿端到端数字当验题耗时。

「发布」小于「样本」不一定是故障：走步题在难度 1–3 下能生成的不同路线本来就不到 20 条，
查重会先耗尽参数空间（接口返回 `PRACTICE_UNAVAILABLE`，不会重复出题）。这类短标本脚本照实
打印，默认不算失败；加 `--require-full` 才按「必须出满」退出 1。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.infra.config import load_settings  # noqa: E402
from backend.service.course import load_course  # noqa: E402
from backend.service.practice_agent import PracticeUnavailable, build_practice  # noqa: E402

# 来源题 → 显示名。演示课包的四道阶梯题各练一类能力，正好对应表 9-4 的四行。
SOURCES: tuple[tuple[str, str], ...] = (
    ("main", "循环走步"),
    ("transfer-square", "正方形/长方形"),
    ("branch-crossroad", "路口分支"),
    ("branch-obstacle", "避障绕行"),
)

DIFFICULTY_CYCLE: tuple[int, ...] = (1, 2, 3)


@dataclass
class Sample:
    """一次出题：两条耗时分开记，别把端到端当验题。"""

    difficulty: int
    family: str
    origin: str
    elapsed_ms: int
    verify_ms: int
    runs: int
    attempts: int


@dataclass
class Track:
    """一道来源题的一次压测：样本、拒因与短标原因。"""

    task_id: str
    label: str
    samples: list[Sample] = field(default_factory=list)
    rejects: list[dict[str, Any]] = field(default_factory=list)

    @property
    def published(self) -> int:
        return len(self.samples)

    @property
    def attempted(self) -> int:
        return len(self.samples) + len(self.rejects)

    def reject_codes(self) -> Counter:
        codes: Counter = Counter()
        for item in self.rejects:
            for reason in item["rejects"]:
                codes[str(reason.get("code") or reason.get("stage") or "unknown")] += 1
        return codes


def _percentile(values: list[int], ratio: float) -> int:
    """最近秩法分位：样本量小的时候比插值更接近「第几慢的那一道」。"""
    if not values:
        return 0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(ratio * len(ordered)) - 1))
    return ordered[index]


def _settings(workdir: Path):
    """只借课程目录；日志与学习库都指到 workdir，避免污染本机档案。"""
    return load_settings(
        {
            "CMK_COURSE_DIR": str(ROOT / "content" / "demo-loop"),
            "CMK_LOG_DIR": str(workdir / "logs"),
            "CMK_LEARNING_DB_PATH": str(workdir / "learning.sqlite3"),
        }
    )


def bench_source(
    bundle,
    task_id: str,
    *,
    label: str,
    runs: int,
    difficulties: tuple[int, ...],
    seed_base: int,
) -> Track:
    """对一道来源题连续出 `runs` 道相似题，按「学生 + 来源题」累计查重。"""
    source_task = bundle.tasks[task_id]
    source_route = ((source_task.get("teaching") or {}).get("stageGoal") or {}).get("route")
    avoid: set[str] = set()
    previous = source_route
    track = Track(task_id=task_id, label=label)

    for index in range(runs):
        difficulty = difficulties[index % len(difficulties)]
        started = time.perf_counter()
        try:
            built = build_practice(
                bundle=bundle,
                source_task=source_task,
                difficulty=difficulty,
                practice_id=f"bench-{task_id}-{index:02d}",
                model_deps=None,
                seed=seed_base + index,
                avoid_routes=set(avoid),
                previous_route=previous,
            )
        except PracticeUnavailable as exc:
            track.rejects.append({"index": index, "difficulty": difficulty, "rejects": exc.rejects})
            continue
        elapsed_ms = int((time.perf_counter() - started) * 1000)

        task = built["task"]
        report = built["report"]
        route = ((task.get("teaching") or {}).get("stageGoal") or {}).get("route") or []
        avoid.add(str(task["practiceJudge"]["signature"]))
        previous = route or previous
        track.samples.append(
            Sample(
                difficulty=difficulty,
                family=str(task["practice"]["family"]),
                origin=str(built["origin"]),
                elapsed_ms=elapsed_ms,
                verify_ms=int(report.get("elapsedMs") or 0),
                runs=int(report.get("runs") or 0),
                attempts=int(built.get("attempts") or 1),
            )
        )
    return track


def render(tracks: list[Track], *, runs: int, difficulties: tuple[int, ...]) -> str:
    label = f"难度 {difficulties[0]}" if len(difficulties) == 1 else f"难度 {'/'.join(map(str, difficulties))} 轮换"
    lines = [
        f"口径：每类 {runs} 道 · {label} · "
        f"{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "| 来源题型 | 样本 | 发布 | 端到端 p50 / p95 (ms) | 验题 p50 / p95 (ms) | 单题 Worker 次数 |",
        "|---|---|---|---|---|---|",
    ]
    for track in tracks:
        elapsed = [item.elapsed_ms for item in track.samples]
        verify = [item.verify_ms for item in track.samples]
        workers = [item.runs for item in track.samples]
        avg_runs = (sum(workers) / len(workers)) if workers else 0.0
        lines.append(
            f"| {track.label} | {track.attempted} | {track.published} | "
            f"{_percentile(elapsed, 0.5)} / {_percentile(elapsed, 0.95)} | "
            f"{_percentile(verify, 0.5)} / {_percentile(verify, 0.95)} | {avg_runs:.1f} |"
        )
    elapsed_all = [item.elapsed_ms for track in tracks for item in track.samples]
    verify_all = [item.verify_ms for track in tracks for item in track.samples]
    runs_all = [item.runs for track in tracks for item in track.samples]
    lines.append(
        f"| **合计** | **{sum(track.attempted for track in tracks)}** | "
        f"**{sum(track.published for track in tracks)}** | "
        f"**{_percentile(elapsed_all, 0.5)} / {_percentile(elapsed_all, 0.95)}** | "
        f"**{_percentile(verify_all, 0.5)} / {_percentile(verify_all, 0.95)}** | "
        f"**{(sum(runs_all) / len(runs_all)) if runs_all else 0:.1f}** |"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="相似题出题与验题计时")
    parser.add_argument("--runs", type=int, default=20, help="每个来源题型的样本量（默认 20）")
    parser.add_argument(
        "--difficulty",
        type=int,
        default=None,
        choices=DIFFICULTY_CYCLE,
        help="钉死难度档；不给就按 1/2/3 轮换",
    )
    parser.add_argument("--seed-base", type=int, default=1, help="起始随机种子（默认 1）")
    parser.add_argument(
        "--task",
        action="append",
        choices=[task_id for task_id, _ in SOURCES],
        help="只跑指定来源题（可重复）；默认四类都跑",
    )
    parser.add_argument("--json", metavar="PATH", help="把结果写成 JSON")
    parser.add_argument(
        "--workdir",
        metavar="PATH",
        default=None,
        help="日志与临时学习库的落点（默认系统临时目录，和 scripts/soak.py 一致）",
    )
    parser.add_argument("--require-full", action="store_true", help="有题型没出满就退出 1")
    args = parser.parse_args(argv)

    if args.runs < 1:
        parser.error("--runs 至少为 1")
    difficulties = (args.difficulty,) if args.difficulty else DIFFICULTY_CYCLE
    wanted = [task_id for task_id, _ in SOURCES if not args.task or task_id in args.task]

    workdir = Path(args.workdir) if args.workdir else Path(
        os.path.join(os.environ.get("TEMP", "."), f"cmk-practice-bench-{int(time.time())}")
    )
    workdir.mkdir(parents=True, exist_ok=True)
    settings = _settings(workdir)
    bundle = load_course(settings)

    tracks: list[Track] = []
    for task_id, label in SOURCES:
        if task_id not in wanted:
            continue
        tracks.append(
            bench_source(
                bundle, task_id, label=label, runs=args.runs,
                difficulties=difficulties, seed_base=args.seed_base,
            )
        )

    print(render(tracks, runs=args.runs, difficulties=difficulties))

    short = [track for track in tracks if track.published < args.runs]
    if short:
        print(f"\n没出满 {args.runs} 道的题型（查重耗尽参数空间，接口会返回 PRACTICE_UNAVAILABLE）：")
        for track in short:
            codes = "、".join(f"{code}×{count}" for code, count in track.reject_codes().most_common())
            print(f"- {track.label}：{track.published}/{args.runs}，拒因 {codes or '无'}")

    if args.json:
        payload = {
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "runs": args.runs,
            "difficulties": list(difficulties),
            "contentVersion": bundle.content_version,
            "sources": [
                {
                    "taskId": track.task_id,
                    "label": track.label,
                    "published": track.published,
                    "rejected": len(track.rejects),
                    "rejectCodes": dict(track.reject_codes()),
                    "samples": [sample.__dict__ for sample in track.samples],
                }
                for track in tracks
            ],
        }
        Path(args.json).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.require_full and short:
        return 1
    return 0 if all(track.published for track in tracks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
