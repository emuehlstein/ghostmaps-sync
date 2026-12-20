"""Commit-pinned listing and verified download from a public GitHub repo.

Mirrors the integrity model used by the GhostMaps ATAK plugin: every file is
fetched from the exact commit its listing came from, and checked against the
git blob SHA-1 that GitHub reported, so a file that changes mid-run cannot be
spliced into the output.

Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
UA = "ghostmaps-sync/0.1 (+https://github.com/Chicago-Offline/ghostmaps-sync)"


class RepoError(RuntimeError):
    pass


class RateLimited(RepoError):
    def __init__(self, reset_epoch: int) -> None:
        self.reset_epoch = reset_epoch
        wait = max(0, int(reset_epoch - time.time()))
        super().__init__(f"GitHub rate limit reached; resets in {wait}s")


@dataclass(frozen=True)
class Blob:
    """One file in the upstream repository, pinned to a commit."""

    path: str
    sha: str  # git blob SHA-1, as reported by the tree API
    size: int

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]


def _request(url: str, token: str | None = None, etag: str | None = None) -> tuple[int, bytes, dict]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if etag:
        req.add_header("If-None-Match", etag)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        headers = dict(exc.headers or {})
        if exc.code == 304:
            return 304, b"", headers
        if exc.code in (403, 429) and headers.get("X-RateLimit-Remaining") == "0":
            raise RateLimited(int(headers.get("X-RateLimit-Reset", "0") or 0)) from exc
        raise RepoError(f"GET {url} -> HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RepoError(f"GET {url} failed: {exc.reason}") from exc


def git_blob_sha1(data: bytes) -> str:
    """Git's object id for a blob: sha1(b"blob <len>\\0" + data)."""
    h = hashlib.sha1()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


class Repo:
    """Read-only client for one public GitHub repository."""

    def __init__(self, owner: str, name: str, branch: str = "main", token: str | None = None) -> None:
        self.owner = owner
        self.name = name
        self.branch = branch
        self.token = token or os.environ.get("GITHUB_TOKEN") or None

    def head_commit(self, etag: str | None = None) -> tuple[str | None, str | None]:
        """Return (commit_sha, etag). commit_sha is None when unchanged (HTTP 304)."""
        url = f"{API}/repos/{self.owner}/{self.name}/commits/{self.branch}"
        status, body, headers = _request(url, self.token, etag)
        if status == 304:
            return None, etag
        return json.loads(body)["sha"], headers.get("ETag")

    def list_blobs(self, commit: str) -> list[Blob]:
        url = f"{API}/repos/{self.owner}/{self.name}/git/trees/{commit}?recursive=1"
        _, body, _ = _request(url, self.token)
        tree = json.loads(body)
        if tree.get("truncated"):
            raise RepoError("GitHub truncated the tree listing; repository too large for one call")
        return [
            Blob(path=e["path"], sha=e["sha"], size=int(e.get("size", 0)))
            for e in tree["tree"]
            if e["type"] == "blob"
        ]

    def download(self, blob: Blob, commit: str) -> bytes:
        """Fetch one blob pinned to `commit` and verify its git SHA-1."""
        quoted = urllib.parse.quote(blob.path)
        url = f"{RAW}/{self.owner}/{self.name}/{commit}/{quoted}"
        _, data, _ = _request(url, self.token)
        actual = git_blob_sha1(data)
        if actual != blob.sha:
            raise RepoError(
                f"integrity check failed for {blob.path}: expected {blob.sha}, got {actual}"
            )
        return data
