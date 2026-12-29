from datetime import date, timedelta
import pytest
from molstat._statistics.flow_sample_publication import migrate, publish, master_path
from molstat._statistics.flow_sample_store import save_master, load_master, make_row
from molstat._statistics.flow_sample_runner import run_batch

START = date(2024, 1, 1)


def test_migrate_resume_publish(tmp_path):
    legacy = tmp_path / "pilot.csv"
    save_master(legacy, {START: make_row(START, 11, "OK")})
    assert master_path(tmp_path) == legacy
    master = migrate(tmp_path)
    assert legacy.exists()
    seen = []
    def fetch(day):
        seen.append(day)
        return 2
    today = START + timedelta(days=102)
    result = run_batch(master, fetch, today=today, limit=100, delay=0)
    assert result["remaining"] == 1
    assert len(seen) == 100 and START not in seen
    output = tmp_path / "FLOW_SampleCounts.csv"
    with pytest.raises(ValueError):
        publish(master, output, today=today)
    assert not output.exists()
    run_batch(master, fetch, today=today, delay=0)
    assert publish(master, output, today=today) == 102
    assert load_master(output) == load_master(master)
    assert migrate(tmp_path) == master
    assert load_master(legacy)[START]["SampleCount"] == "11"
    assert run_batch(master, fetch, today=today, delay=0)["attempted"] == 0


def test_failed_publication_preserves_previous_file(tmp_path):
    master, output = tmp_path / "master.csv", tmp_path / "published.csv"
    save_master(master, {START: make_row(START, None, "TIMEOUT")})
    output.write_bytes(b"previous")
    with pytest.raises(ValueError):
        publish(master, output, today=START+timedelta(days=1))
    assert output.read_bytes() == b"previous"
