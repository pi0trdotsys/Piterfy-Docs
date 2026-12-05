# Piterfy Docs

**Architecture and operations docs of the Piterfy music platform · Dokumentacja architektury i działania platformy muzycznej Piterfy**

🇬🇧 English · [🇵🇱 Polski](README.pl.md)

[![License](https://img.shields.io/github/license/pi0trdotsys/Piterfy-Docs)](LICENSE)

> A self-hosted music platform: streaming your own library, daily discovery of new
> music through Soulseek, automatic tagging and mixes.

This repository contains the **documentation** of the Piterfy project — no code and no
credentials. The SVG diagrams describe the container architecture, the flow of music
and the fix for mounting the USB drive that holds the library.

## Features

What is documented here:

- the container architecture of the platform (Navidrome, Caddy, Cloudflare tunnel, slskd, discover, beets, DJ, Connect)
- the flow of music from Soulseek downloads to the served library
- the USB drive with the music library, including a real incident ("volume is dirty") and its fixes
- monitoring setup in [`monitoring/`](monitoring/) (Prometheus, Grafana dashboards and alert rules, SMART disk collector)
- operations scripts and notes in [`ops/`](ops/) (fstab setup, USB fixes, start-after-USB script)

## Tech stack

- Documentation in Markdown with hand-written SVG diagrams (no external libraries)
- Docker containers; Navidrome, Caddy, cloudflared, slskd, beets
- Prometheus and Grafana for monitoring (`monitoring/docker-compose.yml`)
- Shell scripts and systemd units for operations

## Getting started

There is nothing to build — read the documents on GitHub. Start with the architecture below, then see [`monitoring/README.md`](monitoring/README.md) and [`ops/README-usb.md`](ops/README-usb.md).

## Architecture

<img src="docs/architecture.svg" alt="Piterfy architecture" width="100%">

### Services (containers)

| Container | Role |
|---|---|
| `piterfy-navidrome` | music server (Navidrome), exposes the library and the API |
| `piterfy-caddy` | reverse proxy + injection of the custom UI (Piterfy) |
| `piterfy-cloudflared` | Cloudflare tunnel (access from outside) |
| `piterfy-slskd` | Soulseek client — searching for and downloading tracks |
| `piterfy-discover` | daily music discovery, "Discover" playlists, reports, podcasts |
| `piterfy-beets` | import and tagging (beets), ReplayGain, spectrum analysis |
| `piterfy-dj` | mixes / radio |
| `piterfy-connect` | API bridge |

## Music flow

<img src="docs/data-flow.svg" alt="Music flow" width="100%">

1. `discover` and `dj` search for tracks on Soulseek through `slskd`.
2. `slskd` saves downloads to the `incoming/` directory.
3. `beets` moves them into the library, fixes tags, and computes ReplayGain and the spectrum.
4. `navidrome` serves the library to the user through `caddy` and the Cloudflare tunnel.

## USB drive with the library

The music library lives on an external USB drive mounted at `/srv/media/USB`
(music directory: `/srv/media/USB/Muzyka`). Three containers — `piterfy-navidrome`,
`piterfy-discover` and `piterfy-beets` — mount this directory with the option
`create_host_path: false`. They deliberately do **not** start when the drive is missing, so that
Navidrome does not mark the whole library as missing.

### Incident: "volume is dirty" and containers Exited (127)

After an unclean restart (power loss) the `ntfs3` kernel driver refused to mount
the NTFS volume flagged as "dirty":

```
ntfs3(sda2): It is recommended to use chkdsk.
ntfs3(sda2): volume is dirty and "force" flag is not set!
```

As a result the drive was not mounted, and the three containers that need
`/srv/media/USB/Muzyka` exited with `Exited (127)` (OCI runtime error:
bind-mount path missing).

<img src="docs/usb-mount-fix.svg" alt="Fixing the USB drive mount" width="100%">

**Quick fix:**

```bash
sudo ntfsfix -d /dev/disk/by-uuid/881AF3301AF319C0
sudo systemctl start srv-media-USB.mount
docker start piterfy-navidrome piterfy-discover piterfy-beets
```

**Permanent solution** — switching the driver to `ntfs-3g`, which performs
`recover` by default and mounts a "dirty" volume on its own:

```
UUID=881AF3301AF319C0 /srv/media/USB ntfs-3g rw,nosuid,nodev,noexec,nofail,x-systemd.device-timeout=15s,uid=1000,gid=1000,umask=022 0 0
```

After every restart the `start-after-usb.sh` script (crontab `@reboot`) waits for the drive and
only then starts the music containers.

## Repository

The documentation is deliberately kept separate from code and secrets (`.env`, tokens, the
file database). The diagrams are written by hand in SVG, without external libraries.

## Project status

Active

## License

MIT — see [LICENSE](LICENSE).
