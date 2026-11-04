"""Arrival-filtered pathology extracts must revisit unfinished old samples."""
import csv
import os
from datetime import date, datetime

import pytest

from molstat._statistics import patolog_flow as flow
from molstat.archive import RawArchive
from molstat.database import MolStatDatabase
from molstat.fetching import UnifiedLvmsFetcher
from molstat.failures import RunFailure
from molstat.lvms.report import ReportRequest
from molstat.lvms.report_job import batch_filename, load_report_jobs
from molstat.modules import DEFAULT_UNITS
from molstat.publisher import PublicationPolicy, SharePointPublisher
from molstat.statistics import StatisticsProcessor
from molstat.storage_layout import StorageLayout
from molstat.system import MolStatSystem
from molstat.unit_settings import load_unit_file
from unit_fixtures import default_unit_file


LABS = ("OU-PAT-HIST-RA", "OU-PAT-HIST-RH", "OU-PAT-HIST-UL")
FIELDS = flow.DATE_FIELDS + ["Prøvenummer", "Lab", "Prosess", "Prioritet", "BeholderId",
    "BlokkId", "GlassId", "Glasstype", "Signert av", "Godkjent type"]


def row(lab, tag, arrival="14.08.2026 08:00", approved="", unfinished_glass=False):
    result = dict.fromkeys(FIELDS, "")
    result.update({"Prøvenummer": f"SYNTHETIC-{lab}-{tag}", "Lab": lab, "Prosess": "HEMATO",
                   "Ankomsttid": arrival, "Godkjent dato": approved})
    if unfinished_glass:
        result["GlassId"] = f"SYNTHETIC-GLASS-{lab}-{tag}"
        result["Glass etterbestilt"] = "03.11.2026 10:00"
    return result


