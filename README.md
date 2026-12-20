# ghostmaps-sync

Keep [S2 Underground GhostMaps](https://github.com/s2underground/GhostMaps) layers — or any
repository of KMZ/KML files — current on your ATAK devices, as proper TAK data packages.

No dependencies beyond the Python standard library. No ATAK plugin required.

## Why

GhostMaps ships its layers as plain KMZ files in a public git repository, updated almost
daily. ATAK can load KMZ natively, so the only genuinely hard part is *keeping devices
current* without hand-copying files.

The upstream [GhostMaps-TAK](https://github.com/s2underground/GhostMaps-TAK) plugin solves
this nicely, but a plugin is pinned to one ATAK release: its manifest declares
`plugin-api = com.atakmap.app@<version>.CIV` and ATAK refuses to load a mismatch. At the time
of writing the only published build targets ATAK **5.6.0**, so it will not load on 5.7+.
Self-building does not help either — release plugins are signed through TAK.gov's pipeline,
while a local build is signed with the SDK development key and loads only in the SDK's
developer build of ATAK.

This tool sidesteps the version treadmill entirely. It runs on a server or workstation,
produces standard data packages, and works with any ATAK version.

## Install

```sh
git clone https://github.com/emuehlstein/ghostmaps-sync
cd ghostmaps-sync
pip install -e .        # or just run: python3 -m ghostmaps_sync
```

Requires Python 3.11+ (uses stdlib `tomllib`).

## Use

```sh
cp config.example.toml config.toml
$EDITOR config.toml

ghostmaps-sync --list              # show every file upstream
ghostmaps-sync --dry-run           # show what would be built and published
ghostmaps-sync                     # build and publish changed packages
ghostmaps-sync --force             # rebuild even when nothing changed
```

Typical first run:

```
s2underground/GhostMaps@main is at e12cdc7fdd01
  GhostMaps Global COG: 11 files, 0.1 MiB
    file: wrote out/GhostMaps_Global_COG.zip (135908 bytes)
  GhostMaps Border Crisis: 17 files, 3.9 MiB
    file: wrote out/GhostMaps_Border_Crisis.zip (3607073 bytes)
done; 2 package(s) published
```

Run it again and it does nothing — an unchanged upstream costs a single conditional API
call and zero downloads.

## Publishers

Configure any number; every package goes to all of them.

| type | what it does |
|---|---|
| `file` | writes the `.zip` to a directory. Import by hand, or sync it yourself. |
| `adb` | unpacks the payload straight into `/sdcard/atak/overlays` on a tethered device. |
| `marti` | uploads to a TAK Server or OpenTAKServer sync store, optionally attaching the package to a mission so subscribed devices pull it automatically. |

The `marti` backend speaks the same endpoints ATAK itself uses
(`/Marti/sync/missionupload`, `/Marti/api/sync/metadata/<hash>/tool`, and
`/Marti/api/missions/<name>/contents`), authenticating with a TAK client certificate or a
bearer token. It never touches the server's database, so it works against stock TAK Server
and OpenTAKServer alike.

> **Attaching a package to a mission distributes it to everyone subscribed to that mission,**
> not only to your own devices. Pick the mission deliberately.

If the named mission does not exist, it is created. **Set `mission_group` when you do.**
TAK Server gives a new mission the groups of whoever created it, so a mission created with
an admin certificate lands in `__ANON__` — visible to every user on the server, and
*invisible* to clients that are only in a named group. The mission simply will not appear
in ATAK's Data Sync list, with no error anywhere.

```toml
[[publish]]
type           = "marti"
url            = "https://takserver.example.com:8443"
cert           = "certs/client.pem"
key            = "certs/client.key"
key_password   = "atakatak"
mission        = "GhostMaps"
mission_group  = "My Team"      # omit only if __ANON__ is genuinely what you want
```

Note the TAK API parameter is the singular `group`; a plural `groups` is accepted and then
silently ignored, which looks identical to success.

## Selecting layers

Patterns use normal glob semantics: `*` stops at `/`, `**` spans zero or more whole path
segments.

```toml
[[package]]
name    = "GhostMaps Global COG"
include = ["Global Centers of Gravity/**/*.kmz"]
exclude = ["**/*_v1.kmz"]
```

To exclude a whole directory, give it a trailing `/**` — a bare `**/Cuba*` anchors on the
filename and will not exclude files *inside* `Cuba IPB/`.

Two things worth knowing about the upstream repo:

- **It keeps history.** Most collections hold every dated export, not just the newest, so a
  broad pattern pulls many near-duplicate snapshots. Narrow with `include`/`exclude`.
- **Keep packages small and topical.** The whole repo is ~158 MB. One package that size will
  time out on a handset over a cell link; several focused packages let people take only what
  they need.

## Integrity

Every run pins to one commit, then verifies each downloaded file against the git blob SHA-1
the tree API reported. A file that changes mid-run fails the check rather than landing
silently in a package.

Builds are reproducible: timestamps are pinned and entries sorted, so identical inputs
produce byte-identical zips on a given machine. Output can still differ by a few bytes
across platforms, because zlib's compressed stream is not identical between versions —
compare content, not file size, when checking two hosts against each other.

Each package's UID is derived from its name, so ATAK *replaces* the previous copy on refresh
instead of accumulating duplicates.

## Scheduling

systemd:

```ini
# /etc/systemd/system/ghostmaps-sync.service
[Service]
Type=oneshot
ExecStart=/usr/local/bin/ghostmaps-sync -c /etc/ghostmaps-sync/config.toml
WorkingDirectory=/var/lib/ghostmaps-sync
```

```ini
# /etc/systemd/system/ghostmaps-sync.timer
[Timer]
OnCalendar=*-*-* 06:00:00
RandomizedDelaySec=1h
Persistent=true

[Install]
WantedBy=timers.target
```

cron:

```
17 6 * * * cd /var/lib/ghostmaps-sync && /usr/local/bin/ghostmaps-sync >> sync.log 2>&1
```

Set `GITHUB_TOKEN` to lift the anonymous API rate limit (60/hour). Any token with public
read scope is enough. The tool exits **75** (`EX_TEMPFAIL`) when rate-limited, so a timer
can retry without alarming.

## Licensing

This tool is MIT (see `LICENSE`).

**The map data is not.** GhostMaps content is published by S2 Underground / S2A1 under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) — attribution,
NonCommercial, ShareAlike. Mirroring it to your own devices or a private mission is fine;
commercial use is not, and redistributions inherit the same terms. This tool does not
relicense anything it moves.

**Review what you distribute.** Some GhostMaps collections — the Common Intelligence Picture
in particular — contain layers that plot claimed addresses of U.S. political and activist
organizations under labels such as "safehouse" and "domestic terrorist organization." Whether
that belongs on your server, and in front of whose eyes, is a decision worth making on
purpose rather than by leaving a glob pattern wide open.

## Tests

```sh
python -m pytest tests/ -q
```
