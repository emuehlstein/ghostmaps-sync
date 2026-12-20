"""Write the package to a directory. The zero-infrastructure option."""

from __future__ import annotations

from pathlib import Path


class FilePublisher:
    kind = "file"

    def __init__(self, path: str = "./out") -> None:
        self.path = Path(path).expanduser()

    def publish(self, filename: str, data: bytes, dry_run: bool = False) -> str:
        target = self.path / filename
        if dry_run:
            return f"[dry-run] would write {target} ({len(data)} bytes)"
        self.path.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)
        return f"wrote {target} ({len(data)} bytes)"
