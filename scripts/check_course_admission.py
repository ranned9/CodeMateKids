"""课包准入校验：Schema、教研评审、反例覆盖、版本只增不减。

用法（在仓库根目录，用启动 Demo 的同一个 Python 3.12）：

    python scripts/check_course_admission.py
    python scripts/check_course_admission.py --json logs/admission.json

为什么要有这个脚本：详细方案的版本治理一节把「新扩展课包必须通过 Schema 规范校验、
反例覆盖检查与人工教研评审（reviewStatus=reviewed）并升级 contentVersion 后方可
上线」写成发布前的准入制度。后端的 `validate_course` 只管「内容读得动」——它允许
`draft` 直接加载，也不看反例库覆盖到哪几道题，更不拦版本回退。这里把这条制度落成
四条可执行规则，各自独立报错，退出码 0/1：

- ADM-SCHEMA   课包能通过 `validate_course`（字段、任务链、初始作品、提示阶梯）。
- ADM-REVIEW   课包与每道任务都是 reviewed；draft 不是可上线状态。
- ADM-CASES    每道任务都有反例；三类形态（同终点 / 路线时机 / 运行中断）齐全；
               软硬两档结论都有；每例都能追溯到课内任务与 12 项错因词表。
- ADM-VERSION  contentVersion 不低于 content/admission-baseline.json 登记的基线。

基线是「已发布版本」的登记簿：改课包内容必须升 contentVersion，升完把基线一起
更新（脚本会把差额提示出来）；只降不升会被拦下。反例覆盖的口径来自
`tests/fixtures/negative_cases/README.md`：同终点反例「算完成、留教学目标」，
路线时机与运行中断两类「判不过」，所以 kind 与 expectSuccess 必须对得上。
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.infra.errors import ApiError  # noqa: E402
from backend.service.course import validate_course  # noqa: E402
from backend.tutor.enums import Pattern  # noqa: E402

DEFAULT_COURSE_DIR = ROOT / "content" / "demo-loop"
DEFAULT_CASES_DIR = ROOT / "tests" / "fixtures" / "negative_cases"
DEFAULT_BASELINE = ROOT / "content" / "admission-baseline.json"

# 反例的三类形态：同终点（终点对、写法错）、路线或时机错、运行中断。
CASE_KINDS: tuple[str, ...] = ("same_endpoint", "wrong_route", "crash")
# 同终点反例按两档判题口径「算完成、留教学目标」，其余两类必须判不过。
SOFT_KIND = "same_endpoint"
# 四道任务 + 每类形态至少一例，8 例是下限；当前课包固化 9 例。
MIN_CASES = 8
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")

RULES: tuple[tuple[str, str], ...] = (
    ("ADM-SCHEMA", "课包通过 Schema 校验"),
    ("ADM-REVIEW", "课包与每道任务均为 reviewed"),
    ("ADM-CASES", "反例覆盖三类形态与软硬两档结论"),
    ("ADM-VERSION", "contentVersion 不低于已登记基线"),
)


@dataclass(frozen=True)
class Issue:
    """一处不合规：规则编号 + 给人看的一句话。"""

    rule: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"rule": self.rule, "message": self.message}


@dataclass
class AdmissionReport:
    course_id: str = ""
    content_version: str = ""
    task_ids: list[str] = field(default_factory=list)
    case_count: int = 0
    kind_counts: dict[str, int] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "courseId": self.course_id,
            "contentVersion": self.content_version,
            "tasks": list(self.task_ids),
            "cases": self.case_count,
            "kinds": dict(self.kind_counts),
            "issues": [issue.as_dict() for issue in self.issues],
            "notices": list(self.notices),
        }


def semver(value: str) -> tuple[int, int, int] | None:
    match = SEMVER.match(str(value).strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def load_course(course_dir: Path) -> dict[str, Any]:
    return json.loads((course_dir / "course.json").read_text(encoding="utf-8"))


def load_suites(cases_dir: Path) -> list[tuple[Path, dict[str, Any]]]:
    """按考试题目分文件读反例集；非 JSON 文件（README）自然跳过。"""
    suites: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(cases_dir.glob("*.json")):
        suites.append((path, json.loads(path.read_text(encoding="utf-8"))))
    return suites


def load_baseline(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _task_ids(course: dict[str, Any]) -> list[str]:
    tasks = course.get("tasks")
    if not isinstance(tasks, list):
        return []
    return [str(task.get("taskId")) for task in tasks if isinstance(task, dict)]


def check_schema(course: dict[str, Any]) -> list[Issue]:
    """复用后端加载期的同一套校验，避免这里再写一份会漂移的规则。"""
    try:
        validate_course(copy.deepcopy(course))
    except ApiError as exc:
        return [Issue("ADM-SCHEMA", f"validate_course 拒绝：{exc.code}")]
    except (KeyError, TypeError, ValueError) as exc:
        return [Issue("ADM-SCHEMA", f"课包结构读不动：{type(exc).__name__} {exc}")]
    return []


def check_review(course: dict[str, Any]) -> list[Issue]:
    issues: list[Issue] = []
    status = course.get("reviewStatus")
    if status != "reviewed":
        issues.append(Issue("ADM-REVIEW", f"课包 reviewStatus={status}，未通过教研评审不能上线"))
    for task in course.get("tasks") or []:
        if not isinstance(task, dict):
            continue
        task_status = task.get("reviewStatus")
        if task_status != "reviewed":
            issues.append(
                Issue("ADM-REVIEW", f"任务 {task.get('taskId')} reviewStatus={task_status}，未通过教研评审")
            )
    return issues


def _check_one_case(case: Any, where: str, task_id: str, course_id: str) -> list[Issue]:
    """单例反例：四类字段 + 与所属任务、错因词表的一致性。"""
    issues: list[Issue] = []
    if not isinstance(case, dict):
        return [Issue("ADM-CASES", f"{where}：反例不是对象")]

    case_id = case.get("id")
    if not isinstance(case_id, str) or not case_id.strip():
        issues.append(Issue("ADM-CASES", f"{where}：反例缺少 id"))

    kind = case.get("kind")
    if kind not in CASE_KINDS:
        issues.append(Issue("ADM-CASES", f"{where}/{case_id}：kind={kind}，只能是 {'/'.join(CASE_KINDS)}"))

    note = case.get("note")
    if not isinstance(note, str) or not note.strip():
        issues.append(Issue("ADM-CASES", f"{where}/{case_id}：没有 note，说不清差在哪条判据上"))

    expect_success = case.get("expectSuccess")
    if not isinstance(expect_success, bool):
        issues.append(Issue("ADM-CASES", f"{where}/{case_id}：expectSuccess 必须是布尔值"))
    elif kind in CASE_KINDS:
        # 两档判题口径：同终点反例算完成，路线时机与运行中断必须判不过。
        if kind == SOFT_KIND and not expect_success:
            issues.append(Issue("ADM-CASES", f"{where}/{case_id}：同终点反例应『算完成、留教学目标』"))
        if kind != SOFT_KIND and expect_success:
            issues.append(Issue("ADM-CASES", f"{where}/{case_id}：{kind} 反例必须判不过"))

    pattern = case.get("expectPattern")
    known_patterns = {item.value for item in Pattern}
    if pattern not in known_patterns:
        issues.append(Issue("ADM-CASES", f"{where}/{case_id}：错因码 {pattern} 不在 12 项词表里"))

    program = case.get("program")
    if not isinstance(program, dict):
        issues.append(Issue("ADM-CASES", f"{where}/{case_id}：缺少可运行的 program"))
        return issues
    course_ref = program.get("courseRef")
    if not isinstance(course_ref, dict):
        issues.append(Issue("ADM-CASES", f"{where}/{case_id}：program 没有 courseRef"))
        return issues
    if course_ref.get("courseId") != course_id or course_ref.get("taskId") != task_id:
        issues.append(
            Issue("ADM-CASES", f"{where}/{case_id}：program.courseRef 指向 "
                               f"{course_ref.get('courseId')}/{course_ref.get('taskId')}，与用例归属不一致")
        )
    if not isinstance(program.get("root"), dict) and not isinstance(program.get("stacks"), list):
        issues.append(Issue("ADM-CASES", f"{where}/{case_id}：program 既没有 root 也没有 stacks"))
    return issues


def check_cases(
    course: dict[str, Any], suites: list[tuple[Path, dict[str, Any]]]
) -> tuple[list[Issue], int, dict[str, int]]:
    """反例覆盖：任务覆盖、形态齐全、两档结论、编号唯一、可追溯。"""
    issues: list[Issue] = []
    course_id = str(course.get("courseId"))
    task_ids = _task_ids(course)
    known_tasks = set(task_ids)
    covered: set[str] = set()
    seen_ids: dict[str, str] = {}
    kinds: Counter[str] = Counter()
    verdicts: set[bool] = set()
    total = 0

    for path, payload in suites:
        where = path.name
        if payload.get("courseId") != course_id:
            issues.append(
                Issue("ADM-CASES", f"{where}：courseId={payload.get('courseId')} 与课包 {course_id} 不一致")
            )
            continue
        task_id = payload.get("taskId")
        if task_id not in known_tasks:
            issues.append(Issue("ADM-CASES", f"{where}：taskId={task_id} 不在课包里"))
            continue
        cases = payload.get("cases")
        if not isinstance(cases, list) or not cases:
            issues.append(Issue("ADM-CASES", f"{where}：没有反例"))
            continue
        for case in cases:
            total += 1
            issues.extend(_check_one_case(case, where, str(task_id), course_id))
            if not isinstance(case, dict):
                continue
            case_id = case.get("id")
            if isinstance(case_id, str) and case_id.strip():
                if case_id in seen_ids:
                    issues.append(
                        Issue("ADM-CASES", f"{where}/{case_id}：编号与 {seen_ids[case_id]} 重复")
                    )
                else:
                    seen_ids[case_id] = where
            kind = case.get("kind")
            if kind in CASE_KINDS:
                kinds[str(kind)] += 1
            if isinstance(case.get("expectSuccess"), bool):
                verdicts.add(bool(case.get("expectSuccess")))
            covered.add(str(task_id))

    for task_id in task_ids:
        if task_id not in covered:
            issues.append(Issue("ADM-CASES", f"任务 {task_id} 没有反例，判题口径无法复现"))
    missing_kinds = [kind for kind in CASE_KINDS if kind not in kinds]
    if missing_kinds:
        issues.append(Issue("ADM-CASES", f"缺反例形态：{'/'.join(missing_kinds)}"))
    if verdicts != {True, False}:
        issues.append(Issue("ADM-CASES", "软硬两档结论不全：既要『算完成』也要『判不过』"))
    if total < MIN_CASES:
        issues.append(Issue("ADM-CASES", f"反例只有 {total} 例，少于下限 {MIN_CASES}"))

    counts = {kind: kinds.get(kind, 0) for kind in CASE_KINDS}
    return issues, total, counts


def check_version(
    course: dict[str, Any], baseline: dict[str, Any] | None, baseline_path: Path
) -> tuple[list[Issue], list[str]]:
    """contentVersion 只增不减：低于基线视为回退，高于基线提示登记。"""
    issues: list[Issue] = []
    notices: list[str] = []
    raw = str(course.get("contentVersion"))
    current = semver(raw)
    if current is None:
        return [Issue("ADM-VERSION", f"contentVersion={raw} 不是 x.y.z")], notices
    if baseline is None:
        return [
            Issue("ADM-VERSION", f"基线文件缺失：{baseline_path}，无法判断版本是否回退")
        ], notices

    courses = baseline.get("courses")
    if not isinstance(courses, dict):
        return [Issue("ADM-VERSION", f"{baseline_path.name} 缺少 courses 登记表")], notices
    course_id = str(course.get("courseId"))
    recorded = courses.get(course_id)
    if recorded is None:
        return [
            Issue("ADM-VERSION", f"基线里没有登记 {course_id}，首次上线前请先登记版本")
        ], notices
    pinned = semver(str(recorded))
    if pinned is None:
        return [Issue("ADM-VERSION", f"基线版本 {recorded} 不是 x.y.z")], notices

    if current < pinned:
        issues.append(
            Issue("ADM-VERSION", f"contentVersion {raw} 低于基线 {recorded}，疑似版本回退")
        )
    elif current > pinned:
        notices.append(f"contentVersion {raw} 高于基线 {recorded}：发布后请把基线登记为 {raw}")
    return issues, notices


def check_payload(
    course: dict[str, Any],
    suites: list[tuple[Path, dict[str, Any]]],
    baseline: dict[str, Any] | None,
    baseline_path: Path = DEFAULT_BASELINE,
) -> AdmissionReport:
    """对已经读进内存的课包、反例集与基线做准入判定。"""
    report = AdmissionReport(
        course_id=str(course.get("courseId")),
        content_version=str(course.get("contentVersion")),
        task_ids=_task_ids(course),
    )
    report.issues.extend(check_schema(course))
    report.issues.extend(check_review(course))
    case_issues, total, counts = check_cases(course, suites)
    report.issues.extend(case_issues)
    report.case_count = total
    report.kind_counts = counts
    version_issues, notices = check_version(course, baseline, baseline_path)
    report.issues.extend(version_issues)
    report.notices.extend(notices)
    return report


def check_admission(
    course_dir: Path = DEFAULT_COURSE_DIR,
    cases_dir: Path = DEFAULT_CASES_DIR,
    baseline_path: Path = DEFAULT_BASELINE,
) -> AdmissionReport:
    """按仓库默认位置读三份输入，跑一遍准入判定。"""
    return check_payload(
        load_course(course_dir),
        load_suites(cases_dir),
        load_baseline(baseline_path),
        baseline_path,
    )


def render(report: AdmissionReport) -> str:
    lines = ["[CodeMateKids] 课包准入校验"]
    tasks = "/".join(report.task_ids) or "（没有任务）"
    lines.append(
        f"  课包：{report.course_id} contentVersion {report.content_version}（{len(report.task_ids)} 道任务：{tasks}）"
    )
    kinds = " / ".join(f"{kind} {count}" for kind, count in report.kind_counts.items())
    lines.append(f"  反例：{report.case_count} 例" + (f"（{kinds}）" if kinds else ""))
    for code, title in RULES:
        hits = [issue for issue in report.issues if issue.rule == code]
        lines.append(f"  {code} {'✓' if not hits else '✗'} {title}")
        for issue in hits:
            lines.append(f"      - {issue.message}")
    for notice in report.notices:
        lines.append(f"  提示：{notice}")
    if report.ok:
        lines.append("结果：通过（4 条规则 0 处不合规）")
    else:
        lines.append(f"结果：不通过（{len(report.issues)} 处不合规）")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="课包准入校验：Schema、评审、反例覆盖、版本基线")
    parser.add_argument("--course-dir", default=str(DEFAULT_COURSE_DIR))
    parser.add_argument("--cases-dir", default=str(DEFAULT_CASES_DIR))
    parser.add_argument("--baseline", default=str(DEFAULT_BASELINE))
    parser.add_argument("--json", default=None, help="把结果另存为 JSON")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    report = check_admission(Path(args.course_dir), Path(args.cases_dir), Path(args.baseline))
    print(render(report))
    if args.json:
        target = Path(args.json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report.as_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
