"""Tests that need no network."""

import zipfile
from io import BytesIO
from xml.etree import ElementTree as ET

from ghostmaps_sync.config import Selection, glob_to_regex
from ghostmaps_sync.package import DataPackage, sha256, stable_uid
from ghostmaps_sync.repo import git_blob_sha1


def test_git_blob_sha1_matches_git():
    # `printf '' | git hash-object --stdin` -> e69de29bb2d1d6434b8b29ae775ad8c2e48c5391
    assert git_blob_sha1(b"") == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"
    # `printf 'hello\n' | git hash-object --stdin`
    assert git_blob_sha1(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"


def test_uid_is_stable_across_rebuilds():
    # ATAK replaces a package only when the UID matches the installed one.
    assert stable_uid("GhostMaps CIP") == stable_uid("GhostMaps CIP")
    assert stable_uid("GhostMaps CIP") != stable_uid("GhostMaps Border")
    assert DataPackage(name="X").uid == stable_uid("X")


def test_package_is_deterministic():
    def build():
        pkg = DataPackage(name="Test")
        pkg.add("b.kmz", b"bbb")
        pkg.add("a.kmz", b"aaa")
        return pkg.build()

    assert sha256(build()) == sha256(build())


def test_manifest_lists_every_payload_file():
    pkg = DataPackage(name="Layers", uid="u1")
    pkg.add("one.kmz", b"1")
    pkg.add("two.kmz", b"2")

    root = ET.fromstring(pkg.manifest_xml())
    entries = {c.get("zipEntry") for c in root.find("Contents")}
    assert entries == {"overlays/one.kmz", "overlays/two.kmz"}

    config = {p.get("name"): p.get("value") for p in root.find("Configuration")}
    assert config["name"] == "Layers"
    assert config["uid"] == "u1"
    assert config["onReceiveImport"] == "true"


def test_zip_contains_manifest_at_expected_path():
    pkg = DataPackage(name="Z")
    pkg.add("x.kmz", b"x")
    with zipfile.ZipFile(BytesIO(pkg.build())) as zf:
        assert "MANIFEST/manifest.xml" in zf.namelist()
        assert "overlays/x.kmz" in zf.namelist()


def test_add_rejects_path_traversal():
    pkg = DataPackage(name="Z")
    pkg.add("../../evil.kmz", b"x")
    assert list(pkg.files) == ["overlays/evil.kmz"]


def test_globstar_spans_zero_segments():
    # fnmatch gets this wrong: "a/**/*.kmz" must match a file sitting directly
    # in "a/", not only files nested one or more directories deeper.
    rx = glob_to_regex("a/**/*.kmz")
    assert rx.match("a/x.kmz")
    assert rx.match("a/b/x.kmz")
    assert rx.match("a/b/c/x.kmz")
    assert not rx.match("other/x.kmz")


def test_star_does_not_cross_separators():
    rx = glob_to_regex("a/*.kmz")
    assert rx.match("a/x.kmz")
    assert not rx.match("a/b/x.kmz")


def test_special_characters_are_literal():
    # The upstream repo really has a directory called "ArcGIS Data for ATAK (KMZs)".
    rx = glob_to_regex("ArcGIS Data for ATAK (KMZs)/**/*.kmz")
    assert rx.match("ArcGIS Data for ATAK (KMZs)/Border Crisis Map/a.kmz")


def test_selection_include_and_exclude():
    # Excluding a *directory* needs a trailing "/**"; a bare "**/Cuba*"
    # anchors on the filename and would not exclude files inside "Cuba IPB/".
    sel = Selection(
        name="s",
        include=["Global Centers of Gravity/**/*.kmz"],
        exclude=["**/Cuba*/**"],
    )
    assert sel.matches("Global Centers of Gravity/Russia IPB/a.kmz")
    assert not sel.matches("Global Centers of Gravity/Cuba IPB/b.kmz")
    assert not sel.matches("Incident Response Products/Iran 2026/c.kmz")


def test_filename_exclude_anchors_on_the_last_segment():
    sel = Selection(name="s", include=["**/*.kmz"], exclude=["**/*_v1.kmz"])
    assert sel.matches("a/b/Map_v2.kmz")
    assert not sel.matches("a/b/Map_v1.kmz")
