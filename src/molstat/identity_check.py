"""Keep an existing private search workbook and the live registry on one ID map."""
from __future__ import annotations

from pathlib import Path
import posixpath
import re
from xml.etree import ElementTree as ET
import zipfile

from .database import MolStatDatabase
from .failures import RunFailure
from .registry import SampleRegistry, normalize_identifier


NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _cell_text(cell, strings: list[str]) -> str:
    if cell.find(NS + "f") is not None:
        raise ValueError("Identity cells must contain literal text")
    kind = cell.get("t")
    if kind == "s":
        index = int(cell.findtext(NS + "v", "-1"))
        if not 0 <= index < len(strings):
            raise ValueError("Invalid shared string reference")
        return strings[index]
    if kind == "inlineStr":
        return "".join(t.text or "" for t in cell.iter(NS + "t"))
    if kind == "str":
        return cell.findtext(NS + "v", "")
    raise ValueError("Identity cells must be stored as text")


def _workbook_identities(path: Path) -> dict[str, str]:
    with zipfile.ZipFile(path) as archive:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        sheet = next((s for s in workbook.iter(NS + "sheet") if s.get("name") == "Prøver"), None)
        if sheet is None:
            raise ValueError("Missing sample sheet")
        links = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        link = next((r for r in links if r.get("Id") == sheet.get(REL + "id")), None)
        if link is None or link.get("TargetMode") == "External":
            raise ValueError("Missing internal sample worksheet")
        target = link.get("Target", "")
        member = posixpath.normpath(target.lstrip("/") if target.startswith("/") else "xl/" + target)
        if not member.startswith("xl/worksheets/"):
            raise ValueError("Invalid sample worksheet path")
        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            with archive.open("xl/sharedStrings.xml") as stream:
                for _, element in ET.iterparse(stream):
                    if element.tag == NS + "si":
                        strings.append("".join(t.text or "" for t in element.iter(NS + "t")))
                        element.clear()
        identities, reverse = {}, {}
        header = False
        with archive.open(member) as stream:
            for _, element in ET.iterparse(stream):
                if element.tag != NS + "row":
                    continue
                cells = {re.sub(r"\d+$", "", c.get("r", "")): c for c in element if c.tag == NS + "c"}
                if "A" not in cells and "B" not in cells:
                    element.clear()
                    continue
                if "A" not in cells or "B" not in cells:
                    raise ValueError("Incomplete identity row")
                key = _cell_text(cells["A"], strings).strip()
                sample = normalize_identifier(_cell_text(cells["B"], strings))
                if not header:
                    if key != "MolStat-ID" or sample != "PRØVENUMMER":
                        raise ValueError("Invalid identity columns")
                    header = True
                else:
                    if not re.fullmatch(r"M-\d{6,}", key) or not sample:
                        raise ValueError("Invalid identity value")
                    if (sample in identities and identities[sample] != key) or (key in reverse and reverse[key] != sample):
                        raise ValueError("Conflicting workbook identities")
                    identities[sample], reverse[key] = key, sample
                element.clear()
        if not header:
            raise ValueError("Missing identity header")
        return identities


def verify_workbook_identity(database: MolStatDatabase, workbook: Path) -> None:
    """Reject reset/swapped registries before any existing IDs can be overwritten."""
    if not workbook.is_file():
        return
    try:
        previous = _workbook_identities(workbook)
    except (KeyError, ValueError, IndexError, ET.ParseError, zipfile.BadZipFile) as exc:
        raise RunFailure("REGISTRY_IDENTITY_SOURCE", "registry_identity_check") from exc
    current = SampleRegistry(database).molstat_ids()
    if any(current.get(sample) != key for sample, key in previous.items()):
        raise RunFailure("REGISTRY_IDENTITY_CONFLICT", "registry_identity_check")
