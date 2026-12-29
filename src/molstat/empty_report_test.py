"""One-shot checks for the separate TEST edition."""
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from . import edition
from .fetching import UnifiedLvmsFetcher, _statistics_job
from .storage_layout import StorageLayout


@dataclass(frozen=True)
class ReportCheck:
    unit: str
    report: str | None = None  # None simulates all reports empty.
    day: date | None = None  # A date requests one real LVMS export.


def check_reports(services, choice: ReportCheck):
    if not edition.TEST_MODE:
        raise ValueError("Bare tilgjengelig i MolStat TEST.")
    edition.validate_settings(services.settings)
    unit = services._manual_import_definition(choice.unit).unit
    report = unit.report_by_key(choice.report) if choice.report is not None else None
    root = services.settings.sensitive_root
    jobs = StorageLayout(root).raw_root / ".jobs"
    config = (services._ensure_lvms_config(edition.local_root()) if report
              else edition.local_root() / "lvms-config.json")
    fetcher = UnifiedLvmsFetcher(
        lvms_config_path=config, sensitive_root=root, work_root=jobs, units=(unit,),
    )
    if choice.day is not None:
        if report is None:
            raise ValueError("Velg en rapport.")
        job = _statistics_job(unit, report, choice.day, choice.day)
        jobs.mkdir(parents=True, exist_ok=True)
        # No checkpoints, archive, processor or publisher for a date probe.
        with TemporaryDirectory(dir=jobs, prefix="probe-") as folder:
            parts = fetcher._fetch_report_parts(job, Path(folder), budget=[0], split_on_failure=False)
            return {"dialog_detected": not parts}

    real_batch = fetcher.run_batch

    def simulate(config_path, jobs_path, keys, **options):
        if report is None or keys == (report.job_key,):
            options["on_no_rows"]()
            return 0
        return real_batch(config_path, jobs_path, keys, **options)

    fetcher.run_batch = simulate
    system = services._build_system(require_statistics=True, require_lvms=False)
    system.statistics_fetch = fetcher.fetch_statistics
    if report is None:
        # Keep even pathology bootstrap markers out of the existing archive.
        jobs.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=jobs, prefix="empty-") as folder:
            fetcher.sensitive_root = Path(folder)
            fetcher.work_root = Path(folder)
            runs = system.run_job("statistics", (unit.key,))
    else:
        runs = system.run_job("statistics", (unit.key,))
    return tuple(replace(run, summary={**run.summary, "simulated": True}) for run in runs)
