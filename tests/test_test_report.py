"""回归统计脚本的守卫：分组表必须与仓库里的测试文件保持一致。

`scripts/test_report.py` 的数字只有和真实目录对得上才算证据。这组用例只做三件事：
登记过的文件名必须真实存在、磁盘上的测试文件必须都有归属、统计与渲染不会把「其他」藏起来。
"""

from __future__ import annotations

from scripts.test_report import (
    GROUPS,
    OUT_OF_SCOPE,
    UNGROUPED,
    Stat,
    as_dict,
    discover_test_files,
    group_of,
    render,
    summarize,
    unregistered_files,
)

CHAPTER_NINE_GROUPS = (
    "编译器与 AST 校验",
    "独立 Worker 与熔断",
    "课包 Schema 与完整性",
    "三维判题与 9 例反例",
    "错因诊断与三级提示",
    "受控动作与本地回退",
    "参数化迁移与八步验题",
    "SQLite 存储与隔离",
    "内容审核与脱敏日志",
)


def test_groups_are_the_nine_rows_of_chapter_nine() -> None:
    assert tuple(name for name, _ in GROUPS) == CHAPTER_NINE_GROUPS


def test_grouped_and_out_of_scope_files_exist() -> None:
    on_disk = set(discover_test_files())
    registered = {name for _, names in GROUPS for name in names} | set(OUT_OF_SCOPE)
    assert registered <= on_disk, f"分组表里有不存在的文件：{sorted(registered - on_disk)}"


def test_every_test_file_has_an_owner() -> None:
    assert unregistered_files() == [], "新测试文件要么归组，要么登记进 OUT_OF_SCOPE"


def test_no_file_is_both_grouped_and_out_of_scope() -> None:
    grouped = {name for _, names in GROUPS for name in names}
    assert not (grouped & set(OUT_OF_SCOPE)), "同一文件不能既归组又算「其他」"


def test_group_of_falls_back_to_ungrouped() -> None:
    assert group_of("test_policy.py") == "编译器与 AST 校验"
    assert group_of("test_speech_config.py") == UNGROUPED
    assert group_of("test_not_registered_yet.py") == UNGROUPED


def test_summarize_keeps_ungrouped_visible() -> None:
    records = [
        {"file": "tests/test_policy.py", "status": "passed", "time": 0.5},
        {"file": "tests/test_policy.py", "status": "failed", "time": 0.25},
        {"file": "tests/test_diagnosis.py", "status": "skipped", "time": 0.0},
        {"file": "tests/test_speech_config.py", "status": "passed", "time": 0.1},
    ]
    stats = {stat.name: stat for stat in summarize(records)}
    assert stats["编译器与 AST 校验"].total == 2
    assert stats["编译器与 AST 校验"].failed == 1
    assert stats["编译器与 AST 校验"].seconds == 0.75
    assert stats["错因诊断与三级提示"].skipped == 1
    assert stats[UNGROUPED].total == 1, "不在这九组里的测试要单列，不能被并进别的分组"
    assert stats[UNGROUPED].files == ["test_speech_config.py"]
    assert sum(stat.total for stat in stats.values()) == len(records)


def test_render_prints_a_total_row() -> None:
    stats = [
        Stat(name="编译器与 AST 校验", files=["test_policy.py"], total=3, passed=2, failed=1, seconds=1.5),
    ]
    text = render(stats, mode="run", commit="abc1234", content_version="1.9.0")
    body = [line for line in text.splitlines() if line.startswith("|")]
    assert body[0].startswith("| 分组")
    assert body[-1].startswith("| **合计**")
    assert "**3**" in body[-1]
    assert "abc1234" in text and "1.9.0" in text


def test_collect_only_mode_hides_pass_columns() -> None:
    stats = [Stat(name="参数化迁移与八步验题", files=["test_practice.py"], total=20)]
    text = render(stats, mode="collect", commit="abc1234", content_version="1.9.0")
    assert "仅收集不执行" in text
    assert "| 20 | — | — | — |" in text


def test_as_dict_counts_match_the_table() -> None:
    stats = [Stat(name="参数化迁移与八步验题", files=["test_practice.py"], total=20, passed=20, seconds=7.5)]
    payload = as_dict(stats, mode="run", commit="abc1234", content_version="1.9.0")
    assert payload["totals"] == {
        "files": 1, "tests": 20, "passed": 20, "failed": 0, "skipped": 0, "seconds": 7.5,
    }
    assert payload["groups"][0]["name"] == "参数化迁移与八步验题"
