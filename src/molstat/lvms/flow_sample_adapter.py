"""Experimental single-day adapter. Requires a controlled LVMS pilot."""
from __future__ import annotations

import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path
from uuid import uuid4

from molstat._statistics.flow_sample_counts import REPORT_ID, TIMEOUT_SECONDS, parse_report
from molstat._statistics.flow_sample_runner import NoRows
from molstat.lvms.batch_runner import _default_dependencies, _wait_for_page
from molstat.lvms.browser_runtime import BrowserCleanupError, close_owned, open_page
from molstat.lvms.cdp import CdpTimeout
from molstat.lvms.dialogs import no_rows_visible
from molstat.lvms.downloads import DownloadStatus
from molstat.lvms.dom_actions import DocumentDomActions
from molstat.lvms.report_job import ReportInterval, ReportJob

from molstat.recovery import check_cancelled, uncancellable_cleanup
from molstat._writer_lease import checkpoint_writer_lease

NO_ROWS_MESSAGE = "Kunne ikke opprette rapporten. Melding: Ingen rader stemmer overens med ditt valg"


def daily_job(day: date) -> ReportJob:
    return ReportJob("flow-sample-count", "PRODSTAT", "PATOLOGI", REPORT_ID,
                     (), ReportInterval(day, day), "flow-sample-count")


def wait_for_result(page, origin, detector, dependencies, deadline):
    while dependencies.clock() < deadline:
        check_cancelled()
        status = detector.poll()
        if status == DownloadStatus.DETECTED:
            path = detector.detected_path()
            if not isinstance(path, Path):
                raise RuntimeError("Missing completed download")
            return parse_report(path)
        if status in {DownloadStatus.AMBIGUOUS, DownloadStatus.MISSING}:
            raise RuntimeError("Download integrity failure")
        if no_rows_visible(page, origin):
            raise NoRows
        dependencies.sleeper(0.5)
    raise TimeoutError("FLOW export timed out")


class FlowSampleAdapter:
    """Fresh owned browser and isolated download directory for each date."""

    def __init__(self, config, dependencies=None, *, fast_form=False):
        self.config = config
        self.dependencies = dependencies or _default_dependencies()
        self.blocked = False
        if fast_form and dependencies is not None:
            raise ValueError('Fast form requires default browser dependencies')
        if fast_form:
            self.dependencies = replace(self.dependencies, actions_factory=lambda page, origin:
                DocumentDomActions(page, origin, action_delay_seconds=0.5,
                                   sleep=self.dependencies.sleeper))

    def __call__(self, day: date) -> int:
        check_cancelled()
        checkpoint_writer_lease()
        marker = self.config.download_directory / '.flow-browser-active'
        if self.blocked or marker.exists():
            raise BrowserCleanupError("Previous browser cleanup failed")
        if day >= date.today():
            raise ValueError("Only completed calendar days are allowed")
        active = self.dependencies
        config = self.config
        directory = (config.download_directory / f".flow-sample-{uuid4().hex}").resolve()
        directory.mkdir(parents=True, exist_ok=False)
        edge = connection = None
        # An interrupted process must not silently start another owned browser.
        marker.touch(exist_ok=False)
        try:
            edge, connection, page = open_page(
                replace(config, download_directory=directory), active)
            page.configure_downloads(directory)
            actions = active.actions_factory(page, config.expected_origin)
            navigator = active.navigator_factory(config.expected_origin, active.clock, active.sleeper)
            navigator.reach(page, actions, stage=lambda _: None)
            form = active.form_factory(page, actions, config.expected_origin,
                                       active.clock, active.sleeper)
            contract = _wait_for_page(page, config.expected_origin, active)
            actions.activate(contract.clear)
            form.wait_until_clear()
            contract = _wait_for_page(page, config.expected_origin, active)
            form.populate(contract, daily_job(day))
            contract = _wait_for_page(page, config.expected_origin, active)
            page.configure_downloads(directory)
            detector = active.detector_factory(directory)
            detector.start()
            deadline = active.clock() + TIMEOUT_SECONDS
            if hasattr(page, "set_deadline"):
                page.set_deadline(deadline)
            check_cancelled()
            checkpoint_writer_lease()
            actions.activate(contract.export)
            return wait_for_result(page, config.expected_origin, detector, active, deadline)
        except BrowserCleanupError:
            self.blocked = True
            raise
        except CdpTimeout as exc:
            raise TimeoutError("FLOW browser timeout") from exc
        finally:
            with uncancellable_cleanup():
                cleanup_failed = close_owned(connection, edge)
            if cleanup_failed:
                self.blocked = True
                raise BrowserCleanupError("Owned browser cleanup failed")
            if not self.blocked:
                marker.unlink()
                shutil.rmtree(directory)
