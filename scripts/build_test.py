"""Build the separate Python FELLES archive from the current working tree."""
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def build(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as package:
        def add(name, content):
            package.writestr("MolStat_TEST/" + name, content)

        for path in sorted((ROOT / "src/molstat").rglob("*")):
            if path.suffix not in {".py", ".css", ".html", ".js", ".ico", ".svg", ".png"}:
                continue
            if path.is_symlink() or not path.resolve().is_relative_to(ROOT / "src/molstat"):
                raise ValueError(path)
            name = path.relative_to(ROOT).as_posix()
            content = path.read_bytes()
            if name == "src/molstat/lvms/__init__.py":
                content = re.sub(rb" \(local checkout [^\r\n)]+\)", b"", content)
            if path.suffix not in {".ico", ".png"} and re.search(
                rb"(?i)[a-z]:[\\/](?:users|documents and settings)[\\/]|/(?:home|users)/", content
            ):
                raise ValueError(f"Lokal brukersti i {name}")
            if name == "src/molstat/edition.py":
                if content.count(b"TEST_MODE = False") != 1:
                    raise ValueError("Ukjent utgave av edition.py")
                content = content.replace(b"TEST_MODE = False", b"TEST_MODE = True")
            add(name, content)

        launcher = (ROOT / "start_python_felles.py").read_text(encoding="utf-8")
        launcher = launcher.replace('/ "MolStat"', '/ "MolStat_TEST"')
        marker = "        from molstat.cli import main as app_main"
        if launcher.count(marker) != 1 or launcher.count('/ "MolStat_TEST"') != 3:
            raise ValueError("Kontroller Python FELLES-starteren")
        launcher = launcher.replace(marker, """        from molstat import edition
        if not edition.TEST_MODE:
            raise RuntimeError("Mangler MolStat TEST. Pakk ut på nytt i egen mappe.")
""" + marker)
        add("start_molstat_test.py", launcher)
        cmd = (ROOT / "MOLSTAT_START.cmd").read_text(encoding="utf-8")
        if cmd.count("start_python_felles.py") != 1:
            raise ValueError("Kontroller Ivanti-starteren")
        cmd = cmd.replace("start_python_felles.py", "start_molstat_test.py")
        cmd = cmd.replace("@echo off", "@echo off\ntitle MolStat TEST\necho MolStat TEST")
        add("MOLSTAT_TEST_START.cmd", cmd.replace("\n", "\r\n"))
        add("TESTROT.txt", "")
        add("LES_MEG.txt", (ROOT / "docs/MOLSTAT-TEST.md").read_bytes())


if __name__ == "__main__":
    build(ROOT / "dist/MolStat_TEST.zip")
