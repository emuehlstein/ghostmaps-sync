"""Publish to a TAK Server / OpenTAKServer sync store over the Marti API.

Uses the same endpoints ATAK itself uses, so this works against official TAK
Server and OpenTAKServer without touching either one's database:

  POST /Marti/sync/missionupload?hash=<sha256>&filename=<name>&creatorUid=<uid>
  PUT  /Marti/api/sync/metadata/<sha256>/tool        body: "public"

and, when a mission is configured:

  PUT  /Marti/api/missions/<mission>/contents        body: {"hashes": ["<sha256>"]}

Auth is either a TAK client certificate (cert + key PEM) or a bearer token.
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BOUNDARY = "----ghostmaps-sync-boundary"


class MartiPublisher:
    kind = "marti"

    def __init__(
        self,
        url: str,
        cert: str | None = None,
        key: str | None = None,
        key_password: str | None = None,
        ca: str | None = None,
        token: str | None = None,
        mission: str | None = None,
        mission_group: str | None = None,
        mission_description: str = "",
        creator_uid: str = "ghostmaps-sync",
        verify: bool = True,
    ) -> None:
        self.url = url.rstrip("/")
        self.cert = cert
        self.key = key
        self.key_password = key_password
        self.ca = ca
        self.token = token
        self.mission = mission
        self.mission_group = mission_group
        self.mission_description = mission_description
        self.creator_uid = creator_uid
        self._mission_ready = False
        self.verify = verify

    def _ssl_context(self) -> ssl.SSLContext:
        ctx = ssl.create_default_context(cafile=self.ca) if self.ca else ssl.create_default_context()
        if not self.verify:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        if self.cert:
            certfile = Path(self.cert).expanduser()
            keyfile = Path(self.key or self.cert).expanduser()
            # A bare OSError from load_cert_chain reads "[Errno 2] No such file
            # or directory" with no path, which is close to useless when two
            # files are involved. Say which one is missing.
            for label, p in (("cert", certfile), ("key", keyfile)):
                if not p.is_file():
                    raise FileNotFoundError(f"{label} file not found: {p}")
            # TAK client keys are routinely passphrase-protected. Without an
            # explicit password ssl prompts on the terminal, which hangs any
            # unattended run under cron or systemd.
            try:
                ctx.load_cert_chain(
                    certfile=str(certfile),
                    keyfile=str(keyfile),
                    password=self.key_password,
                )
            except ssl.SSLError as exc:
                raise ssl.SSLError(
                    f"could not load cert {certfile} with key {keyfile} "
                    f"(wrong key_password, or key does not match cert): {exc}"
                ) from exc
        return ctx

    def _send(self, method: str, path: str, body: bytes | None = None, content_type: str | None = None) -> bytes:
        req = urllib.request.Request(f"{self.url}{path}", data=body, method=method)
        req.add_header("User-Agent", "ghostmaps-sync/0.1")
        if content_type:
            req.add_header("Content-Type", content_type)
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(req, timeout=300, context=self._ssl_context()) as resp:
            return resp.read()

    def _exists(self, digest: str) -> bool:
        """True when the sync store already holds this exact content.

        TAK Server does not deduplicate uploads: posting the same bytes twice
        leaves two rows with an identical hash, and ATAK then offers the user
        the same package twice. Checking first keeps repeat runs clean.
        """
        try:
            self._send("GET", f"/Marti/sync/missionquery?hash={digest}")
            return True
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return False
            raise

    def _ensure_mission(self) -> None:
        """Create the mission if it is absent, in the right group.

        TAK Server assigns a new mission the groups of whoever created it, so
        a mission made with an admin cert lands in __ANON__ and is invisible
        to clients in a named group. The singular 'group' query parameter
        overrides that; the plural 'groups' is silently ignored.
        """
        if not self.mission or self._mission_ready:
            return
        name = urllib.parse.quote(self.mission)
        try:
            self._send("GET", f"/Marti/api/missions/{name}")
            self._mission_ready = True
            return
        except urllib.error.HTTPError as exc:
            if exc.code not in (403, 404):
                raise
        params = {
            "creatorUid": self.creator_uid,
            "tool": "public",
            "defaultRole": "MISSION_SUBSCRIBER",
        }
        if self.mission_description:
            params["description"] = self.mission_description
        if self.mission_group:
            params["group"] = self.mission_group
        self._send("PUT", f"/Marti/api/missions/{name}?{urllib.parse.urlencode(params)}")
        self._mission_ready = True

    @staticmethod
    def _multipart(filename: str, data: bytes) -> bytes:
        head = (
            f"--{BOUNDARY}\r\n"
            f'Content-Disposition: form-data; name="assetfile"; filename="{filename}"\r\n'
            f"Content-Type: application/x-zip-compressed\r\n\r\n"
        ).encode()
        tail = f"\r\n--{BOUNDARY}--\r\n".encode()
        return head + data + tail

    def publish(self, filename: str, data: bytes, dry_run: bool = False) -> str:
        from ..package import sha256

        digest = sha256(data)
        if dry_run:
            target = f"mission {self.mission}" if self.mission else "sync store"
            return f"[dry-run] would upload {filename} ({len(data)} bytes, sha256 {digest[:12]}…) to {self.url} {target}"

        self._ensure_mission()
        already = self._exists(digest)
        if not already:
            query = f"?hash={digest}&filename={urllib.parse.quote(filename)}&creatorUid={self.creator_uid}"
            self._send(
                "POST",
                f"/Marti/sync/missionupload{query}",
                self._multipart(filename, data),
                f"multipart/form-data; boundary={BOUNDARY}",
            )
            self._send("PUT", f"/Marti/api/sync/metadata/{digest}/tool", b"public", "text/plain")

        where = "sync store"
        if self.mission:
            self._send(
                "PUT",
                f"/Marti/api/missions/{urllib.parse.quote(self.mission)}/contents",
                json.dumps({"hashes": [digest]}).encode(),
                "application/json",
            )
            where = f"mission {self.mission}"
        verb = "already in" if already else "uploaded to"
        return f"{filename} ({len(data)} bytes) {verb} {self.url} {where}"
