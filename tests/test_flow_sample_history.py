from datetime import datetime, timezone

from molstat.database import MolStatDatabase
from molstat.orchestrator import MolStatOrchestrator
from molstat.system import CapabilityRun


def test_flow_history_survives_restart(tmp_path):
    path = tmp_path / "molstat.sqlite3"
    database = MolStatDatabase(path)
    database.migrate()
    runs = (
        CapabilityRun("flow", "statistics", {"rows": 125}),
        CapabilityRun("flow", "sample_counts", {}, RuntimeError("PRIVATE-DETAIL")),
    )
    first = MolStatOrchestrator(database, {"all": lambda: runs}, owner="test")
    assert first.run("all", "manual").status == "partial"

    reopened = MolStatOrchestrator(MolStatDatabase(path), {}, owner="test")
    history = {item.job_kind: item for item in reopened.capability_statuses()}
    assert history["statistics"].status == "succeeded"
    assert history["sample_counts"].status == "failed"
    assert "PRIVATE-DETAIL" not in str(history)
    assert history["sample_counts"].finished_at

    second = MolStatOrchestrator(MolStatDatabase(path), {
        "all": lambda: (CapabilityRun("flow", "sample_counts",
                                     {"sample_count_days": 1081}),)
    }, owner="test")
    assert second.run("all", "manual").status == "succeeded"
    history = {item.job_kind: item for item in reopened.capability_statuses()}
    assert history["statistics"].summary == {"rows": 125}
    assert history["sample_counts"].summary == {"sample_count_days": 1081}
    assert history["sample_counts"].status == "succeeded"


def test_flow_scheduled_run_not_repeated(tmp_path):
    database = MolStatDatabase(tmp_path / "molstat.sqlite3")
    database.migrate()
    calls = []

    def run():
        calls.append(True)
        return (CapabilityRun("flow", "sample_counts", {"sample_count_days": 1}),)

    now = datetime(2026, 12, 17, 8, tzinfo=timezone.utc)
    first = MolStatOrchestrator(database, {"all": run}, owner="test")
    assert first.run_daily(now=now).status == "succeeded"
    reopened = MolStatOrchestrator(database, {"all": run}, owner="test")
    assert reopened.run_daily(now=now) is None
    assert calls == [True]
