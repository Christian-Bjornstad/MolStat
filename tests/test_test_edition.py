import json
from pathlib import Path
from zipfile import ZipFile
import runpy
from datetime import date
from functools import partial

import pytest

from molstat import edition
from molstat.config import MolStatSettings
from molstat.services import DefaultServices
from molstat.ui.app import MainWindow
from molstat.empty_report_test import ReportCheck
from molstat.ui.report_check import ReportCheckDialog
from molstat.fetching import UnifiedLvmsFetcher
from molstat.lvms.report_job import load_report_jobs, batch_filename
from unit_fixtures import default_unit_file


@pytest.fixture
def tmp_path(tmp_path_factory):
    # Leave room for the run ID, attempt ID and full LVMS filename on Windows.
    return tmp_path_factory.mktemp("ms")


@pytest.fixture
def area(tmp_path, monkeypatch):
    (tmp_path / "local").mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(edition, "TEST_MODE", True)
    monkeypatch.setattr(edition, "ROOT_FILE", tmp_path / "TESTROT.txt")
    root = tmp_path / "approved/MolStat_TEST"
    (root / "Datarot").mkdir(parents=True)
    (root / "Publisering").mkdir()
    edition.ROOT_FILE.write_text(str(root), encoding="utf8")
    return root


@pytest.fixture
def fish(area):
    services = DefaultServices(area / "unused.json")
    fields = services.load_settings_fields()
    fields.update(enabled_solide="false", enabled_hemato="false", enabled_fish="true",
                  config_fish=str(default_unit_file("fish")), lvms_url="https://example.invalid/")
    services.save_settings_fields(fields)
    runtime, error = services.refresh_gui_runtime()
    assert runtime is not None, error
    return services


def test_simulation_uses_statistics_only_and_is_one_shot(fish, qtbot, monkeypatch):
    dialog = ReportCheckDialog(None, fish)
    qtbot.addWidget(dialog)
    assert dialog.choice() == ReportCheck("fish")
    assert dialog.report.count() == 2
    calls = []

    def empty(config, jobs, keys, **kwargs):
        calls.append(keys)
        kwargs["on_no_rows"]()
        return 0

    monkeypatch.setattr("molstat.empty_report_test.UnifiedLvmsFetcher",
                        partial(UnifiedLvmsFetcher, run_batch=empty))
    for mode in (0, 1):
        dialog.mode.setCurrentIndex(mode)
        result = fish.report_check_runner(dialog.choice()).run("report-check", "manual")
        assert result.status == "succeeded", result
        assert result.summary["empty_reports"] == 2
        assert len(calls) == mode
    assert calls == [(dialog.report.itemData(1),)]
    assert not list(fish.settings.sharepoint_root.rglob("*.csv"))
    assert not list(fish.settings.sensitive_root.rglob("*.csv"))


def test_test_button_runs_and_returns_to_normal(fish, qtbot, monkeypatch):
    runtime, error = fish.refresh_gui_runtime()
    assert not error
    window = MainWindow(runtime, fish)
    qtbot.addWidget(window)
    monkeypatch.setattr(ReportCheckDialog, "exec", lambda self: True)
    window.check_reports.click()
    qtbot.waitUntil(lambda: not window._workers, timeout=10000)
    assert "Simulering · Vellykket – ingen nye data" in window.overview.run_detail.text()
    assert window.orchestrator is runtime
    assert window.overview.unit_cards["fish"].run_button.isEnabled()


def test_test_button_absent_in_production(qtbot):
    window = MainWindow(None, None)
    qtbot.addWidget(window)
    assert not hasattr(window, "check_reports")


