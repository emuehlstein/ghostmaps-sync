"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import Config
from .package import DataPackage, sha256
from .publish import build as build_publisher
from .repo import RateLimited, Repo, RepoError
from .state import State


def _log(message: str) -> None:
    print(message, file=sys.stderr)


def run(config_path: str, dry_run: bool = False, force: bool = False) -> int:
    cfg = Config.load(config_path)
    state = State(cfg.state_file)
    repo = Repo(cfg.owner, cfg.repo, cfg.branch)

    try:
        commit, etag = repo.head_commit(None if force else state.etag)
    except RateLimited as exc:
        _log(f"error: {exc}  (set GITHUB_TOKEN to raise the limit)")
        return 75  # EX_TEMPFAIL
    except RepoError as exc:
        _log(f"error: {exc}")
        return 1

    if commit is None and not force:
        _log(f"{cfg.owner}/{cfg.repo}@{cfg.branch} unchanged; nothing to do")
        return 0

    if commit is None:
        commit, etag = repo.head_commit(None)

    _log(f"{cfg.owner}/{cfg.repo}@{cfg.branch} is at {commit[:12]}")

    try:
        blobs = repo.list_blobs(commit)
    except RepoError as exc:
        _log(f"error: {exc}")
        return 1

    publishers = [build_publisher(spec) for spec in cfg.publishers] or [
        build_publisher({"type": "file", "path": str(cfg.out_dir)})
    ]

    changed = 0
    for selection in cfg.packages:
        selected = sorted((b for b in blobs if selection.matches(b.path)), key=lambda b: b.path)
        if not selected:
            _log(f"  {selection.name}: no files matched; check include/exclude patterns")
            continue

        # The tree SHAs alone decide whether anything changed, so an unchanged
        # package costs one API call and zero downloads.
        fingerprint = sha256("\n".join(f"{b.path}:{b.sha}" for b in selected).encode())
        if not force and state.package_digest(selection.name) == fingerprint:
            _log(f"  {selection.name}: unchanged ({len(selected)} files)")
            continue

        total = sum(b.size for b in selected)
        _log(f"  {selection.name}: {len(selected)} files, {total / 1_048_576:.1f} MiB")

        pkg = DataPackage(name=selection.name)
        try:
            for blob in selected:
                pkg.add(blob.name, repo.download(blob, commit))
        except RepoError as exc:
            _log(f"  error: {exc}")
            return 1

        data = pkg.build()
        filename = selection.name.replace(" ", "_").replace("/", "_") + ".zip"

        for publisher in publishers:
            try:
                _log(f"    {publisher.kind}: {publisher.publish(filename, data, dry_run=dry_run)}")
            except Exception as exc:  # a failing backend must not lose the others
                _log(f"    {publisher.kind}: FAILED: {exc}")
                return 1

        if not dry_run:
            state.set_package_digest(selection.name, fingerprint)
        changed += 1

    if not dry_run:
        state.etag = etag
        state.save()

    _log(f"done; {changed} package(s) {'would be ' if dry_run else ''}published")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ghostmaps-sync",
        description="Mirror GhostMaps (or any KMZ repo) into TAK data packages and publish them.",
    )
    parser.add_argument("-c", "--config", default="config.toml", help="TOML config (default: config.toml)")
    parser.add_argument("-n", "--dry-run", action="store_true", help="build nothing permanent; show what would happen")
    parser.add_argument("-f", "--force", action="store_true", help="rebuild and republish even if unchanged")
    parser.add_argument("--list", action="store_true", help="list upstream files and exit")
    args = parser.parse_args(argv)

    if args.list:
        cfg = Config.load(args.config)
        repo = Repo(cfg.owner, cfg.repo, cfg.branch)
        commit, _ = repo.head_commit(None)
        for blob in sorted(repo.list_blobs(commit), key=lambda b: b.path):
            print(f"{blob.size:>10}  {blob.path}")
        return 0

    if not Path(args.config).exists():
        _log(f"error: config not found: {args.config}")
        return 2
    return run(args.config, dry_run=args.dry_run, force=args.force)


if __name__ == "__main__":
    raise SystemExit(main())
