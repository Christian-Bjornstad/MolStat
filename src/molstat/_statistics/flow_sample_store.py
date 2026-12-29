"""Local atomic checkpoint for FLOW counts (single writer)."""
from __future__ import annotations

import csv
import os
import tempfile
from datetime import date
from pathlib import Path

from .flow_sample_counts import COMPLETE

FIELDS = ("Date", "SampleCount", "Weekday", "IsWeekend", "Status")
STATUSES = COMPLETE | {"ERROR", "TIMEOUT", "PENDING"}


def make_row(day: date, count: int | None, status: str) -> dict[str, str]:
    if status not in STATUSES:
        raise ValueError("Unknown status")
    if status in COMPLETE:
        if type(count) is not int or count < 0 or (status == "NO_ROWS" and count != 0):
            raise ValueError("Invalid confirmed count")
    elif count is not None:
        raise ValueError("Unconfirmed count must be blank")
    weekday = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
               "Saturday", "Sunday")[day.weekday()]
    return dict(zip(FIELDS, (day.isoformat(), "" if count is None else str(count),
                            weekday, str(day.weekday() >= 5).upper(), status)))


def load_master(path: Path) -> dict[date, dict[str, str]]:
    if not path.exists():
        return {}
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";")
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("Invalid checkpoint header")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("Invalid checkpoint row width")
            day = date.fromisoformat(row["Date"])
            count = int(row["SampleCount"]) if row["SampleCount"] else None
            if day in rows or row != make_row(day, count, row["Status"]):
                raise ValueError("Invalid or duplicate checkpoint row")
            rows[day] = row
    return rows


def save_master(path: Path, rows: dict[date, dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8-sig",
                                         newline="", dir=path.parent,
                                         delete=False) as handle:
            temp = Path(handle.name)
            writer = csv.DictWriter(handle, fieldnames=FIELDS, delimiter=";")
            writer.writeheader()
            writer.writerows(rows[day] for day in sorted(rows))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
