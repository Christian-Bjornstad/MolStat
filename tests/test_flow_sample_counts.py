from datetime import date, timedelta

import pytest

from molstat._statistics.flow_sample_counts import parse_report, pending_dates
from molstat._statistics.flow_sample_runner import NoRows, run_batch
from molstat._statistics.flow_sample_store import load_master, make_row, save_master

START = date(2024, 1, 1)
HEADER = "Workitem/prosessteg,Count_Workitem/prosessteg,Count_SampleId\n"


@pytest.mark.parametrize("body", ["FLOW-TAKST-OU,12,12", "FLOW-TAKST-OU,0,0"])
def test_parse(tmp_path, body):
    path = tmp_path / "report.csv"
    path.write_text(HEADER + body, encoding="utf-8-sig")
    assert parse_report(path) == int(body.split(",")[-1])


@pytest.mark.parametrize("body", ["", "FLOW-TAKST-OU,1,2",
                                 "FLOW-TAKST-OU,-1,-1", "OTHER,1,1",
                                 "FLOW-TAKST-OU,1,1\nFLOW-TAKST-OU,1,1"])
def test_invalid(tmp_path, body):
    path = tmp_path / "report.csv"
    path.write_text(HEADER + body)
    with pytest.raises(ValueError):
        parse_report(path)


def test_planning():
    assert pending_dates({START}, today=START + timedelta(days=3)) == [
        START + timedelta(days=1), START + timedelta(days=2)]
    assert len(pending_dates(set(), today=START + timedelta(days=200))) == 100


def test_store(tmp_path):
    path = tmp_path / "master.csv"
    saturday = START + timedelta(days=5)
    rows = {saturday: make_row(saturday, 0, "NO_ROWS"),
            START: make_row(START, None, "ERROR")}
    save_master(path, rows)
    assert load_master(path) == rows
    assert rows[saturday]["IsWeekend"] == "TRUE"


def test_breaker_and_resume(tmp_path):
    path = tmp_path / "master.csv"
    today = START + timedelta(days=6)

    def fetch(day):
        if day == START:
            return 8
        raise TimeoutError

    result = run_batch(path, fetch, today=today, delay=0)
    assert result["reason"] == "circuit_breaker"
    assert result["attempted"] == 4
    assert load_master(path)[START]["SampleCount"] == "8"
    seen = []

    def retry(day):
        seen.append(day)
        raise NoRows

    result = run_batch(path, retry, today=today, delay=0)
    assert START not in seen
    assert result["remaining"] == 0
    assert all(row["Status"] in {"OK", "NO_ROWS"} for row in load_master(path).values())


def test_interrupt(tmp_path):
    path = tmp_path / "master.csv"

    def fetch(day):
        if day == START:
            return 4
        raise KeyboardInterrupt

    result = run_batch(path, fetch, today=START + timedelta(days=3), delay=0)
    assert result["reason"] == "interrupted"
    assert list(load_master(path)) == [START]
