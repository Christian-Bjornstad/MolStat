"""Incremental arrival extracts keep historical pathology facts available."""
import csv
import os
from datetime import date, datetime

from molstat._statistics import patolog_flow as flow
from molstat.archive import RawArchive
from molstat.database import MolStatDatabase
from molstat.fetching import UnifiedLvmsFetcher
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


def test_new_arrivals_and_existing_history_published_for_three_labs(tmp_path):
    unit = load_unit_file(default_unit_file("lege")).unit
    seed(tmp_path, unit, date(2026, 8, 1), date(2026, 11, 3),
         [row(lab, "old") for lab in LABS] +
         [row(lab, "closed", "01.09.2026 08:00", "02.09.2026 08:00") for lab in LABS])
    calls = []

    def runner(config, jobs_path, keys, **kwargs):
        job, = load_report_jobs(jobs_path)
        calls.append(job)
        assert job.laboratory == ",".join(LABS)
        rows = [row(lab, "new", "04.11.2026 08:00", "04.11.2026 14:00") for lab in LABS]
        for item in rows:
            item.update({"GlassId": item["Prøvenummer"] + "-GLASS", "Glasstype": "SKANN",
                "Glass opprettet": "04.11.2026 09:00", "Makro utført": "04.11.2026 10:00",
                "Støpt dato": "04.11.2026 11:00", "Snittet dato": "04.11.2026 12:00",
                "Ferdig farget": "04.11.2026 13:00", "Signert av": "SYNTHETIC-DOCTOR-" + item["Lab"],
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
        (date(2026, 11, 3), date(2026, 11, 4))]
    public = tmp_path / "public/lege"
    with (public / "Prøver.csv").open(encoding="utf-8-sig", newline="") as stream:
        samples = list(csv.DictReader(stream, delimiter=";"))
    assert len(samples) == 9
    assert {sample["Lab"] for sample in samples} == set(LABS)
    assert sum(int(sample["Åpen"]) for sample in samples) == 3
    assert all(sample["Godkjent"] == "0" for sample in samples if sample["Prøvenummer"].endswith("-old"))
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


def test_incremental_uses_scope_checkpoint_even_with_old_unfinished_afterorders(tmp_path):
    unit = load_unit_file(default_unit_file("lege")).unit
    seed(tmp_path, unit, date(2026, 8, 1), date(2026, 11, 3), [
        row(LABS[0], "closed-later"),
        row(LABS[1], "afterorder", "01.09.2026 08:00", "02.09.2026 08:00", True),
        row(LABS[2], "closed", "01.10.2026 08:00", "02.10.2026 08:00")])
    seed(tmp_path, unit, date(2026, 8, 1), date(2026, 8, 31),
         [row(LABS[0], "closed-later", approved="15.08.2026 08:00")], order=2)
    # A newer archive with a different filter cannot advance the checkpoint.
    seed(tmp_path, unit, date(2026, 8, 1), date(2026, 11, 4),
         [row(LABS[0], "legacy-only")], scoped=False, order=3)
    calls = []

    def runner(config, jobs_path, keys, **kwargs):
        job, = load_report_jobs(jobs_path)
        calls.append(job)
        export(kwargs["repository_root"] / "rådata" / batch_filename(job), [])
        return 0

    fetcher(tmp_path, unit, runner).fetch_statistics(("lege",))
    assert [(job.interval.created_from, job.interval.created_to) for job in calls] == [
        (date(2026, 11, 3), date(2026, 11, 4))]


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


def test_incremental_ignores_old_archive_age(tmp_path):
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
        export(kwargs["repository_root"] / "rådata" / batch_filename(job), [])
        return 0

    active = fetcher(tmp_path, unit, runner)
    fetched = active.fetch_statistics(("lege",))["lege"]
    assert [(job.interval.created_from, job.interval.created_to) for job in calls] == [
        (date(2026, 11, 3), date(2026, 11, 4))]
    for request, source in fetched:
        RawArchive(tmp_path).store(source, request)
    calls.clear()
    active.fetch_statistics(("lege",))
    assert [(job.interval.created_from, job.interval.created_to) for job in calls] == [
        (date(2026, 11, 4), date(2026, 11, 4))]
