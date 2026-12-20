"""Publish backends. Each takes the built package bytes and delivers it."""

from __future__ import annotations

from .adb import AdbPublisher
from .file import FilePublisher
from .marti import MartiPublisher

REGISTRY = {
    "file": FilePublisher,
    "marti": MartiPublisher,
    "adb": AdbPublisher,
}


def build(spec: dict):
    kind = spec.get("type")
    if kind not in REGISTRY:
        raise ValueError(f"unknown publisher type {kind!r}; known: {sorted(REGISTRY)}")
    options = {k: v for k, v in spec.items() if k != "type"}
    return REGISTRY[kind](**options)
