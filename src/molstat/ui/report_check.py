from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import QComboBox, QDateEdit, QDialog, QFormLayout, QLabel, QPushButton

from ..empty_report_test import ReportCheck
from ..modules import DEFAULT_UNITS


class ReportCheckDialog(QDialog):
    def __init__(self, parent, services):
        super().__init__(parent)
        self.setWindowTitle("MolStat TEST · Ingen rader")
        self.setMinimumWidth(460)
        form = QFormLayout(self)
        self.unit = QComboBox()
        for unit in DEFAULT_UNITS.for_job("statistics", services.settings.enabled_units):
            self.unit.addItem(unit.display_name, unit.key)
        self.mode = QComboBox()
        self.mode.addItems(["Simuler alle tomme", "Simuler én tom", "Test dato i LVMS"])
        self.report = QComboBox()
        self.day = QDateEdit(QDate.currentDate())
        self.day.setCalendarPopup(True)
        self.day.setDisplayFormat("dd.MM.yyyy")
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.start = QPushButton("Kjør test én gang")
        self.start.clicked.connect(self.accept)
        form.addRow("Enhet", self.unit)
        form.addRow("Test", self.mode)
        form.addRow("Rapport", self.report)
        form.addRow("Dato", self.day)
        form.addRow(self.note)
        form.addRow(self.start)

        def refresh():
            mode = self.mode.currentIndex()
            self.report.setEnabled(mode != 0)
            self.day.setEnabled(mode == 2)
            self.note.setText((
                "Ingen LVMS-kall. Kontrollerer at behandling og publisering hoppes over.",
                "Øvrige rapporter hentes fra LVMS. Ved treff oppdateres testarkivet og "
                "testpubliseringen. Den valgte rapporten må ha historikk.",
                "Henter én rapport fra LVMS for valgt dag. Eventuell CSV slettes uten "
                "arkivering eller publisering. LVMS kan avvise fremtidige datoer.",
            )[mode])
            self.start.setEnabled(self.report.count() > 0)
            if not self.report.count():
                self.note.setText("Kontroller enhetsfilen i Innstillinger.")

        def load_reports():
            self.report.clear()
            if self.unit.currentData():
                try:
                    unit = services._manual_import_definition(self.unit.currentData()).unit
                    for report in unit.reports:
                        self.report.addItem(report.report_id, report.job_key)
                except (ValueError, OSError):
                    pass
            self.mode.model().item(1).setEnabled(self.report.count() >= 2)
            self.mode.setCurrentIndex(0)
            refresh()

        self.unit.currentIndexChanged.connect(load_reports)
        self.mode.currentIndexChanged.connect(refresh)
        load_reports()

    def choice(self):
        mode = self.mode.currentIndex()
        return ReportCheck(self.unit.currentData(), self.report.currentData() if mode else None,
                           self.day.date().toPyDate() if mode == 2 else None)
