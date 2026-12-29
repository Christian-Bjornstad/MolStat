from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from .archive import RawArchive, remove_archived_download
from ._backlog.export import export_backlog_history
from .backlog import BacklogProcessor
from .database import MolStatDatabase
from .excel_search import publish_search_workbook, read_excel_snapshot
from .identity_check import verify_workbook_identity
from .lvms.report import ReportRequest
from .modules import DEFAULT_UNITS, JobKind, UnitRegistry
from .publisher import SharePointPublisher
from .delivery import deliver
from ._writer_lease import WriterLeaseLost, guarded_output
from .private_delivery import install_private_files
from .recovery import check_cancelled, retry_operation
from .failures import RunFailure
from .progress import emit_progress, plan_progress


FetchedReport = tuple[ReportRequest, Path]
# None is reserved for a confirmed LVMS no-rows dialog.
StatisticsReport = tuple[ReportRequest, Path | None]


@dataclass(frozen=True, slots=True)
class CapabilityRun:
    unit_key: str
    job_kind: JobKind | Literal["sample_counts"]
    summary: Mapping[str, object]
    error: BaseException | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class ExcelRefreshStatus:
    status: str
    generated_at: datetime
    error_type: str | None = None


class MolStatSystem:
    def __init__(
        self,
        *,
        database: MolStatDatabase,
        archive: RawArchive,
        statistics_processors: Mapping[str, Any],
        backlog_processor: BacklogProcessor,
        publisher: SharePointPublisher | Mapping[str, SharePointPublisher],
        sharepoint_root: Path,
        work_root: Path,
        statistics_fetch: Callable[
            [Sequence[str] | None],
            Mapping[str, Sequence[StatisticsReport]],
        ],
        backlog_fetch: Callable[[], FetchedReport],
        backlog_publisher: SharePointPublisher | None = None,
        excel_search_path: Path | None = None,
        excel_now: Callable[[], datetime] = datetime.now,
        excel_failure_reporter: Callable[[str, BaseException], None] | None = None,
        units: UnitRegistry = DEFAULT_UNITS,
        capability_errors: Mapping[tuple[str, JobKind], BaseException] | None = None,
        fetch_error: BaseException | None = None,
        flow_sample_counts: Callable[[], Mapping[str, object]] | None = None,
    ) -> None:
        self.database = database
        self.archive = archive
        self.statistics_processors = statistics_processors
        self.backlog_processor = backlog_processor
        self.publisher = publisher
        self.sharepoint_root = sharepoint_root
        self.work_root = work_root
        self.statistics_fetch = statistics_fetch
        self.backlog_fetch = backlog_fetch
        self.backlog_publisher = backlog_publisher
        self.excel_search_path = excel_search_path
        self._excel_now = excel_now
        self._excel_failure_reporter = excel_failure_reporter
        self.excel_status: ExcelRefreshStatus | None = None
        self.units = units
        self.capability_errors = dict(capability_errors or {})
        self.fetch_error = fetch_error
        self.flow_sample_counts = flow_sample_counts
        self._pending_excel: list[tuple[str, JobKind]] | None = None

    def run_statistics(self) -> dict[str, int]:
        fetched = self.statistics_fetch(None)
        totals = {"rows": 0, "units": len(fetched)}
        for unit_key, reports in fetched.items():
            summary = self._process_statistics(unit_key, reports)
            for key in ("rows", "empty_reports", "empty_units"):
                if key in summary:
                    totals[key] = totals.get(key, 0) + summary[key]
        return totals

    def run_statistics_unit(self, unit_key: str) -> dict[str, int]:
        self.units.require(unit_key).capability("statistics")
        self._require_capability_ready(unit_key, "statistics")
        if self.fetch_error is not None:
            raise self.fetch_error
        self._verify_registry_identity(unit_key)
        emit_progress(unit_key, 'statistics', 'fetching')
        fetched = self.statistics_fetch((unit_key,))
        if tuple(fetched) != (unit_key,):
            raise RuntimeError(
                f"Statistikkhenting returnerte ikke bare {unit_key}."
            )
        return self._process_statistics(unit_key, fetched[unit_key])

    def _process_statistics(
        self,
        unit_key: str,
        reports: Sequence[StatisticsReport],
    ) -> dict[str, int]:
        capability = self.units.require(unit_key).capability("statistics")
        self._require_capability_ready(unit_key, "statistics")
        processor = self.statistics_processors.get(unit_key)
        if processor is None:
            raise ValueError(f"Statistikkprosessor mangler for {unit_key}.")
        self._verify_registry_identity(unit_key)
        check_cancelled()
        empty = [request for request, source in reports if source is None]
        if empty and len(empty) == len(reports):
            return {"rows": 0, "units": 1, "empty_reports": len(empty), "empty_units": 1}
        archived = tuple(self._archive_and_remove((request, source))
                         for request, source in reports if source is not None)
        if empty:
            from .statistics import report_archives
            # One real archive per role selects the full revision-aware merge.
            archived += tuple(report_archives(archived[0].parent, request.report_name)[-1]
                              for request in empty)
        output_dir = self.work_root / unit_key / "statistics" / uuid4().hex
        check_cancelled()
        emit_progress(unit_key, 'statistics', 'processing')
        result = processor.process(unit_key, archived, output_dir)
        check_cancelled()
        if result.private_files:
            install_private_files(result.private_files, self.work_root / unit_key / "powerbi")
        active_publisher = (
            self.publisher[unit_key]
            if isinstance(self.publisher, Mapping)
            else self.publisher
        )
        emit_progress(unit_key, 'statistics', 'publishing')
        deliver(active_publisher,
            result.publication_files or {
                "antall.csv": result.antall,
                "resultater.csv": result.resultater,
            },
            self.sharepoint_root / capability.sharepoint_folder,
            output_dir,
        )
        excel_published = self._refresh_capability_excel(unit_key, "statistics")
        return {
            "rows": sum(int(value) for value in result.row_counts.values()),
            "units": 1,
            **({"empty_reports": len(empty)} if empty else {}),
            "excel_published": excel_published,
        }

    def run_backlog(self) -> dict[str, int]:
        return self.run_backlog_unit("hemato")

    def run_backlog_unit(self, unit_key: str) -> dict[str, int]:
        capability = self.units.require(unit_key).capability("backlog")
        self._require_capability_ready(unit_key, "backlog")
        if self.fetch_error is not None:
            raise self.fetch_error
        self._verify_registry_identity(unit_key)
        fetch = getattr(self, "backlog_fetchers", {}).get(unit_key, self.backlog_fetch)
        processor = getattr(self, "backlog_processors", {}).get(unit_key, self.backlog_processor)
        publisher = getattr(self, "backlog_publishers", {}).get(unit_key, self.backlog_publisher)
        emit_progress(unit_key, 'backlog', 'fetching')
        request, source = fetch()
        if request.kind != "backlog" or request.unit != unit_key:
            raise ValueError("Restanserapporten har feil type eller enhet.")
        archived = self._archive_and_remove((request, source))
        check_cancelled()
        emit_progress(unit_key, 'backlog', 'processing')
        imported = processor.import_snapshot(
            archived,
            self.database,
            date_from=request.date_from,
            date_to=request.date_to,
        )
        check_cancelled()
        published_rows = 0
        if publisher is not None:
            emit_progress(unit_key, 'backlog', 'publishing')
            filename = capability.publication_files[0][0]
            output_dir = self.work_root / unit_key / "backlog" / uuid4().hex
            candidate = output_dir / filename
            published_rows = export_backlog_history(
                self.database,
                candidate,
                unit_key=unit_key,
            )
            deliver(publisher,
                {filename: candidate},
                self.sharepoint_root / capability.sharepoint_folder,
                output_dir,
            )
        with self.database.read_connection() as connection:
            snapshots = int(
                connection.execute(
                    """
                    SELECT COUNT(DISTINCT observed_at)
                    FROM backlog_snapshot
                    WHERE unit_key = ?
                    """,
                    (unit_key,),
                ).fetchone()[0]
            )
        excel_published = self._refresh_capability_excel(unit_key, "backlog")
        return {
            "rows": imported.rows_read,
            "invalid": imported.invalid_rows,
            "excluded": imported.excluded_rows,
            "snapshots": snapshots,
            "published_rows": published_rows,
            "excel_published": excel_published,
        }

    def _refresh_capability_excel(self, unit_key: str, kind: JobKind) -> bool:
        if unit_key not in {"hemato", "solide"}:
            return False
        pending = getattr(self, "_pending_excel", None)
        if pending is not None:
            pending.append((unit_key, kind))
            return False
        emit_progress(unit_key, kind, 'excel')
        return self._refresh_excel_search()

    def _verify_registry_identity(self, unit_key: str) -> None:
        path = getattr(self, "excel_search_path", None)
        if unit_key in {"hemato", "solide"} and path is not None:
            retry_operation(lambda: verify_workbook_identity(self.database, path),
                            stage="registry_identity_check")

    def _refresh_excel_search(self) -> bool:
        if self.excel_search_path is None:
            return False
        generated_at = self._excel_now()
        try:
            self._verify_registry_identity("hemato")
            snapshot = retry_operation(
                lambda: read_excel_snapshot(self.database, generated_at=generated_at),
                stage="excel_search_snapshot",
            )
            with guarded_output():
                result = publish_search_workbook(snapshot, self.excel_search_path)
        except WriterLeaseLost:
            raise
        except Exception as exc:
            if isinstance(exc, RunFailure) and exc.code == "CANCELLED":
                raise
            self.excel_status = ExcelRefreshStatus(
                "failed",
                generated_at,
                type(exc).__name__,
            )
            if self._excel_failure_reporter is not None:
                try:
                    self._excel_failure_reporter("excel_search_refresh_failed", exc)
                except Exception:
                    pass
            return False
        self.excel_status = ExcelRefreshStatus(result.status, generated_at)
        return result.status == "published"

    def _run_capability(
        self,
        unit_key: str,
        job_kind: JobKind,
    ) -> Mapping[str, object]:
        if job_kind == "statistics":
            return self.run_statistics_unit(unit_key)
        if job_kind == "backlog":
            return self.run_backlog_unit(unit_key)
        raise ValueError(f"Ukjent kapabilitet: {job_kind}")

    def _require_capability_ready(self, unit_key: str, job_kind: JobKind) -> None:
        error = self.capability_errors.get((unit_key, job_kind))
        if error is not None:
            raise error

    def run_unit(self, unit_key: str) -> tuple[CapabilityRun, ...]:
        unit = self.units.require(unit_key)
        if unit.status != "active":
            raise ValueError(f"Enheten {unit.display_name} kommer senere.")
        plan_progress(len(unit.capabilities))
        return self._run_capabilities(tuple((unit.key, capability.job_kind) for capability in unit.capabilities))

    def run_all(
        self, enabled_units: Sequence[str]
    ) -> tuple[CapabilityRun, ...]:
        for key in enabled_units:
            self.units.require(key)
        jobs = tuple((unit.key, capability.job_kind)
            for unit in self.units.active(enabled_units) for capability in unit.capabilities)
        extra = getattr(self, "flow_sample_counts", None) if "flow" in enabled_units else None
        plan_progress(len(jobs) + int(extra is not None))
        results = self._run_capabilities(jobs)
        if extra is None:
            return results
        check_cancelled()
        emit_progress("flow", "sample_counts", "started")
        try:
            summary = extra()
            check_cancelled()
        except WriterLeaseLost:
            raise
        except Exception as error:
            if isinstance(error, RunFailure) and error.code == "CANCELLED":
                raise
            emit_progress("flow", "sample_counts", "failed")
            return (*results, CapabilityRun("flow", "sample_counts", {}, error))
        emit_progress("flow", "sample_counts", "finished")
        return (*results, CapabilityRun("flow", "sample_counts", summary))

    def run_job(
        self,
        job_kind: JobKind,
        enabled_units: Sequence[str],
    ) -> tuple[CapabilityRun, ...]:
        units = self.units.for_job(job_kind, enabled_units)
        plan_progress(len(units))
        return self._run_capabilities(tuple((unit.key, job_kind) for unit in units))

    def _run_capabilities(self, jobs: Sequence[tuple[str, JobKind]]) -> tuple[CapabilityRun, ...]:
        if len(jobs) < 2:
            return tuple(self._capture_capability(unit, kind) for unit, kind in jobs)
        # Build the shared workbook from the final database once, rather than
        # rewriting all historical samples after every capability in this batch.
        pending: list[tuple[str, JobKind]] = []
        self._pending_excel = pending
        try:
            results = tuple(self._capture_capability(unit, kind) for unit, kind in jobs)
        finally:
            self._pending_excel = None
        if not pending:
            return results
        check_cancelled()
        unit, kind = pending[-1]
        emit_progress(unit, kind, 'excel')
        published = self._refresh_excel_search()
        emit_progress(unit, kind, 'finished')
        return tuple(
            replace(result, summary={**result.summary, "excel_published": published})
            if (result.unit_key, result.job_kind) in pending and "excel_published" in result.summary else result
            for result in results
        )

    def _capture_capability(
        self,
        unit_key: str,
        job_kind: JobKind,
    ) -> CapabilityRun:
        check_cancelled()
        emit_progress(unit_key, job_kind, 'started')
        try:
            summary = self._run_capability(unit_key, job_kind)
            check_cancelled()
        except WriterLeaseLost:
            raise
        except Exception as error:
            if isinstance(error, RunFailure) and error.code == "CANCELLED":
                raise
            emit_progress(unit_key, job_kind, 'failed')
            return CapabilityRun(unit_key, job_kind, {}, error=error)
        emit_progress(unit_key, job_kind, 'finished')
        return CapabilityRun(unit_key, job_kind, summary)

    def public_snapshot(self, now: datetime) -> dict[str, object]:
        if self.backlog_processor is None:
            from ._backlog.dashboard import DashboardSnapshot

            return DashboardSnapshot(
                generated_at=now, unit_label="Ingen aktiv restanseenhet",
                is_stale=True, analyses=(), empty_analysis_count=0,
            ).to_public_dict()
        return self.backlog_processor.public_snapshot(self.database, now)

    def _archive_and_remove(self, fetched: FetchedReport) -> Path:
        request, source = fetched
        archived = self.archive.store(source, request)
        remove_archived_download(
            source, self.archive.sensitive_root,
            failure_reporter=self._excel_failure_reporter,
        )
        return archived.path
