"""Create build/function-source.zip for Terraform with reproducible content."""

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ("main.py", "requirements.txt")


def build(target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            # Fixed metadata and line endings: same source, same hash everywhere.
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o644 << 16
            content = (ROOT / "app" / name).read_bytes().replace(b"\r\n", b"\n")
            archive.writestr(info, content, zipfile.ZIP_DEFLATED)
    return target


if __name__ == "__main__":
    print(build(ROOT / "build" / "function-source.zip"))
