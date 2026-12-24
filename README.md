<div align="center">

<img src="ops/piterfy-logo.png" width="96" alt="">

# Piterfy Docs

**How the Piterfy home music server is built, monitored and repaired, for its author and for anyone building something similar.**

🇬🇧 English · [🇵🇱 Polski](README.pl.md)

[![CI](https://github.com/pi0trdotsys/Piterfy-Docs/actions/workflows/ci.yml/badge.svg)](https://github.com/pi0trdotsys/Piterfy-Docs/actions/workflows/ci.yml)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
[![License](https://img.shields.io/github/license/pi0trdotsys/Piterfy-Docs)](LICENSE)

[**Piterfy app**](https://github.com/pi0trdotsys/Piterfy-Android) · [Monitoring](monitoring/README.md) · [USB drive repair](ops/README-usb.md) · [Report a problem](https://github.com/pi0trdotsys/Piterfy-Docs/issues)

</div>

Piterfy is a self-hosted music platform. It streams your own library, finds new music every day through Soulseek, tags it automatically and makes mixes.

Here you will find the server side: which containers it consists of, how a track gets into the library, how the disks are watched and what to do when the music drive does not mount. The application code and passwords are deliberately kept elsewhere.

## Features

- **Architecture on one page.** A diagram and a table of eight containers with the role of each one.
- **The path of a track.** From a Soulseek download to the player, step by step.
- **A real failure, explained.** The music drive refused to mount after a power loss: symptoms, cause, quick fix and permanent fixes.
- **Ready monitoring.** Prometheus and Grafana with a dashboard for disks, CPU and memory, plus alerts by e-mail and Telegram.
- **Disk health.** A script reads SMART data every 5 minutes, without privileged containers.
- **Repair scripts.** Mounting the drive, changing the driver and moving from NTFS to ext4 with a verified copy.

## Getting started

There is nothing to install to read the documentation. Start here:

1. [Architecture](#architecture) and [Music flow](#music-flow) show how the whole thing works.
2. [USB drive with the library](#usb-drive-with-the-library) explains the failure and its fix. All repair options are in [`ops/README-usb.md`](ops/README-usb.md) (in Polish).
3. [`monitoring/README.md`](monitoring/README.md) (in Polish) has the commands that start the monitoring.

> [!WARNING]
> The scripts in `ops/` have the ID of one specific drive and the paths of one specific server written in, and `migrate-usb-to-ext4.sh` formats a drive. Read a script and change these values before you run it on your own server.

## Architecture

<img src="docs/architecture.svg" alt="Diagram: the user connects through the Cloudflare tunnel and Caddy to Navidrome, which serves the library from the USB drive; discover, slskd and beets add new music" width="100%">

*Labels in the diagrams are in Polish. The table explains every box.*

| Container | Role |
|---|---|
| `piterfy-navidrome` | music server (Navidrome), exposes the library and the API |
| `piterfy-caddy` | reverse proxy, adds the Piterfy interface |
| `piterfy-cloudflared` | Cloudflare tunnel, access from outside |
| `piterfy-slskd` | Soulseek client, searches for and downloads tracks |
| `piterfy-discover` | daily music discovery, "Discover" playlists, reports, podcasts |
| `piterfy-beets` | import and tagging (beets), ReplayGain, spectrum analysis |
| `piterfy-dj` | mixes and radio |
| `piterfy-connect` | API bridge |

## Music flow

<img src="docs/data-flow.svg" alt="Diagram: Soulseek, slskd, the incoming directory, beets, the library on the USB drive, Navidrome, Caddy, the Cloudflare tunnel and the listener" width="100%">

1. `discover` and `dj` search for tracks on Soulseek through `slskd`.
2. `slskd` saves downloads to the `incoming/` directory.
3. `beets` moves them into the library, fixes the tags and computes ReplayGain and the spectrum.
4. `navidrome` serves the library to the user through `caddy` and the Cloudflare tunnel.

## USB drive with the library

The library lives on an external USB drive mounted at `/srv/media/USB` (music in `/srv/media/USB/Muzyka`). Three containers use it: `piterfy-navidrome`, `piterfy-discover` and `piterfy-beets`. They mount it with `create_host_path: false`, so they deliberately do **not** start when the drive is missing. Otherwise Navidrome would mark the whole library as missing.

After every restart the `start-after-usb.sh` script (crontab `@reboot`) waits up to 15 minutes for the drive and only then starts these three containers.

### Failure: "volume is dirty" and containers Exited (127)

After a power loss the `ntfs3` kernel driver refused to mount the NTFS volume, which was flagged as "dirty":

```
ntfs3(sda2): It is recommended to use chkdsk.
ntfs3(sda2): volume is dirty and "force" flag is not set!
```

The drive was not mounted, so the three containers ended with `Exited (127)` (OCI runtime error: the bind-mount path is missing).

<img src="docs/usb-mount-fix.svg" alt="Diagram: a clean volume mounts and the containers start; a dirty one is refused by ntfs3, and the fix is ntfsfix for now or ntfs-3g for good" width="100%">

**Quick fix.** The script `ops/fix-usb-now.sh` does the same:

```bash
sudo ntfsfix -d /dev/disk/by-uuid/881AF3301AF319C0
sudo systemctl start srv-media-USB.mount
docker start piterfy-navidrome piterfy-discover piterfy-beets
```

**Permanent fix.** Switch to the `ntfs-3g` driver (`ops/apply-fstab-ntfs-3g.sh`). It performs `recover` by default and mounts a "dirty" volume on its own. The line in `/etc/fstab`:

```
UUID=881AF3301AF319C0 /srv/media/USB ntfs-3g rw,nosuid,nodev,noexec,nofail,x-systemd.device-timeout=15s,uid=1000,gid=1000,umask=022 0 0
```

The most durable option is moving the drive to ext4 with `ops/migrate-usb-to-ext4.sh`. It copies everything to another disk, compares the copy using checksums and formats the drive only after you type its ID. Details are in [`ops/README-usb.md`](ops/README-usb.md).

## Monitoring

| Container | Role |
|---|---|
| `piterfy-node-exporter` | server metrics: file systems, disk I/O, CPU, memory |
| `piterfy-prometheus` | collects metrics and keeps them for 90 days |
| `piterfy-grafana` | dashboard and alerts |

Grafana raises an alert when:

- a file system is more than 85% full for 10 minutes,
- SMART reports that a disk is failing,
- a disk is hotter than 65°C for 5 minutes,
- the metrics source does not respond for 2 minutes.

## Tech stack

- Server: Docker, Navidrome, Caddy, cloudflared, slskd, beets
- Monitoring: Prometheus, Grafana, node_exporter, smartctl
- Operations: shell scripts, Python (standard library only), systemd units
- Documentation: Markdown and hand-written SVG diagrams, without external libraries

## Development

| Path | What is inside |
|---|---|
| `docs/` | the three SVG diagrams |
| `monitoring/` | Docker Compose file, Prometheus and Grafana configuration, SMART script |
| `ops/` | repair scripts for the USB drive and the logo generator |
| `tests/` | tests of the ext4 migration script on temporary directories, no real drive is touched |

```bash
python3 -m unittest discover -s tests
```

CI also checks the syntax of the scripts and of the YAML and JSON files.

Passwords and tokens never go into the repository: `monitoring/.env.example` only lists the names of the values you have to fill in.

## Project status

Active. Known limits:

- The files describe one specific server. They are an example, not a ready installer, and the Docker Compose file of the music containers is not here.
- The diagrams and the two detailed guides are only in Polish.
- Many USB adapters do not pass SMART data on. The monitoring then shows only how full and how busy the drive is.

## License

[MIT](LICENSE)
