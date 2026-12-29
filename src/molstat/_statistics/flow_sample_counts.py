"""Offline primitives for daily FLOW arrival counts."""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from pathlib import Path

REPORT_ID = "PAT-DIT-ANTALL-FLOW-TAKST-OU"
START_DATE = date(2024, 1, 1)
TIMEOUT_SECONDS = 180
REQUEST_DELAY_SECONDS = 2
BATCH_LIMIT = 100
FAILURE_LIMIT = 3
COMPLETE = {"OK", "NO_ROWS"}
HEADERS = ("Workitem/prosessteg", "Count_Workitem/prosessteg", "Count_SampleId")


def parse_report(path: Path) -> int:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    lines = text.splitlines()
    if not lines:
        raise ValueError("Empty FLOW report")
    delimiter = ";" if ";" in lines[0] else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter, strict=True))
    if len(rows) != 2 or tuple(rows[0]) != HEADERS or len(rows[1]) != 3:
        raise ValueError("Unexpected FLOW report structure")
    code, workitems, samples = rows[1]
    if code not in {"FLOW-TAKST-OU", '=T("FLOW-TAKST-OU")'}:
        raise ValueError("Unexpected FLOW workitem")
    if not all(v.strip().isascii() and v.strip().isdigit()
               for v in (workitems, samples)):
        raise ValueError("Invalid FLOW count")
    if int(workitems) != int(samples):
        raise ValueError("FLOW counts disagree")
    return int(samples)


def pending_dates(completed: set[date], *, today: date,
                  start: date = START_DATE, limit: int = BATCH_LIMIT) -> list[date]:
    if not 1 <= limit <= BATCH_LIMIT:
        raise ValueError("Invalid batch limit")
    result = []
    day = start
    while day < today and len(result) < limit:
        if day not in completed:
            result.append(day)
        day += timedelta(days=1)
    return result
