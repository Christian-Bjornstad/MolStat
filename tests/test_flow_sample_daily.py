from datetime import date, timedelta
from unittest.mock import Mock

import pytest

from molstat._statistics.flow_sample_daily import run_daily_counts, FILENAME
from molstat._statistics.flow_sample_counts import START_DATE
from molstat._statistics.flow_sample_store import save_master, load_master, make_row
from molstat.system import MolStatSystem, CapabilityRun
from molstat.modules import DEFAULT_UNITS


def test_daily_retry_preserves_publication(tmp_path):
    workspace = tmp_path / "private"
    destination = tmp_path / "public"
    master = workspace / "master.csv"
    day = START_DATE
    save_master(master, {day: make_row(day, 11, "OK")})
    today = day + timedelta(days=2)
    fetch = Mock(return_value=13)
    result = run_daily_counts(workspace, destination, fetch, today=today)
    fetch.assert_called_once_with(day + timedelta(days=1))
    assert result["sample_count_days"] == 2
    published = destination / FILENAME
    original = published.read_bytes()
    fetch = Mock(side_effect=TimeoutError)
    with pytest.raises(RuntimeError, match="incomplete"):
        run_daily_counts(workspace, destination, fetch, today=today + timedelta(days=1))
    assert published.read_bytes() == original
    assert load_master(master)[today]["Status"] == "TIMEOUT"
    fetch = Mock(return_value=7)
    run_daily_counts(workspace, destination, fetch, today=today + timedelta(days=1))
    fetch.assert_called_once_with(today)
    assert load_master(published)[today]["SampleCount"] == "7"
    fetch.reset_mock()
    run_daily_counts(workspace, destination, fetch, today=today + timedelta(days=1))
    fetch.assert_not_called()


def test_missing_master_does_not_fetch(tmp_path):
    fetch = Mock()
    with pytest.raises(ValueError, match="missing"):
        run_daily_counts(tmp_path, tmp_path / "public", fetch, today=START_DATE + timedelta(days=1))
    fetch.assert_not_called()


@pytest.mark.parametrize("fail", [False, True])
def test_sample_counts_runs_last_and_isolated(fail):
    system = object.__new__(MolStatSystem)
    system.units = DEFAULT_UNITS
    order = []
    previous = CapabilityRun("flow", "statistics", {"rows": 12})

    def existing(jobs):
        order.append("existing")
        return (previous,)

    def extra():
        order.append("sample_counts")
        if fail:
            raise ValueError("test")
        return {"sample_count_days": 2}

    system._run_capabilities = existing
    system.flow_sample_counts = extra
    result = system.run_all(("flow",))
    assert order == ["existing", "sample_counts"]
    assert result[0] is previous
    assert result[1].job_kind == "sample_counts"
    assert (result[1].error is not None) == fail


def test_disabled_flow_does_not_fetch():
    system = object.__new__(MolStatSystem)
    system.units = DEFAULT_UNITS
    system._run_capabilities = Mock(return_value=())
    system.flow_sample_counts = Mock()
    assert system.run_all(()) == ()
    system.flow_sample_counts.assert_not_called()
