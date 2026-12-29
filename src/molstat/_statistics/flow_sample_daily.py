"""Daily FLOW sample-count maintenance under the existing writer lease."""
from datetime import date, datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from molstat._writer_lease import guarded_output
from molstat.recovery import check_cancelled
from molstat.progress import emit_progress
from molstat.edition import check_publication
from molstat.publisher import PublicationPolicy, SharePointPublisher, default_forbidden_patterns
from .flow_sample_counts import START_DATE
from .flow_sample_store import FIELDS, load_master
from .flow_sample_runner import run_batch
from .flow_sample_publication import publish

DAILY_LIMIT = 7
FILENAME = "FLOW_SampleCounts.csv"


def run_daily_counts(workspace: Path, destination: Path, fetch, *, today: date):
    master = workspace / "master.csv"
    if not master.is_file():
        raise ValueError("FLOW historical master is missing")
    rows = load_master(master)
    if any(not START_DATE <= day < today for day in rows):
        raise ValueError("FLOW master contains out-of-range dates")
    batch_id = uuid4().hex

    def record(event):
        with guarded_output():
            with (workspace / "attempts.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({**event, "batch_id": batch_id,
                    "timestamp": datetime.now(timezone.utc).isoformat()}) + "\n")

    emit_progress('flow', 'sample_counts', 'fetching')
    result = run_batch(master, fetch, today=today, limit=DAILY_LIMIT, progress=record)
    check_cancelled()
    if result["remaining"] or result["reason"] != "finished":
        raise RuntimeError("FLOW sample-count coverage is incomplete")
    emit_progress('flow', 'sample_counts', 'processing')
    candidate = workspace / "powerbi" / FILENAME
    with guarded_output():
        count = publish(master, candidate, today=today)
    check_cancelled()
    publisher = SharePointPublisher(PublicationPolicy(
        allowed_columns={FILENAME: frozenset(FIELDS)},
        forbidden_patterns=default_forbidden_patterns(),
    ))
    emit_progress('flow', 'sample_counts', 'publishing')
    check_publication(destination, (FILENAME,))
    publisher.publish({FILENAME: candidate}, destination)
    return {"sample_count_days": count, "sample_count_attempted": result["attempted"]}
