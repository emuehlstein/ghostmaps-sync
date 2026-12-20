"""TOML configuration (stdlib tomllib, Python 3.11+)."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_OWNER = "s2underground"
DEFAULT_REPO = "GhostMaps"


def glob_to_regex(pattern: str) -> re.Pattern:
    """Translate a glob with globstar semantics into a regex.

    Unlike fnmatch, `*` stops at a path separator and `**` spans whole
    segments including none at all, so "a/**/*.kmz" matches "a/x.kmz" as well
    as "a/b/c/x.kmz". fnmatch gets that case wrong, which silently drops files.
    """
    out = []
    i = 0
    n = len(pattern)
    while i < n:
        char = pattern[i]
        if char == "*":
            if pattern[i : i + 2] == "**":
                i += 2
                if pattern[i : i + 1] == "/":
                    i += 1
                    out.append("(?:[^/]+/)*")  # zero or more whole segments
                else:
                    out.append(".*")
            else:
                i += 1
                out.append("[^/]*")
        elif char == "?":
            i += 1
            out.append("[^/]")
        else:
            i += 1
            out.append(re.escape(char))
    return re.compile("".join(out) + r"\Z")


@dataclass
class Selection:
    """Which upstream files end up in a package."""

    name: str
    include: list[str] = field(default_factory=lambda: ["**/*.kmz", "**/*.kml"])
    exclude: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._include = [glob_to_regex(p) for p in self.include]
        self._exclude = [glob_to_regex(p) for p in self.exclude]

    def matches(self, path: str) -> bool:
        if not any(rx.match(path) for rx in self._include):
            return False
        return not any(rx.match(path) for rx in self._exclude)


@dataclass
class Config:
    owner: str = DEFAULT_OWNER
    repo: str = DEFAULT_REPO
    branch: str = "main"
    out_dir: Path = Path("./out")
    state_file: Path = Path("./state.json")
    packages: list[Selection] = field(default_factory=list)
    publishers: list[dict] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        with open(path, "rb") as fh:
            raw = tomllib.load(fh)

        source = raw.get("source", {})
        cfg = cls(
            owner=source.get("owner", DEFAULT_OWNER),
            repo=source.get("repo", DEFAULT_REPO),
            branch=source.get("branch", "main"),
            out_dir=Path(raw.get("out_dir", "./out")).expanduser(),
            state_file=Path(raw.get("state_file", "./state.json")).expanduser(),
        )
        for entry in raw.get("package", []):
            if "name" not in entry:
                raise ValueError("each [[package]] needs a name")
            cfg.packages.append(
                Selection(
                    name=entry["name"],
                    include=entry.get("include", ["**/*.kmz", "**/*.kml"]),
                    exclude=entry.get("exclude", []),
                )
            )
        cfg.publishers = raw.get("publish", [])
        if not cfg.packages:
            raise ValueError("no [[package]] sections defined")
        return cfg
