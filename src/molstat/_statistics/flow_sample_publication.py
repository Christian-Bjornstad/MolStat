"""Local-only publication; caller must hold the shared workspace lock."""
from datetime import date, timedelta
from pathlib import Path

from .flow_sample_counts import START_DATE, COMPLETE
from .flow_sample_store import load_master, save_master


def master_path(workspace: Path) -> Path:
    master = workspace / "master.csv"
    legacy = workspace / "pilot.csv"
    return master if master.exists() or not legacy.exists() else legacy


def migrate(workspace: Path) -> Path:
    target = workspace / "master.csv"
    source = master_path(workspace)
    if source != target:
        save_master(target, load_master(source))
    return target


def publish(master: Path, destination: Path, *, today: date, start=START_DATE):
    if master.resolve() == destination.resolve():
        raise ValueError("Publication must be separate from master")
    if today <= start:
        raise ValueError("Invalid publication interval")
    rows = load_master(master)
    expected = {start + timedelta(days=i) for i in range((today-start).days)}
    missing = expected - rows.keys()
    outside = rows.keys() - expected
    failed = {d for d in expected & rows.keys() if rows[d]["Status"] not in COMPLETE}
    if missing or outside or failed:
        raise ValueError(f"Publication blocked: missing={len(missing)}, unresolved={len(failed)}, outside={len(outside)}")
    save_master(destination, rows)
    return len(rows)
