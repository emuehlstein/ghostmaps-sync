"""Build a TAK Mission Data Package (.zip with MANIFEST/manifest.xml).

The format is the one ATAK's Import Manager and TAK Server's sync store both
accept: a zip containing MANIFEST/manifest.xml plus the payload files.
"""

from __future__ import annotations

import hashlib
import io
import uuid
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

CONTENT_DIR = "overlays"

# Stable namespace so a package UID depends only on its name. ATAK keys
# installed packages by UID: a random UID per build would stack up a new copy
# of the same layers on every refresh instead of replacing the previous one.
UID_NAMESPACE = uuid.UUID("6f3a1d64-6b7e-5c2f-9a84-1d0b5e7c3a42")


def stable_uid(name: str) -> str:
    return str(uuid.uuid5(UID_NAMESPACE, name))


@dataclass
class DataPackage:
    name: str
    uid: str = ""
    on_receive_import: bool = True
    on_receive_delete: bool = False
    files: dict[str, bytes] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.uid:
            self.uid = stable_uid(self.name)

    def add(self, filename: str, data: bytes) -> None:
        safe = filename.replace("\\", "/").rsplit("/", 1)[-1]
        if not safe or safe.startswith("."):
            raise ValueError(f"unsafe filename: {filename!r}")
        self.files[f"{CONTENT_DIR}/{safe}"] = data

    def manifest_xml(self) -> bytes:
        root = ET.Element("MissionPackageManifest", {"version": "2"})
        config = ET.SubElement(root, "Configuration")
        for key, value in (
            ("uid", self.uid),
            ("name", self.name),
            ("onReceiveImport", str(self.on_receive_import).lower()),
            ("onReceiveDelete", str(self.on_receive_delete).lower()),
        ):
            ET.SubElement(config, "Parameter", {"name": key, "value": value})

        contents = ET.SubElement(root, "Contents")
        for zip_entry in sorted(self.files):
            content = ET.SubElement(contents, "Content", {"ignore": "false", "zipEntry": zip_entry})
            ET.SubElement(
                content, "Parameter", {"name": "name", "value": zip_entry.rsplit("/", 1)[-1]}
            )
        ET.indent(root, space="  ")
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    def build(self) -> bytes:
        """Serialize to a deterministic zip: same inputs give the same bytes."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            entries = [("MANIFEST/manifest.xml", self.manifest_xml())]
            entries += [(k, self.files[k]) for k in sorted(self.files)]
            for entry_name, data in entries:
                info = zipfile.ZipInfo(entry_name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zf.writestr(info, data)
        return buf.getvalue()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
