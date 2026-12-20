"""Push KMZ/KML straight into ATAK's overlay folder over adb.

Useful for a single tethered device with no TAK server in the picture. ATAK
picks up files dropped in atak/overlays/ on its next scan.
"""

from __future__ import annotations

import subprocess
import tempfile
import zipfile
from pathlib import Path

DEFAULT_REMOTE = "/sdcard/atak/overlays"


class AdbPublisher:
    kind = "adb"

    def __init__(self, serial: str | None = None, remote_dir: str = DEFAULT_REMOTE) -> None:
        self.serial = serial
        self.remote_dir = remote_dir

    def _adb(self, *args: str) -> subprocess.CompletedProcess:
        cmd = ["adb"]
        if self.serial:
            cmd += ["-s", self.serial]
        cmd += list(args)
        return subprocess.run(cmd, capture_output=True, text=True, timeout=300)

    def publish(self, filename: str, data: bytes, dry_run: bool = False) -> str:
        """Unpack the package and push its overlay payload to the device."""
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            pushed = []
            with zipfile.ZipFile(_spool(data, tmpdir)) as zf:
                for entry in zf.namelist():
                    if entry.startswith("MANIFEST/") or entry.endswith("/"):
                        continue
                    name = entry.rsplit("/", 1)[-1]
                    local = tmpdir / name
                    local.write_bytes(zf.read(entry))
                    pushed.append(name)
                    if not dry_run:
                        result = self._adb("push", str(local), f"{self.remote_dir}/{name}")
                        if result.returncode != 0:
                            raise RuntimeError(f"adb push {name} failed: {result.stderr.strip()}")
        prefix = "[dry-run] would push" if dry_run else "pushed"
        return f"{prefix} {len(pushed)} file(s) to {self.serial or 'device'}:{self.remote_dir}"


def _spool(data: bytes, tmpdir: Path) -> Path:
    spooled = tmpdir / "package.zip"
    spooled.write_bytes(data)
    return spooled
