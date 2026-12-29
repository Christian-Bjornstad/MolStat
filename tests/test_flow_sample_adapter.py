from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from molstat.lvms.flow_sample_adapter import daily_job, no_rows_visible, wait_for_result
from molstat.lvms.downloads import DownloadStatus
from molstat._statistics.flow_sample_runner import NoRows


def test_daily_job():
    job = daily_job(date(2024, 1, 2))
    assert job.report_id == "PAT-DIT-ANTALL-FLOW-TAKST-OU"
    assert job.interval.as_lvms() == ("02.01.2024", "02.01.2024")
    assert not job.analysis_codes


def test_origin_guard():
    page = Mock()
    page.current_origin.return_value = "https://other.invalid"
    with pytest.raises(RuntimeError):
        no_rows_visible(page, "https://example.invalid")
    page.evaluate_safe.assert_not_called()


@pytest.mark.parametrize("visible", [True, False])
def test_wait_no_rows_or_timeout(visible):
    page = Mock()
    page.current_origin.return_value = "https://example.invalid"
    page.evaluate_safe.return_value = visible
    detector = Mock()
    detector.poll.return_value = DownloadStatus.WAITING
    ticks = iter([0, 2])
    deps = SimpleNamespace(clock=lambda: next(ticks), sleeper=lambda _: None)
    with pytest.raises(NoRows if visible else TimeoutError):
        wait_for_result(page, "https://example.invalid", detector, deps, 1)


def test_wait_csv(tmp_path):
    path = tmp_path / "report.csv"
    path.write_text("Workitem/prosessteg,Count_Workitem/prosessteg,Count_SampleId\nFLOW-TAKST-OU,11,11\n")
    detector = Mock()
    detector.poll.return_value = DownloadStatus.DETECTED
    detector.detected_path.return_value = path
    deps = SimpleNamespace(clock=lambda: 0)
    assert wait_for_result(Mock(), "https://example.invalid", detector, deps, 1) == 11


def test_ambiguous_download():
    detector = Mock()
    detector.poll.return_value = DownloadStatus.AMBIGUOUS
    with pytest.raises(RuntimeError):
        wait_for_result(Mock(), "https://example.invalid", detector,
                        SimpleNamespace(clock=lambda: 0), 1)
