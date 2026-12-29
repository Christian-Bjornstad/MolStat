import json
import pytest
from datetime import date
from pathlib import Path

from molstat.fetching import UnifiedLvmsFetcher, plan_window
from molstat.lvms.report_job import batch_filename, load_report_jobs


def test_fetcher_falls_back_to_years_after_long_request_fails(tmp_path):
    from molstat.failures import RunFailure
    calls = []
    successful = FakeBatchRunner()

    def runner(*args, **kwargs):
        calls.append(kwargs["repository_root"])
        if len(calls) == 1:
            kwargs["error_reporter"](RunFailure("LVMS_TIMEOUT", "lvms_open", retryable=True))
            return 2
        return successful(*args, **kwargs)

    fetcher = UnifiedLvmsFetcher(
        lvms_config_path=tmp_path / "lvms.json", sensitive_root=tmp_path,
        work_root=tmp_path / "work", units_path=_units(tmp_path / "units.json"),
        backlog_report_path=_backlog_report(tmp_path / "backlog.json"),
        run_batch=runner, sleep=lambda seconds: None,
        today=lambda: date(2026, 10, 21),
    )
    assert fetcher.fetch_backlog()[1].is_file()
    assert len(calls) == 4
    assert len(set(calls)) == 4


def test_fetcher_does_not_resubmit_after_download_timeout(tmp_path):
    from molstat.failures import RunFailure
    calls = []
    def runner(*args, **kwargs):
        calls.append(1)
        kwargs["error_reporter"](RunFailure("DOWNLOAD_INCOMPLETE", "report_1_download"))
        return 2
    fetcher = UnifiedLvmsFetcher(
        lvms_config_path=tmp_path / "lvms.json", sensitive_root=tmp_path,
        work_root=tmp_path / "work", units_path=_units(tmp_path / "units.json"),
        backlog_report_path=_backlog_report(tmp_path / "backlog.json"), run_batch=runner,
    )
    with pytest.raises(RunFailure, match="DOWNLOAD_INCOMPLETE"):
        fetcher.fetch_backlog()
    assert len(calls) == 1


class FakeBatchRunner:
    def __init__(self) -> None:
        self.jobs = []

    def __call__(
        self,
        config_path: Path,
        jobs_path: Path,
        job_keys: tuple[str, ...],
        **kwargs,
    ) -> int:
        del config_path
        jobs = load_report_jobs(jobs_path)
        self.jobs.extend(jobs)
        assert tuple(job.job_key for job in jobs) == job_keys
        output = kwargs["repository_root"] / "rådata"
        output.mkdir(parents=True, exist_ok=True)
        for job in jobs:
            (output / batch_filename(job)).write_text("synthetic", encoding="utf-8")
        return 0


