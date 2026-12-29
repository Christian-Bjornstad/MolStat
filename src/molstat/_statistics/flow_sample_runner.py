"""Sequential offline orchestration. The fetch adapter owns browser/timeouts."""
from __future__ import annotations

import logging
import time
from datetime import date
from pathlib import Path
from typing import Callable

from .flow_sample_counts import (BATCH_LIMIT, COMPLETE, FAILURE_LIMIT,
                                 REQUEST_DELAY_SECONDS, START_DATE, pending_dates)
from .flow_sample_store import load_master, make_row, save_master

from molstat._writer_lease import WriterLeaseLost, checkpoint_writer_lease, guarded_output
from molstat.failures import RunFailure
from molstat.recovery import check_cancelled, wait_before_retry
from molstat.lvms.browser_runtime import BrowserCleanupError

LOG = logging.getLogger(__name__)


class NoRows(Exception):
    """Adapter confirmed the specific LVMS no-rows response."""


def run_batch(path: Path, fetch: Callable[[date], int], *, today: date,
              start: date = START_DATE, limit: int = BATCH_LIMIT,
              delay: float = REQUEST_DELAY_SECONDS,
              sleep: Callable[[float], None] = time.sleep,
              progress: Callable[[dict], None] | None = None) -> dict:
    """Fetch at most 100 dates, checkpoint each outcome, stop on three failures.

    Caller must ensure exclusive access to the checkpoint and close the adapter.
    Fetch must enforce its own timeout and isolate each request.
    """
    if delay < 0:
        raise ValueError("Negative delay")
    rows = load_master(path)
    completed = {day for day, row in rows.items() if row["Status"] in COMPLETE}
    days = pending_dates(completed, today=today, start=start, limit=limit)
    failures = attempted = 0
    reason = "finished"
    started = time.monotonic()
    try:
        for day in days:
            if attempted:
                wait_before_retry(delay, sleep=sleep)
            check_cancelled()
            checkpoint_writer_lease()
            request_started = time.monotonic()
            error_type = ''
            try:
                row = make_row(day, fetch(day), "OK")
            except NoRows:
                row = make_row(day, 0, "NO_ROWS")
            except TimeoutError as exc:
                error_type = type(exc).__name__
                LOG.warning("FLOW timeout: %s", day)
                row = make_row(day, None, "TIMEOUT")
            except (WriterLeaseLost, BrowserCleanupError):
                raise
            except Exception as exc:
                if isinstance(exc, RunFailure) and exc.code == "CANCELLED":
                    raise
                error_type = type(exc).__name__
                LOG.warning("FLOW request failed: %s", day)
                row = make_row(day, None, "ERROR")
            duration = time.monotonic() - request_started
            rows[day] = row
            check_cancelled()
            with guarded_output():
                save_master(path, rows)
            attempted += 1
            failures = 0 if row["Status"] in COMPLETE else failures + 1
            if row["Status"] in COMPLETE:
                completed.add(day)
            if progress:
                elapsed = time.monotonic() - started
                progress({**row, "attempted": attempted, "batch_total": len(days),
                          "elapsed": elapsed, "duration": duration, "error_type": error_type,
                          "eta": elapsed / attempted * (len(days) - attempted)})
            if failures >= FAILURE_LIMIT:
                reason = "circuit_breaker"
                break
    except KeyboardInterrupt:
        reason = "interrupted"
    return {"attempted": attempted, "reason": reason,
            "completed": sum(start <= day < today for day in completed),
            "remaining": max(0, (today - start).days) -
                         sum(start <= day < today for day in completed)}
