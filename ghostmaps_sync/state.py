"""Idempotency: remember what was published so unchanged runs do nothing."""

from __future__ import annotations

import json
from pathlib import Path


class State:
    def __init__(self, path: Path) -> None:
        self.path = Path(path).expanduser()
        self._data: dict = {}
        if self.path.exists():
            try:
                self._data = json.loads(self.path.read_text())
            except (json.JSONDecodeError, OSError):
                self._data = {}

    @property
    def etag(self) -> str | None:
        return self._data.get("etag")

    @etag.setter
    def etag(self, value: str | None) -> None:
        self._data["etag"] = value

    def package_digest(self, name: str) -> str | None:
        return self._data.get("packages", {}).get(name)

    def set_package_digest(self, name: str, digest: str) -> None:
        self._data.setdefault("packages", {})[name] = digest

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(self._data, indent=2, sort_keys=True))
        tmp.replace(self.path)
