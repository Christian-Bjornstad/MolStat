from datetime import datetime

import pytest

from molstat.archive import RawArchive
from molstat.database import MolStatDatabase
from molstat.excel_search import generate_search_workbook, read_excel_snapshot
from molstat.failures import RunFailure
from molstat.registry import OccurrenceInput, SampleRegistry
from molstat.system import MolStatSystem


NOW = datetime(2026, 11, 5, 12)


def database(path, samples):
    db = MolStatDatabase(path)
    db.migrate()
    for number in samples:
        SampleRegistry(db).register_occurrence(OccurrenceInput(
            "LVMS", number, "BCR-ABL1-OU", NOW, "statistics_ordered"), observed_at=NOW)
    return db


@pytest.mark.parametrize("samples", [[], ["SECOND", "00123"]])
@pytest.mark.parametrize("kind", ["statistics", "backlog"])
def test_different_registry_is_stopped_before_fetch_or_overwriting_workbook(tmp_path, samples, kind):
    original = database(tmp_path / "original.sqlite3", ["00123", "SECOND"])
    workbook = tmp_path / "Prøvesøk.xlsx"
    generate_search_workbook(read_excel_snapshot(original, generated_at=NOW), workbook)
    before = workbook.read_bytes()
    current = database(tmp_path / "current.sqlite3", samples)
    fetched = []

    def fetch(*args):
        fetched.append(True)
        raise AssertionError("A mismatched registry must stop before fetching")

    system = MolStatSystem(database=current, archive=RawArchive(tmp_path),
        statistics_processors={}, backlog_processor=None, publisher={},
        sharepoint_root=tmp_path / "public", work_root=tmp_path / "work",
        statistics_fetch=fetch, backlog_fetch=fetch, excel_search_path=workbook)
    with pytest.raises(RunFailure) as error:
        if kind == "statistics": system.run_statistics_unit("hemato")
        else: system.run_backlog_unit("hemato")
    assert error.value.code == "REGISTRY_IDENTITY_CONFLICT"
    assert fetched == []
    assert workbook.read_bytes() == before
    assert "00123" not in str(error.value)
    assert not (tmp_path / "public").exists()


def test_additional_older_sample_does_not_renumber_existing_workbook_ids(tmp_path):
    from molstat.identity_check import verify_workbook_identity

    db = database(tmp_path / "registry.sqlite3", ["00123", "SECOND"])
    workbook = tmp_path / "Prøvesøk.xlsx"
    generate_search_workbook(read_excel_snapshot(db, generated_at=NOW), workbook)
    original = SampleRegistry(db).molstat_ids()
    SampleRegistry(db).register_occurrence(OccurrenceInput(
        "LVMS", "00001", "HEMAVISION-OU", NOW, "statistics_ordered"), observed_at=NOW)
    verify_workbook_identity(db, workbook)
    assert SampleRegistry(db).molstat_ids() == {**original, "00001": "M-000003"}


def test_direct_excel_refresh_preserves_existing_file_on_registry_conflict(tmp_path):
    original = database(tmp_path / "original.sqlite3", ["00123"])
    workbook = tmp_path / "Prøvesøk.xlsx"
    generate_search_workbook(read_excel_snapshot(original, generated_at=NOW), workbook)
    before = workbook.read_bytes()
    system = object.__new__(MolStatSystem)
    system.database = database(tmp_path / "different.sqlite3", ["SECOND"])
    system.excel_search_path = workbook
    system._excel_now = lambda: NOW
    system._excel_failure_reporter = None
    assert system._refresh_excel_search() is False
    assert system.excel_status.status == "failed"
    assert workbook.read_bytes() == before


@pytest.mark.parametrize("values", [
    [("M-000001", "00123"), ("M-000001", "SECOND")],
    [("M-000001", "00123"), ("M-000002", "00123")],
    [("M-000001", 123)],
    [("=\"M-000001\"", "00123")],
])
def test_ambiguous_numeric_or_formula_identity_cells_are_rejected(tmp_path, values):
    import xlsxwriter
    from molstat.identity_check import verify_workbook_identity

    workbook = tmp_path / "Prøvesøk.xlsx"
    with xlsxwriter.Workbook(workbook) as book:
        sheet = book.add_worksheet("Prøver")
        sheet.write_row(0, 0, ["MolStat-ID", "Prøvenummer"])
        for index, pair in enumerate(values, start=1):
            sheet.write_row(index, 0, pair)
    db = database(tmp_path / "registry.sqlite3", ["00123", "SECOND"])
    with pytest.raises(RunFailure) as error:
        verify_workbook_identity(db, workbook)
    assert error.value.code == "REGISTRY_IDENTITY_SOURCE"
    assert "00123" not in str(error.value)
