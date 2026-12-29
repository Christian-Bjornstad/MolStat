"""Read-only diagnostics for the FLOW checkpoint and attempt journal."""
import json
import math
from collections import Counter
from datetime import date, timedelta

from .flow_sample_counts import COMPLETE, START_DATE, REQUEST_DELAY_SECONDS


def coverage(rows, today, start=START_DATE):
    periods = {}
    day = start
    while day < today:
        for key in (day.strftime("%Y"), day.strftime("%Y-%m")):
            done, total = periods.get(key, (0, 0))
            periods[key] = (done + (rows.get(day, {}).get("Status") in COMPLETE), total + 1)
        day += timedelta(days=1)
    return periods


def read_attempts(path):
    events, invalid = [], 0
    if path.exists():
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    event = json.loads(line)
                    date.fromisoformat(event["Date"])
                    if not isinstance(event, dict):
                        raise ValueError()
                    events.append(event)
                except (ValueError, TypeError, KeyError):
                    invalid += 1
    return events, invalid


def remaining_eta(events, remaining):
    durations = [e.get("duration") for e in events if e.get("Status") in COMPLETE
                 and not e.get("fast_form", False)]
    durations = [d for d in durations if type(d) in (int, float) and math.isfinite(d) and d >= 0]
    if not remaining:
        return 0
    if not durations:
        return None
    return round(remaining * (sum(durations) / len(durations) + REQUEST_DELAY_SECONDS))


def failures(rows, events):
    counts = Counter(e["Date"] for e in events)
    latest = {e["Date"]: e for e in events}
    return [(day, row["Status"], counts[day.isoformat()],
             latest.get(day.isoformat(), {}).get("error_type") or "unknown",
             latest.get(day.isoformat(), {}).get("timestamp") or "unknown")
            for day, row in sorted(rows.items()) if row["Status"] in {"ERROR", "TIMEOUT"}]


def bar(done, total, width=20):
    filled = width * done // total if total else 0
    return "[" + "#" * filled + "-" * (width-filled) + "]"


def color(text, code, stream):
    import os
    if not stream.isatty() or "NO_COLOR" in os.environ:
        return text
    if os.name == "nt" and not os.environ.get("WT_SESSION"):
        return text
    return f"\x1b[{code}m{text}\x1b[0m"