def export(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="cp1252", newline="") as stream:
        writer = csv.DictWriter(stream, FIELDS, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def seed(root, unit, start, end, rows, *, scoped=True, order=1):
    source = root / "source.csv"
    export(source, rows)
    path = RawArchive(root).store(source, ReportRequest("statistics", "lege", flow.STEM,
        start, end, archive_scope=unit.reports[0].archive_scope if scoped else "")).path
    # Explicit ordering also works on filesystems with coarse timestamp resolution.
    timestamp = datetime(2026, 11, 1).timestamp() + order
    os.utime(path, (timestamp, timestamp))
    return path


def fetcher(root, unit, runner, baseline=date(2026, 8, 1)):
    return UnifiedLvmsFetcher(lvms_config_path=root / "lvms.json", sensitive_root=root,
        work_root=root / "jobs", units=(unit,), run_batch=runner,
        today=lambda: date(2026, 11, 4), history_from=baseline)


def test_old_open_samples_refetched_and_three_labs_published(tmp_path):
    unit = load_unit_file(default_unit_file("lege")).unit
    seed(tmp_path, unit, date(2026, 8, 1), date(2026, 11, 3),
         [row(lab, "old") for lab in LABS] +
         [row(lab, "closed", "01.09.2026 08:00", "02.09.2026 08:00") for lab in LABS])
    calls = []

    def runner(config, jobs_path, keys, **kwargs):
        job, = load_report_jobs(jobs_path)
        calls.append(job)
        assert job.laboratory == ",".join(LABS)
        rows = ([row(lab, "old", approved="04.11.2026 08:00") for lab in LABS]
                if job.interval.created_from.month == 8 else
                [row(lab, "new", "04.11.2026 08:00") for lab in LABS])
        if job.interval.created_from.month == 8:
            for item in rows:
                item.update({"GlassId": item["Prøvenummer"] + "-GLASS", "Glasstype": "SKANN",
                    "Glass opprettet": "14.08.2026 09:00", "Makro utført": "14.08.2026 10:00",
                    "Støpt dato": "14.08.2026 11:00", "Snittet dato": "14.08.2026 12:00",
                    "Ferdig farget": "14.08.2026 13:00", "Signert av": "SYNTHETIC-DOCTOR-" + item["Lab"],
                    "Godkjent type": "Hovedansvarlig"})
                item["Lab"] = '=T("' + item["Lab"] + '")'
        export(kwargs["repository_root"] / "rådata" / batch_filename(job), rows)
        return 0

    database = MolStatDatabase(tmp_path / "database/molstat.sqlite3")
    database.migrate()
    capability = DEFAULT_UNITS.require("lege").capability("statistics")
    system = MolStatSystem(database=database, archive=RawArchive(tmp_path),
        statistics_processors={"lege": StatisticsProcessor(analysis_codes=set(), profile="lege",
            now=lambda: datetime(2026, 11, 4, 12))}, backlog_processor=None,
        publisher=SharePointPublisher(PublicationPolicy(capability.allowed_columns, ())),
        sharepoint_root=tmp_path / "public", work_root=StorageLayout(tmp_path).processed_root,
        statistics_fetch=fetcher(tmp_path, unit, runner).fetch_statistics,
        backlog_fetch=lambda: None)
    system.run_statistics_unit("lege")
    assert [(job.interval.created_from, job.interval.created_to) for job in calls] == [
        (date(2026, 8, 1), date(2026, 8, 31)), (date(2026, 11, 1), date(2026, 11, 4))]
    public = tmp_path / "public/lege"
    with (public / "Prøver.csv").open(encoding="utf-8-sig", newline="") as stream:
        samples = list(csv.DictReader(stream, delimiter=";"))
    assert len(samples) == 9
    assert {sample["Lab"] for sample in samples} == set(LABS)
    assert sum(int(sample["Åpen"]) for sample in samples) == 3
    assert all(sample["Godkjent"] == "1" for sample in samples if sample["Prøvenummer"].endswith("-old"))
    labs_by_sample = {sample["Prøvenummer"]: sample["Lab"] for sample in samples}
    for name in ("Glass", "Signeringer"):
        with (public / f"{name}.csv").open(encoding="utf-8-sig", newline="") as stream:
            records = list(csv.DictReader(stream, delimiter=";"))
        assert len(records) == 3
        assert {labs_by_sample[record["Prøvenummer"]] for record in records} == set(LABS)
    assert {path.name for path in public.iterdir()} == {name + ".csv" for name in flow.TABLE_FIELDS}
    for name in flow.TABLE_FIELDS:
        assert (public / f"{name}.csv").read_bytes() == (
            StorageLayout(tmp_path).processed_root / f"lege/powerbi/{name}.csv").read_bytes()


def test_refresh_uses_latest_scope_snapshot_and_includes_unfinished_afterorders(tmp_path):
    unit = load_unit_file(default_unit_file("lege")).unit
    seed(tmp_path, unit, date(2026, 8, 1), date(2026, 11, 3), [
        row(LABS[0], "closed-later"),
        row(LABS[1], "afterorder", "01.09.2026 08:00", "02.09.2026 08:00", True),
        row(LABS[2], "closed", "01.10.2026 08:00", "02.10.2026 08:00")])
    seed(tmp_path, unit, date(2026, 8, 1), date(2026, 8, 31),
         [row(LABS[0], "closed-later", approved="15.08.2026 08:00")], order=2)
    # A different historical filter must neither schedule a refresh nor hide
    # unfinished work in the active three-laboratory scope.
    seed(tmp_path, unit, date(2026, 8, 1), date(2026, 10, 31),
         [row(LABS[0], "legacy-only")], scoped=False, order=3)
    calls = []

    def runner(config, jobs_path, keys, **kwargs):
        job, = load_report_jobs(jobs_path)
        calls.append(job)
        export(kwargs["repository_root"] / "rådata" / batch_filename(job), [])
        return 0

    fetcher(tmp_path, unit, runner).fetch_statistics(("lege",))
    assert [(job.interval.created_from, job.interval.created_to) for job in calls] == [
        (date(2026, 9, 1), date(2026, 9, 30)), (date(2026, 11, 1), date(2026, 11, 4))]


def test_refresh_clips_month_and_combines_with_recent_arrivals(tmp_path):
    unit = load_unit_file(default_unit_file("lege")).unit
    seed(tmp_path, unit, date(2026, 10, 15), date(2026, 11, 3),
         [row(LABS[2], "open", "15.10.2026 08:00")])
    calls = []

    def runner(config, jobs_path, keys, **kwargs):
        job, = load_report_jobs(jobs_path)
        calls.append(job)
        export(kwargs["repository_root"] / "rådata" / batch_filename(job), [])
        return 0

    fetcher(tmp_path, unit, runner, date(2026, 10, 15)).fetch_statistics(("lege",))
    assert [(job.interval.created_from, job.interval.created_to) for job in calls] == [
        (date(2026, 10, 15), date(2026, 11, 4))]


def test_confirmed_empty_snapshot_clears_previous_pathology_rows(tmp_path):
    unit = load_unit_file(default_unit_file("lege")).unit
    start, end = date(2026, 8, 1), date(2026, 8, 31)
    seed(tmp_path, unit, start, end, [row(LABS[0], "removed")])
    latest = seed(tmp_path, unit, start, end, [], order=2)
    output = tmp_path / "processed"
    result = StatisticsProcessor(analysis_codes=set(), profile="lege",
        now=lambda: datetime(2026, 11, 4, 12)).process("lege", [latest], output)
    assert result.row_counts == {"forlop_prover": 0, "forlop_glass": 0}
    assert set(result.publication_files) == {name + ".csv" for name in flow.TABLE_FIELDS}
    for name in ("Prøver", "Glass", "Signeringer", "Leger", "Prioriteter"):
        with (output / f"{name}.csv").open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter=";")
            assert reader.fieldnames == flow.TABLE_FIELDS[name]
            assert list(reader) == []


