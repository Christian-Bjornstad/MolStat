"""Count exact requested analyses; a panel's parameters are not extra orders."""
import csv
import pytest

from molstat._statistics.processing import process_reports


FIELDS = ["Sample ID", "Analyse", "Tidspunkt opprettet", "Tidspunkt analysebestilling",
          "Tidspunkt analyseresultat", "Tidspunkt godkjenning"]


def export(path, rows):
    with path.open("w", encoding="cp1252", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(FIELDS)
        for sample, code, ordered in rows:
            writer.writerow([sample, code, "01.11.2026 08:00", ordered,
                             "03.11.2026 10:00", "04.11.2026 10:00"])


def test_panel_parameters_require_their_own_exact_order(tmp_path):
    ordered, answered, extraction = [tmp_path / (name + ".csv") for name in ("ordered", "answered", "extraction")]
    when = "02.11.2026 09:00"
    export(ordered, [("PANEL", "HEMAVISION-OU", when), ("DIRECT", "BCR-ABL1-OU", when)])
    export(answered, [("PANEL", "HEMAVISION-OU", when),
                      ("PANEL", "BCR-ABL1-OU", when),
                      ("PANEL", "CBFB-MYH11-OU", when),
                      ("DIRECT", "BCR-ABL1-OU", when),
                      ("DIRECT", "BCR-ABL1-OU EXTRA", when)])
    export(extraction, [])
    counts = process_reports(ordered, answered, extraction,
        {"HEMAVISION-OU", "BCR-ABL1-OU", "CBFB-MYH11-OU"}, tmp_path / "out",
        molstat_ids={"PANEL": "M-000001", "DIRECT": "M-000002"})
    assert counts == {"antall": 2, "resultater": 2}
    with (tmp_path / "out/resultater.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter=";"))
    assert {(r["MolStat-ID"], r["Analyse"]) for r in rows} == {
        ("M-000001", "HEMAVISION-OU"), ("M-000002", "BCR-ABL1-OU")}


def test_separate_fusion_order_on_same_panel_sample_is_retained(tmp_path):
    ordered, answered, extraction = [tmp_path / (name + ".csv") for name in ("ordered", "answered", "extraction")]
    panel_time, direct_time = "02.11.2026 09:00", "02.11.2026 11:00"
    requests = [("SAME", "HEMAVISION-OU", panel_time), ("SAME", "BCR-ABL1-OU", direct_time)]
    export(ordered, requests)
    export(answered, requests + [("SAME", "BCR-ABL1-OU", panel_time)])
    export(extraction, [])
    counts = process_reports(ordered, answered, extraction,
        {"HEMAVISION-OU", "BCR-ABL1-OU"}, tmp_path / "out", molstat_ids={"SAME": "M-000001"})
    assert counts == {"antall": 2, "resultater": 2}


@pytest.mark.parametrize("result_item,result_time,expected", [
    ("PANEL-PARAMETER", "02.11.2026 09:00", 0),
    ("ACTUAL-ORDER", "02.11.2026 11:00", 1),
])
def test_explicit_workitem_controls_order_identity(tmp_path, result_item, result_time, expected):
    ordered, answered, extraction = [tmp_path / (name + ".csv") for name in ("ordered", "answered", "extraction")]
    for path, workitem, when in ((ordered, "ACTUAL-ORDER", "02.11.2026 09:00"),
                                 (answered, result_item, result_time)):
        with path.open("w", encoding="cp1252", newline="") as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(FIELDS + ["WorkItem"])
            writer.writerow(["SAME", "BCR-ABL1-OU", "01.11.2026 08:00", when,
                             "03.11.2026 10:00", "04.11.2026 10:00", workitem])
    export(extraction, [])
    counts = process_reports(ordered, answered, extraction,
        {"BCR-ABL1-OU"}, tmp_path / "out", molstat_ids={"SAME": "M-000001"})
    assert counts == {"antall": 1, "resultater": expected}
