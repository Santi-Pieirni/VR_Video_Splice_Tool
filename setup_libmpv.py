"""Download the pinned libmpv build, verify it and unpack the DLL."""

import hashlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

URL = (
    "https://github.com/shinchiro/mpv-winbuild-cmake/releases/download/20261210/"
    "mpv-dev-x86_64-20261210-git-afd386480c.7z"
)
SHA256 = "9f7cb0c52e4e1297aa5ab2e33fe59273b81646a8d93b9361042d8d4c875d3af5"
DLL = "libmpv-2.dll"
TARGET = Path(__file__).resolve().parent / "python_app" / DLL


def find_7zip():
    default = Path("C:/Program Files/7-Zip/7z.exe")
    return str(default) if default.is_file() else shutil.which("7z")


def main():
    if TARGET.exists():
        print(f"{DLL} is already installed")
        return 0
    seven_zip = find_7zip()
    if not seven_zip:
        print(
            "7-Zip is needed to unpack libmpv: https://www.7-zip.org", file=sys.stderr
        )
        return 1
    print(f"Downloading {URL}")
    with urllib.request.urlopen(URL, timeout=60) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        print("Checksum mismatch; nothing was installed", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / "libmpv.7z"
        archive.write_bytes(data)
        subprocess.run(
            [seven_zip, "e", str(archive), f"-o{folder}", DLL, "-y"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        shutil.copyfile(Path(folder) / DLL, TARGET)
    print(f"Installed {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
