"""The TEST archive sets TEST_MODE at build time, independently of settings."""
import os
import re
from pathlib import Path


TEST_MODE = False
ROOT_FILE = Path(__file__).resolve().parents[2] / "TESTROT.txt"


def app_folder() -> str:
    return "MolStat_TEST" if TEST_MODE else "MolStat"


def local_root() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return base / app_folder()


def _check_path(path: Path, base: Path) -> None:
    # Windows may map the parent of MolStat_TEST to a UNC or profile path.
    # Only that parent may change. Keep the entire test subtree fixed.
    relative = path.relative_to(base)
    if ".." in relative.parts or path.resolve() != base.resolve(strict=True) / relative:
        raise ValueError("MolStat TEST tillater ikke omdirigering av testmapper eller filer.")


def check_local(path: Path) -> None:
    root = local_root()
    if not path.is_relative_to(root) or ".." in path.parts:
        raise ValueError("Ugyldig lokal testmappe.")
    base = root.parent.resolve(strict=True)
    actual = root.resolve()
    # Packaged Python can virtualize the app directory alone, leaving
    # LOCALAPPDATA itself unchanged. Never extend this exception to data.
    if actual != base / root.name:
        parts = actual.relative_to(base).parts if actual.is_relative_to(base) else ()
        if not (len(parts) == 5 and re.fullmatch(r"Python_[a-z0-9]{13}", parts[1], re.I)
                and actual == base / "Packages" / parts[1] / "LocalCache" / "Local" / root.name):
            raise ValueError("MolStat TEST tillater ikke ukjent omdirigering av lokal testmappe.")
    if path.resolve() != actual / path.relative_to(root):
        raise ValueError("MolStat TEST tillater ikke omdirigering av lokale testfiler.")


def test_roots() -> tuple[Path, Path]:
    from .config import MolStatSettings

    root = Path(ROOT_FILE.read_text(encoding="utf-8-sig").strip())
    if not root.is_absolute() or root.name != "MolStat_TEST" or ".." in root.parts:
        raise ValueError("TESTROT.txt må angi en absolutt sti til en egen MolStat_TEST-mappe.")
    data, output = root / "Datarot", root / "Publisering"
    for folder in (data, output):
        _check_path(folder, root.parent)
        if not folder.is_dir():
            raise ValueError(f"Opprett testmappen {folder} før oppstart.")
    production = local_root().parent / "MolStat" / "settings.json"
    if production.exists():
        settings = MolStatSettings.load(production)
        resolved_root = root.resolve(strict=True)
        for path in (settings.sensitive_root, settings.sharepoint_root):
            if path is None:
                continue
            resolved = path.resolve()
            if resolved_root.is_relative_to(resolved) or resolved.is_relative_to(resolved_root):
                raise ValueError("Testområdet overlapper med produksjon.")
    return data, output


def validate_settings(settings) -> None:
    if not TEST_MODE:
        return
    data, output = test_roots()
    if settings.lvms_config_path or settings.sharepoint_root is None:
        raise ValueError("Ugyldig oppsett for MolStat TEST.")
    if settings.sensitive_root != data or settings.sharepoint_root != output:
        raise ValueError("MolStat TEST krever de faste mappene Datarot og Publisering.")
    for relative in ("database", "database/backups", "data", "data/raw", "data/processed", "Prøvesøk.xlsx"):
        _check_path(data / relative, data)


def check_publication(destination: Path, files) -> None:
    if not TEST_MODE:
        return
    _, output = test_roots()
    if not destination.is_relative_to(output):
        raise ValueError("Publisering utenfor testområdet er sperret.")
    for path in (destination, *(destination / name for name in files)):
        if not path.is_relative_to(output):
            raise ValueError("Publisering utenfor testområdet er sperret.")
        _check_path(path, output)
