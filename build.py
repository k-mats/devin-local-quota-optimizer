"""Rebuild the self-contained Python archive and optionally the source zip."""
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

ROOT = Path(__file__).resolve().parent
OUT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist"
OUT.mkdir(parents=True, exist_ok=True)
APP = OUT / "devin-local-quota-optimizer.pyz"
LICENSE = ROOT / "LICENSE"
if not LICENSE.is_file():
    raise FileNotFoundError("The project LICENSE is required for distribution")


def write(archive, name, path):
    info = ZipInfo(name, (2026, 12, 29, 0, 0, 0))
    info.external_attr = 0o644 << 16
    info.compress_type = ZIP_DEFLATED
    archive.writestr(info, path.read_bytes())


with ZipFile(APP, "w") as z:
    write(z, "LICENSE", LICENSE)
    write(z, "icon.svg", ROOT / "app/icon.svg")
    for src in sorted((ROOT / "app").glob("*.py")):
        write(z, src.name, src)
print(APP)
if (ROOT / "README.md").is_file():
    with ZipFile(OUT / "devin-local-quota-optimizer-source.zip", "w") as z:
        write(z, "devin-local-quota-optimizer/LICENSE", LICENSE)
        for pat in ("README.md", "DEVELOPMENT.md", "docs/ja/README.md", "docs/ja/DEVELOPMENT.md",
                    "build.py", "app/*.py", "app/icon.svg", "tests/*.py"):
            for src in sorted(ROOT.glob(pat)):
                write(z, "devin-local-quota-optimizer/" + str(src.relative_to(ROOT)), src)