def test_simulated_fish_result_uses_history_and_new_orders(fish, monkeypatch):
    raw = fish.settings.sensitive_root / "data/raw/statistics/fish"
    raw.mkdir(parents=True, exist_ok=True)
    previous = raw / "PAT-DIT-RESULTATER-FISH-OU__2026-03-01__2026-03-07.csv"
    previous.write_text(
        "Sample ID;PID;Analyse;Tidspunkt analysebestilling;Tidspunkt analyseresultat;Tidspunkt godkjenning\n"
        "SAMPLE;PERSON;FISH-ALKBA-OU;01.03.2026 08:00:00;06.03.2026 08:00:00;07.03.2026 08:00:00\n",
        encoding="cp1252",
    )
    def batch(config, jobs, keys, **kwargs):
        assert keys == ("ordered",)
        job, = load_report_jobs(jobs)
        folder = kwargs["repository_root"] / "rådata"
        folder.mkdir()
        (folder / batch_filename(job)).write_text(
            "Sample ID;Analyse;Tidspunkt analysebestilling\nSAMPLE;FISH-ALKBA-OU;01.03.2026 08:00:00\n",
            encoding="cp1252",
        )
        return 0

    monkeypatch.setattr("molstat.empty_report_test.UnifiedLvmsFetcher",
                        partial(UnifiedLvmsFetcher, run_batch=batch))
    result = fish.report_check_runner(ReportCheck("fish", "answered")).run("report-check", "manual")
    assert result.status == "succeeded", result
    assert result.summary["empty_reports"] == 1
    assert list(raw.glob("*RESULTATER*.csv")) == [previous]
    for name in ("antall.csv", "resultater.csv"):
        path = fish.settings.sharepoint_root / "fish" / name
        assert "FISH-ALKBA-OU" in path.read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("empty", [True, False])
def test_date_check_never_archives_or_publishes(fish, monkeypatch, empty):
    day = date(2026, 1, 1)
    calls = []

    def batch(config, jobs, keys, **kwargs):
        job, = load_report_jobs(jobs)
        calls.append(job.interval)
        if empty:
            kwargs["on_no_rows"]()
        else:
            folder = kwargs["repository_root"] / "rådata"
            folder.mkdir()
            (folder / batch_filename(job)).write_text("synthetic")
        return 0

    monkeypatch.setattr("molstat.empty_report_test.UnifiedLvmsFetcher",
                        partial(UnifiedLvmsFetcher, run_batch=batch))
    report = fish._manual_import_definition("fish").unit.reports[1]
    choice = ReportCheck("fish", report.job_key, day)
    result = fish.report_check_runner(choice).run("report-check", "manual")
    assert result.status == "succeeded", result
    assert result.summary == {"dialog_detected": empty}
    assert len(calls) == 1 and calls[0].created_from == calls[0].created_to == day
    assert not list(fish.settings.sharepoint_root.rglob("*.csv"))
    assert not list(fish.settings.sensitive_root.rglob("*.csv"))


def redirect(monkeypatch, mappings):
    original = Path.resolve

    def resolve(path, strict=False):
        for source, target in mappings.items():
            if path.is_relative_to(source):
                return target / path.relative_to(source)
        return original(path, strict=strict)

    monkeypatch.setattr(Path, "resolve", resolve)


def test_packaged_python_redirects_only_app_folder(area, tmp_path, monkeypatch):
    local = edition.local_root()
    cache = local.parent / "Packages/Python_abc1234567890/LocalCache/Local"
    mappings = {local: cache / local.name}
    redirect(monkeypatch, mappings)
    services = DefaultServices(tmp_path / "unused.json")
    assert services.settings_path.resolve() == cache / "MolStat_TEST/settings.json"
    for name in ("edge-profile", "downloads", "lvms-config.json"):
        edition.check_local(local / name)
    mappings[local] = cache / "MolStat"
    with pytest.raises(ValueError, match="omdirigering"):
        edition.check_local(services.settings_path)
    mappings.clear()
    mappings[services.settings_path] = cache / "MolStat/settings.json"
    mappings[local] = cache / local.name
    with pytest.raises(ValueError, match="omdirigering"):
        edition.check_local(services.settings_path)


def test_mapped_profile_and_drive_keep_fixed_test_paths(area, tmp_path, monkeypatch):
    redirect(monkeypatch, {
        tmp_path / "local": tmp_path / "virtual-profile",
        area.parent: tmp_path / "network",
    })
    services = DefaultServices(tmp_path / "unused.json")
    edition.validate_settings(services.settings)
    edition.check_publication(area / "Publisering/solide", ["antall.csv"])
    MolStatSettings(tmp_path / "other", tmp_path / "network").save(
        tmp_path / "local/MolStat/settings.json"
    )
    with pytest.raises(ValueError, match="overlapper"):
        edition.test_roots()


