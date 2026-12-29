from datetime import date
from molstat._statistics.flow_sample_diagnostics import coverage, failures, remaining_eta, read_attempts, bar
from molstat._statistics.flow_sample_store import make_row


def test_coverage_leap_day_and_failure():
    start = date(2024, 2, 28)
    rows = {start: make_row(start, 0, "NO_ROWS"),
            date(2024, 2, 29): make_row(date(2024, 2, 29), None, "ERROR")}
    assert coverage(rows, date(2024, 3, 2), start) == {
        "2024": (1, 3), "2024-02": (1, 2), "2024-03": (0, 1)}
    assert failures(rows, [])[0][2:] == (0, "unknown", "unknown")


def test_journal_and_eta(tmp_path):
    path = tmp_path / "attempts.jsonl"
    path.write_text('{"Date":"2024-01-01","Status":"OK","duration":30}\n'
                    '{"Date":"2024-01-02","Status":"OK","duration":10,"fast_form":true}\n'
                    'broken\n', encoding="utf-8")
    events, invalid = read_attempts(path)
    assert invalid == 1
    assert remaining_eta(events, 10) == 320
    assert remaining_eta([], 10) is None
    assert remaining_eta([], 0) == 0
    assert bar(1, 2, 4) == "[##--]"


def test_resolved_errors_not_listed():
    day = date(2024, 1, 1)
    assert failures({day: make_row(day, 5, "OK")}, [{"Date": str(day)}]) == []