def _units(path: Path) -> Path:
    path.write_text(
        json.dumps(
            {
                "units": {
                    "hemato": {
                        "label": "Hemato",
                        "analysis_codes": ["CALR-OU"],
                        "reports": [
                            {
                                "job_key": "ordered",
                                "fetch_report_id": "PAT-DIT-ANTALL-OU",
                                "report_id": "PAT-DIT-ANTALL-OU",
                            }
                        ],
                    },
                    "solide": {
                        "label": "Solide",
                        "profile": "solide",
                        "analysis_codes": ["KRAS-VAR-OU"],
                        "reports": [
                            {
                                "job_key": "solide-ordered",
                                "fetch_report_id": "PAT-DIT-ANTALL-OU",
                                "report_id": "PAT-DIT-ANTALL-OU",
                            }
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    return path


def _backlog_report(path: Path) -> Path:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "report_type": "PRODSTAT",
                "category": "PATOLOGI",
                "report_id": "PAT-DIT RESTANSE-OU",
                "report_groups": ["OU-HEM", "OU-MOTTAKMOLPAT"],
                "analysis_codes": ["CALR-OU"],
                "output_stem": "PAT-DIT-RESTANSE-OU",
            }
        ),
        encoding="utf-8",
    )
    return path


def test_fetcher_runs_statistics_and_backlog_through_one_runtime(
    tmp_path: Path,
) -> None:
    runner = FakeBatchRunner()
    fetcher = UnifiedLvmsFetcher(
        lvms_config_path=tmp_path / "lvms-config.json",
        sensitive_root=tmp_path / "sensitive",
        work_root=tmp_path / "sensitive" / "work",
        units_path=_units(tmp_path / "units.json"),
        backlog_report_path=_backlog_report(tmp_path / "backlog-report.json"),
        run_batch=runner,
        today=lambda: date(2026, 9, 2),
    )

    statistics = fetcher.fetch_statistics()
    backlog_request, backlog_source = fetcher.fetch_backlog()

    assert len(statistics["hemato"]) == 1
    assert statistics["hemato"][0][0].date_from == date(2024, 1, 1)
    assert runner.jobs[0].interval.created_from == date(2024, 1, 1)
    assert statistics["hemato"][0][1].is_file()
    assert backlog_request.date_from == date(2024, 1, 1)
    assert backlog_source.is_file()
    assert runner.jobs[-1].report_groups == ("OU-HEM", "OU-MOTTAKMOLPAT")


def test_fetcher_scopes_statistics_to_requested_unit(tmp_path: Path) -> None:
    runner = FakeBatchRunner()
    fetcher = UnifiedLvmsFetcher(
        lvms_config_path=tmp_path / "lvms-config.json",
        sensitive_root=tmp_path / "sensitive",
        work_root=tmp_path / "sensitive" / "work",
        units_path=_units(tmp_path / "units.json"),
        backlog_report_path=_backlog_report(tmp_path / "backlog-report.json"),
        run_batch=runner,
        today=lambda: date(2026, 9, 2),
    )

    statistics = fetcher.fetch_statistics(("solide",))

    assert tuple(statistics) == ("solide",)
    assert runner.jobs and {job.job_key for job in runner.jobs} == {"solide-ordered"}


def test_fetcher_rejects_unknown_unit_before_running_lvms(tmp_path: Path) -> None:
    runner = FakeBatchRunner()
    fetcher = UnifiedLvmsFetcher(
        lvms_config_path=tmp_path / "lvms-config.json",
        sensitive_root=tmp_path / "sensitive",
        work_root=tmp_path / "sensitive" / "work",
        units_path=_units(tmp_path / "units.json"),
        backlog_report_path=_backlog_report(tmp_path / "backlog-report.json"),
        run_batch=runner,
    )

    try:
        fetcher.fetch_statistics(("ukjent",))
    except ValueError as error:
        assert "ukjent" in str(error)
    else:
        raise AssertionError("Unknown unit should be rejected")
    assert runner.jobs == []


def test_plan_window_uses_three_day_overlap_from_last_archive(tmp_path: Path) -> None:
    archive = tmp_path / "data" / "raw" / "statistics" / "hemato"
    archive.mkdir(parents=True)
    (archive / "REPORT__2026-08-01__2026-08-31.csv").write_text("x")

    assert plan_window(
        tmp_path,
        kind="statistics",
        unit="hemato",
        baseline=date(2024, 1, 1),
        today=date(2026, 9, 2),
    ) == (date(2026, 8, 29), date(2026, 9, 2))


def test_backlog_window_ignores_existing_raw_archives(tmp_path: Path) -> None:
    archive = tmp_path / "data" / "raw" / "backlog" / "hemato"
    archive.mkdir(parents=True)
    (archive / "PAT-DIT-RESTANSE-OU__2026-09-01__2026-09-09.csv").write_text("x")
    runner = FakeBatchRunner()
    fetcher = UnifiedLvmsFetcher(
        lvms_config_path=tmp_path / "lvms-config.json",
        sensitive_root=tmp_path,
        work_root=tmp_path / "work",
        units_path=_units(tmp_path / "units.json"),
        backlog_report_path=_backlog_report(tmp_path / "backlog-report.json"),
        run_batch=runner,
        today=lambda: date(2026, 9, 10),
    )

    request, _ = fetcher.fetch_backlog()

    assert (request.date_from, request.date_to) == (
        date(2024, 1, 1),
        date(2026, 9, 10),
    )


def test_statistics_window_is_planned_separately_for_each_report(tmp_path):
    from dataclasses import replace
    from molstat._statistics.units import load_units
    unit = load_units(_units(tmp_path / 'units.json'))[0]
    unit = replace(unit, reports=(unit.reports[0], replace(unit.reports[0], job_key='result', report_id='RESULT', fetch_report_id='RESULT')))
    folder = tmp_path / 'data/raw/statistics/hemato'
    folder.mkdir(parents=True)
    (folder / 'PAT-DIT-ANTALL-OU__2024-01-01__2026-10-20.csv').write_text('existing')
    runner = FakeBatchRunner()
    fetcher = UnifiedLvmsFetcher(lvms_config_path=tmp_path / 'lvms.json', sensitive_root=tmp_path,
        work_root=tmp_path / 'work', units=(unit,), run_batch=runner, today=lambda: date(2026, 10, 21))
    fetcher.fetch_statistics(('hemato',))
    ordered = [j for j in runner.jobs if j.job_key == 'ordered']
    missing = [j for j in runner.jobs if j.job_key == 'result']
    assert [(j.interval.created_from, j.interval.created_to) for j in ordered] == [
        (date(2026, 10, 18), date(2026, 10, 21))]
    assert missing[0].interval.created_from == date(2024, 1, 1)
    assert missing[-1].interval.created_to == date(2026, 10, 21)
    assert len(missing) == 1


@pytest.mark.parametrize('key', ['hemato', 'solide', 'flow', 'fish', 'pre'])
@pytest.mark.parametrize('populated', [False, True])
def test_every_statistics_profile_only_backfills_missing_report_history(tmp_path, key, populated):
    from unit_fixtures import default_unit_file
    from molstat.unit_settings import load_unit_file
    unit = load_unit_file(default_unit_file(key)).unit
    if populated:
        folder = tmp_path / 'data/raw/statistics' / key
        folder.mkdir(parents=True)
        for report in unit.reports:
            (folder / f'{report.report_id}__2024-01-01__2026-10-20.csv').write_text('existing')
    runner = FakeBatchRunner()
    fetcher = UnifiedLvmsFetcher(lvms_config_path=tmp_path / 'lvms.json', sensitive_root=tmp_path,
        work_root=tmp_path / 'work', units=(unit,), run_batch=runner, today=lambda: date(2026, 10, 21))
    fetched = fetcher.fetch_statistics((key,))[key]
    assert len(fetched) == len(unit.reports)
    for report in unit.reports:
        jobs = [job for job in runner.jobs if job.output_stem == report.report_id]
        recent_start = date(2026, 9, 20) if key == 'fish' else date(2026, 10, 18)
        assert jobs[0].interval.created_from == (recent_start if populated else date(2024, 1, 1))
        assert jobs[-1].interval.created_to == date(2026, 10, 21)
        assert len(jobs) == 1


@pytest.mark.parametrize('key', ['hemato', 'solide', 'flow', 'fish', 'pre', 'lege'])
def test_failed_long_statistics_interval_falls_back_and_checkpoints_each_calendar_month(tmp_path, key):
    from molstat.failures import RunFailure
    from molstat._statistics import patolog_flow as flow
    from molstat.unit_settings import load_unit_file
    from unit_fixtures import default_unit_file
    unit = load_unit_file(default_unit_file(key)).unit
    calls = []
    fields = flow.DATE_FIELDS + ['Prøvenummer', 'Lab', 'Prosess', 'Prioritet',
        'BeholderId', 'BlokkId', 'GlassId', 'Glasstype', 'Signert av', 'Godkjent type']

    def runner(config, jobs_path, keys, **kwargs):
        report, = load_report_jobs(jobs_path)
        calls.append(report)
        if report.interval.created_from.month != report.interval.created_to.month:
            kwargs['error_reporter'](RunFailure('LVMS_TIMEOUT', 'report', retryable=True))
            return 2
        destination = kwargs['repository_root'] / 'rådata' / batch_filename(report)
        destination.parent.mkdir(parents=True)
        destination.write_text(';'.join(fields) + '\n' if key == 'lege' else 'Kode;Verdi\n', encoding='cp1252')
        return 0

    archive = tmp_path / 'data/raw/statistics' / key
    archive.mkdir(parents=True)
    for report in unit.reports:
        source = archive / f'{report.report_id}__2024-01-01__2026-06-17.csv'
        # Pathology planning reads completion fields from confirmed archives.
        # Keep this completed/empty history valid while testing split recovery.
        source.write_text(';'.join(fields) + '\n' if key == 'lege' else 'existing', encoding='cp1252')
        if report.archive_scope:
            source.with_suffix('.scope.json').write_text(json.dumps({'archive_scope': report.archive_scope}), encoding='utf-8')
    fetcher = UnifiedLvmsFetcher(lvms_config_path=tmp_path / 'lvms.json', sensitive_root=tmp_path,
        work_root=tmp_path / 'work', units=(unit,), run_batch=runner, today=lambda: date(2026, 10, 21))

    fetched = fetcher.fetch_statistics((key,))[key]

    expected = [(date(2026, 5, 17), date(2026, 5, 31))] if key == 'fish' else []
    june_start = {"fish": 1, "lege": 17}.get(key, 15)
    expected += [(date(2026, 6, june_start), date(2026, 6, 30)),
                (date(2026, 7, 1), date(2026, 7, 31)),
                (date(2026, 8, 1), date(2026, 8, 31)),
                (date(2026, 9, 1), date(2026, 9, 30)),
                (date(2026, 10, 1), date(2026, 10, 21))]
    for report in unit.reports:
        assert [(job.interval.created_from, job.interval.created_to) for job in calls
                if job.output_stem == report.report_id] == [(expected[0][0], expected[-1][1]), *expected]
        for start, end in expected:
            assert (archive / f'{report.report_id}__{start.isoformat()}__{end.isoformat()}.csv').is_file()
    assert len(fetched) == len(unit.reports)
    assert all((request.date_from, request.date_to) == (expected[0][0], expected[-1][1]) and source.is_file()
               for request, source in fetched)
    assert not list((tmp_path / 'work').glob('*/attempt-*/rådata/*.csv'))


@pytest.mark.parametrize('today,expected', [
    (date(2026, 3, 31), date(2026, 2, 28)),
    (date(2024, 3, 31), date(2024, 2, 29)),
    (date(2026, 1, 31), date(2025, 12, 31)),
])
def test_fish_always_refetches_a_calendar_month_for_each_report(tmp_path, today, expected):
    from molstat.unit_settings import load_unit_file
    from unit_fixtures import default_unit_file
    unit = load_unit_file(default_unit_file('fish')).unit
    folder = tmp_path / 'data/raw/statistics/fish'
    folder.mkdir(parents=True)
    for report in unit.reports:
        (folder / f'{report.report_id}__2024-01-01__{today.isoformat()}.csv').write_text('existing')
    runner = FakeBatchRunner()
    fetcher = UnifiedLvmsFetcher(lvms_config_path=tmp_path / 'lvms.json', sensitive_root=tmp_path,
        work_root=tmp_path / 'work', units=(unit,), run_batch=runner, today=lambda: today)
    fetched = fetcher.fetch_statistics(('fish',))['fish']
    assert len(runner.jobs) == len(unit.reports)
    assert all((request.date_from, request.date_to) == (expected, today) for request, _ in fetched)


@pytest.mark.parametrize(('start', 'today', 'expected'), [
    (date(2026, 7, 31), date(2026, 9, 30), [(date(2026, 7, 31), date(2026, 9, 30))]),
    (date(2026, 7, 31), date(2026, 10, 1), [(date(2026, 7, 31), date(2026, 10, 1))]),
    (date(2026, 12, 31), date(2027, 2, 28), [(date(2026, 12, 31), date(2027, 2, 28))]),
    (date(2026, 12, 31), date(2027, 3, 1), [(date(2026, 12, 31), date(2027, 3, 1))]),
])
def test_statistics_always_attempts_whole_missing_interval_first(tmp_path, start, today, expected):
    from molstat._statistics.units import load_units
    unit = load_units(_units(tmp_path / 'units.json'))[0]
    runner = FakeBatchRunner()
    fetcher = UnifiedLvmsFetcher(lvms_config_path=tmp_path / 'lvms.json', sensitive_root=tmp_path,
        work_root=tmp_path / 'work', units=(unit,), run_batch=runner,
        today=lambda: today, history_from=start)

    fetcher.fetch_statistics()

    assert [(job.interval.created_from, job.interval.created_to) for job in runner.jobs] == expected


def test_interrupted_monthly_statistics_resumes_from_confirmed_archive_overlap(tmp_path):
    from molstat._statistics.units import load_units
    from molstat.failures import RunFailure
    unit = load_units(_units(tmp_path / 'units.json'))[0]
    completed = FakeBatchRunner()
    calls = []
    interrupted = True

    def runner(config, jobs_path, keys, **kwargs):
        report, = load_report_jobs(jobs_path)
        calls.append((report.interval.created_from, report.interval.created_to))
        if report.interval.created_from.month != report.interval.created_to.month:
            kwargs['error_reporter'](RunFailure('LVMS_TIMEOUT', 'report', retryable=True))
            return 2
        if interrupted and report.interval.created_from.month == 7:
            kwargs['error_reporter'](RunFailure('CANCELLED', 'batch'))
            return 130
        return completed(config, jobs_path, keys, **kwargs)

    fetcher = UnifiedLvmsFetcher(lvms_config_path=tmp_path / 'lvms.json', sensitive_root=tmp_path,
        work_root=tmp_path / 'work', units=(unit,), run_batch=runner,
        today=lambda: date(2026, 10, 21), history_from=date(2026, 6, 15))
    with pytest.raises(RunFailure, match='CANCELLED'):
        fetcher.fetch_statistics()
    assert calls == [(date(2026, 6, 15), date(2026, 10, 21)),
                     (date(2026, 6, 15), date(2026, 6, 30)),
                     (date(2026, 7, 1), date(2026, 7, 31))]
    interrupted = False
    calls.clear()

    fetcher.fetch_statistics()

    assert calls == [(date(2026, 6, 28), date(2026, 10, 21)),
                     (date(2026, 6, 28), date(2026, 6, 30)),
                     (date(2026, 7, 1), date(2026, 7, 31)),
                     (date(2026, 8, 1), date(2026, 8, 31)),
                     (date(2026, 9, 1), date(2026, 9, 30)),
                     (date(2026, 10, 1), date(2026, 10, 21))]


@pytest.mark.parametrize("key", ["solide", "fish", "lege", "hemato", "flow", "pre"])
def test_confirmed_empty_statistics_reports_are_never_retried(tmp_path, key):
    from unit_fixtures import default_unit_file
    from molstat.unit_settings import load_unit_file
    unit = load_unit_file(default_unit_file(key)).unit
    calls = []

    def runner(config, jobs_path, keys, **kwargs):
        calls.extend(keys)
        kwargs["on_no_rows"]()
        return 0

    fetcher = UnifiedLvmsFetcher(lvms_config_path=tmp_path / "lvms.json", sensitive_root=tmp_path,
        work_root=tmp_path / "work", units=(unit,), run_batch=runner, today=lambda: date(2026, 10, 21))
    reports = fetcher.fetch_statistics()[key]
    assert calls == [report.job_key for report in unit.reports]
    assert all(source is None for _, source in reports)
    assert not list(tmp_path.rglob("*.csv"))
