"""Tests for weekly_report.py — run with: python -m pytest test_weekly_report.py -v
(or: python test_weekly_report.py for a plain-assert run)."""

import io
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd

from weekly_report import compute_metrics, last_monday, load_tasks, main, render_markdown

SAMPLE = """task_id,title,owner,status,priority,created_date,due_date,completed_date,blocker
A-1,On time task,Ana,Done,High,2026-11-02,2026-11-03,2026-11-03,
A-2,Late task,Ana,Done,Medium,2026-11-02,2026-11-03,2026-11-05,
A-3,Overdue open task,Ben,In Progress,High,2026-11-02,2026-11-04,,
A-4,Blocked task,Ben,Blocked,High,2026-11-02,2026-11-02,,Waiting on vendor
A-5,Future task,Ana,To Do,Low,2026-11-06,2026-11-20,,
"""


def _df():
    return pd.read_csv(io.StringIO(SAMPLE), parse_dates=["created_date", "due_date", "completed_date"])


def test_last_monday():
    # 2026-11-07 is a Saturday; the Monday of that week is 2026-11-02.
    assert last_monday(date(2026, 11, 7)) == date(2026, 11, 2)
    assert last_monday(date(2026, 11, 2)) == date(2026, 11, 2)


def test_metrics():
    m = compute_metrics(_df(), date(2026, 11, 2))
    assert len(m["done_in_week"]) == 2
    assert len(m["on_time"]) == 1
    assert m["on_time_pct"] == 50.0
    assert len(m["overdue"]) == 2          # A-3 and A-4 are open and past due
    assert len(m["blocked"]) == 1
    assert len(m["carry_over"]) == 2       # A-3, A-4 due on/before week end
    assert m["ageing"]["4-7 days overdue"] == 2


def test_render_contains_headline():
    m = compute_metrics(_df(), date(2026, 11, 2))
    md = render_markdown(m)
    assert "Weekly Ops Report" in md
    assert "50.0%" in md
    assert "Blocked task" in md
    assert "Waiting on vendor" in md


def test_empty_tasks_csv(tmp_path):
    path = tmp_path / "empty-tasks.csv"
    path.write_text(SAMPLE.splitlines()[0] + "\n", encoding="utf-8")

    df = load_tasks(path)

    assert df.empty
    assert list(df.columns) == SAMPLE.splitlines()[0].split(",")


def test_sunday_records_are_included():
    # Week Mon 2026-11-02 to Sun 2026-11-08. A task completed on Sunday
    # afternoon and one due on Sunday must be in this week's numbers.
    df = pd.read_csv(io.StringIO(
        "task_id,title,owner,status,priority,created_date,due_date,completed_date,blocker\n"
        "S-1,Sunday done,Ana,Done,High,2026-11-02,2026-11-08,2026-11-08 15:30,\n"
        "S-2,Sunday due,Ben,To Do,Low,2026-11-02,2026-11-08,,\n"),
        parse_dates=["created_date", "due_date", "completed_date"])
    m = compute_metrics(df, date(2026, 11, 2))
    assert len(m["done_in_week"]) == 1
    assert len(m["due_in_week"]) == 2
    assert len(m["carry_over"]) == 1


def test_per_owner_workload():
    m = compute_metrics(_df(), date(2026, 11, 2))
    owners = m["per_owner"].set_index("owner").to_dict("index")
    assert owners["Ana"] == {"total": 3, "done": 2, "open": 1, "blocked": 0}
    assert owners["Ben"] == {"total": 2, "done": 0, "open": 2, "blocked": 1}


def test_week_with_no_completions_reports_zero_on_time():
    df = _df()
    df = df[df["status"] != "Done"]
    m = compute_metrics(df, date(2026, 11, 2))
    assert len(m["done_in_week"]) == 0
    assert m["on_time_pct"] == 0.0


def test_main_writes_report_and_summary(tmp_path):
    src = tmp_path / "tasks.csv"
    src.write_text(SAMPLE, encoding="utf-8")
    out_dir = tmp_path / "out"
    assert main(["--input", str(src), "--week-start", "2026-11-02",
                 "--out-dir", str(out_dir)]) == 0
    report = (out_dir / "weekly-report-2026-11-02.md").read_text(encoding="utf-8")
    assert "50.0%" in report and "Blocked task" in report
    summary = (out_dir / "summary-by-owner.csv").read_text(encoding="utf-8")
    assert "Ana" in summary and "Ben" in summary


def test_malformed_input_is_clear_error(tmp_path, capsys):
    import pytest
    bad = tmp_path / "bad.csv"
    bad.write_text("task_id,title\nA-1,X\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing CSV columns"):
        load_tasks(bad)
    bad.write_text(SAMPLE.replace("2026-11-04", "not-a-date"), encoding="utf-8")
    with pytest.raises(ValueError, match="due_date"):
        load_tasks(bad)
    bad.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="empty"):
        load_tasks(bad)
    # Non-Monday / invalid week-start and missing file: usage errors.
    assert main(["--week-start", "2026-11-04"]) == 2
    assert main(["--week-start", "bogus"]) == 2
    assert main(["--input", str(tmp_path / "nope.csv")]) == 1


def test_header_only_csv_generates_empty_report(tmp_path):
    src = tmp_path / "tasks.csv"
    src.write_text(SAMPLE.splitlines()[0] + "\n", encoding="utf-8")
    out_dir = tmp_path / "out"
    assert main(["--input", str(src), "--week-start", "2026-11-02",
                 "--out-dir", str(out_dir)]) == 0
    assert "Tasks completed this week: **0**" in (
        out_dir / "weekly-report-2026-11-02.md").read_text(encoding="utf-8")


if __name__ == "__main__":
    test_last_monday()
    test_metrics()
    test_render_contains_headline()
    test_sunday_records_are_included()
    test_per_owner_workload()
    test_week_with_no_completions_reports_zero_on_time()
    with tempfile.TemporaryDirectory() as temp_dir:
        test_empty_tasks_csv(Path(temp_dir))
    with tempfile.TemporaryDirectory() as temp_dir:
        test_main_writes_report_and_summary(Path(temp_dir))
    print("All tests passed.")