def test_redirected_children_remain_blocked(area, tmp_path, monkeypatch):
    local = edition.local_root()
    destination = area / "Publisering/solide"
    mappings = {}
    redirect(monkeypatch, mappings)
    for path in (local, local / "settings.json", area, area / "Datarot", area / "Publisering"):
        mappings.clear()
        mappings[path] = tmp_path / "production"
        with pytest.raises(ValueError, match="omdirigering"):
            DefaultServices(tmp_path / "unused.json")
    for path in (destination, destination / "antall.csv"):
        mappings.clear()
        mappings[path] = tmp_path / "production"
        with pytest.raises(ValueError, match="omdirigering"):
            edition.check_publication(destination, ["antall.csv"])


def test_test_window_has_no_schedule_or_editable_roots(area, qtbot):
    services = DefaultServices(area / "unused.json")
    window = MainWindow(None, services)
    qtbot.addWidget(window)
    assert window.windowTitle() == "MolStat TEST"
    assert not window._schedule_timer.isActive()
    assert not window.settings_page.daily_time.isEnabled()
    assert not window.settings_page.sensitive_root.isEnabled()
    assert not window.settings_page.sharepoint_root.isEnabled()
    assert window.settings_page.lvms_url.isEnabled()
    assert window.settings_page.sensitive_root.text() == str(area / "Datarot")
    assert services.auto() == 2


def test_test_settings_and_lvms_are_isolated(area, tmp_path):
    production = tmp_path / "local/MolStat/settings.json"
    services = DefaultServices(production)
    assert services.settings_path == tmp_path / "local/MolStat_TEST/settings.json"
    values = services.load_settings_fields()
    values.update(lvms_url="https://example.invalid/", enabled_hemato="false", enabled_solide="false")
    services.save_settings_fields(values)
    assert not production.exists()
    local = services.settings_path.parent
    config = json.loads(services._ensure_lvms_config(local).read_text(encoding="utf8"))
    assert Path(config["profile_directory"]) == local / "edge-profile"
    assert Path(config["download_directory"]) == local / "downloads"
    assert DefaultServices(production).settings.sharepoint_root == area / "Publisering"
    for key in ("sharepoint_root", "sensitive_root"):
        with pytest.raises(ValueError):
            services.save_settings_fields({**values, key: str(tmp_path)})
    foreign = MolStatSettings(tmp_path / "prod", tmp_path / "sharepoint")
    foreign.export_to(tmp_path / "foreign.json")
    with pytest.raises(ValueError):
        services.import_settings(tmp_path / "foreign.json")
    foreign.save(services.settings_path)
    assert not DefaultServices(production)._settings_exist


def test_test_publication_rejects_escape_and_production_overlap(area, tmp_path):
    folder = area / "Publisering/solide"
    edition.check_publication(folder, ["antall.csv"])
    for destination in (area / "Datarot", tmp_path / "prod", folder / "../../prod"):
        with pytest.raises(ValueError):
            edition.check_publication(destination, ["antall.csv"])
    with pytest.raises(ValueError):
        edition.check_publication(folder, [str(tmp_path / "outside.csv")])
    MolStatSettings(tmp_path / "other", area.parent).save(tmp_path / "local/MolStat/settings.json")
    with pytest.raises(ValueError, match="overlapper"):
        edition.check_publication(folder, ["antall.csv"])


def test_test_archive_contains_current_source_and_only_test_starter(tmp_path):
    repo = Path(__file__).resolve().parents[1]
    archive = tmp_path / "test.zip"
    runpy.run_path(str(repo / "scripts/build_test.py"))["build"](archive)
    with ZipFile(archive) as package:
        assert package.testzip() is None
        top = {name.split("/")[1] for name in package.namelist()}
        assert top == {"src", "MOLSTAT_TEST_START.cmd", "start_molstat_test.py", "TESTROT.txt", "LES_MEG.txt"}
        assert b"TEST_MODE = True" in package.read("MolStat_TEST/src/molstat/edition.py")
        assert b"15694" in package.read("MolStat_TEST/MOLSTAT_TEST_START.cmd")
        for relative in ("src/molstat/fetching.py", "src/molstat/lvms/dialogs.py"):
            assert package.read("MolStat_TEST/" + relative) == (repo / relative).read_bytes()
        launcher = package.read("MolStat_TEST/start_molstat_test.py")
        assert b' / "MolStat"' not in launcher
        compile(launcher, "start_molstat_test.py", "exec")