def test_closed_history_rechecked_after_30_days_and_cached_after_refresh(tmp_path):
    unit = load_unit_file(default_unit_file("lege")).unit
    old = seed(tmp_path, unit, date(2026, 8, 1), date(2026, 11, 3),
               [row(LABS[1], "closed", approved="15.08.2026 08:00")])
    stale = datetime(2026, 10, 4).timestamp()
    os.utime(old, (stale, stale))
    seed(tmp_path, unit, date(2026, 9, 1), date(2026, 11, 3), [], order=2)
    calls = []

    def runner(config, jobs_path, keys, **kwargs):
        job, = load_report_jobs(jobs_path)
        calls.append(job)
        rows = ([row(LABS[1], "closed", approved="15.08.2026 08:00")]
                if job.interval.created_from.month == 8 else [])
        export(kwargs["repository_root"] / "rådata" / batch_filename(job), rows)
        return 0

    active = fetcher(tmp_path, unit, runner)
    fetched = active.fetch_statistics(("lege",))["lege"]
    assert [(job.interval.created_from, job.interval.created_to) for job in calls] == [
        (date(2026, 8, 1), date(2026, 8, 31)), (date(2026, 11, 1), date(2026, 11, 4))]
    for request, source in fetched:
        RawArchive(tmp_path).store(source, request)
    calls.clear()
    active.fetch_statistics(("lege",))
    assert [(job.interval.created_from, job.interval.created_to) for job in calls] == [
        (date(2026, 11, 2), date(2026, 11, 4))]


def test_expired_archive_before_history_start_does_not_create_reversed_window(tmp_path):
    unit = load_unit_file(default_unit_file("lege")).unit
    path = seed(tmp_path, unit, date(2026, 10, 1), date(2026, 10, 10), [])
    timestamp = datetime(2026, 9, 30).timestamp()
    os.utime(path, (timestamp, timestamp))
    assert flow.refresh_windows(path.parent, date(2026, 10, 15), date(2026, 11, 4),
                                archive_scope=unit.reports[0].archive_scope) == []


def test_missing_arrival_in_archive_reports_csv_failure_before_fetch(tmp_path):
    unit = load_unit_file(default_unit_file("lege")).unit
    seed(tmp_path, unit, date(2026, 8, 1), date(2026, 11, 3),
         [row(LABS[0], "invalid", arrival="")])

    def runner(*args, **kwargs):
        pytest.fail("Invalid archive must be reported before requesting LVMS data")

    with pytest.raises(RunFailure) as error:
        fetcher(tmp_path, unit, runner).fetch_statistics(("lege",))
    assert error.value.code == "CSV_INVALID"
