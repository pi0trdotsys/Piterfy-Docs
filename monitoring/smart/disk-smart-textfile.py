#!/usr/bin/env python3
"""Piterfy — kolektor SMART do node_exporter (textfile collector).

Dla każdego całego dysku uruchamia `smartctl -a -j` (dla mostków USB próbuje też
`-d sat`) i zapisuje metryki w formacie Prometheus textfile do
/var/lib/node_exporter/textfile/disk_smart.prom.

Uruchamiany jako root przez systemd timer (piterfy-smart-collector.timer).
Tylko biblioteka standardowa.
"""
import json
import os
import subprocess
import tempfile
from pathlib import Path

OUT_DIR = Path(os.environ.get("SMART_TEXTFILE_DIR", "/var/lib/node_exporter/textfile"))
OUT = OUT_DIR / "disk_smart.prom"
SMARTCTL = os.environ.get("SMARTCTL", "/usr/sbin/smartctl")


def whole_disks():
    """Nazwy całych dysków (type=disk) z lsblk, np. ['sda', 'nvme0n1']."""
    try:
        out = subprocess.run(["lsblk", "-dno", "NAME,TYPE"],
                             capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return []
    disks = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == "disk":
            disks.append(parts[0])
    return disks


def smart(dev):
    """JSON z smartctl dla /dev/<dev> (fallback -d sat dla mostków USB). None gdy brak."""
    for extra in ([], ["-d", "sat"]):
        try:
            r = subprocess.run([SMARTCTL, "-a", "-j", *extra, f"/dev/{dev}"],
                               capture_output=True, text=True, timeout=60)
        except Exception:
            continue
        if r.stdout.strip().startswith("{"):
            try:
                return json.loads(r.stdout)
            except ValueError:
                pass
    return None


def g(d, *path, default=None):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


def metrics_for(dev, data):
    labels = f'disk="{dev}"'
    model = g(data, "model_name") or g(data, "device", "model_name") or ""
    serial = g(data, "serial_number") or g(data, "device", "serial_number") or ""
    if model:
        labels += f',model="{model}"'
    if serial:
        labels += f',serial="{serial}"'

    lines = []
    if not data:
        lines.append(f'piterfy_disk_smart_available{{{labels}}} 0')
        return lines

    lines.append(f'piterfy_disk_smart_available{{{labels}}} 1')
    lines.append(f'piterfy_disk_smart_health{{{labels}}} '
                 f'{1 if g(data, "smart_status", "passed") is True else 0}')

    temp = g(data, "temperature", "current")
    if isinstance(temp, (int, float)):
        lines.append(f'piterfy_disk_smart_temperature_celsius{{{labels}}} {temp}')

    poh = g(data, "power_on_time", "hours")
    if isinstance(poh, (int, float)):
        lines.append(f'piterfy_disk_smart_power_on_hours{{{labels}}} {poh}')

    nv = g(data, "nvme_smart_health_information_log") or {}
    if isinstance(nv, dict):
        for key, name in (("percentage_used", "percentage_used"),
                          ("media_errors", "media_errors"),
                          ("num_err_log_entries", "error_log_entries"),
                          ("unsafe_shutdowns", "unsafe_shutdowns")):
            val = nv.get(key)
            if isinstance(val, (int, float)):
                lines.append(f'piterfy_disk_smart_{name}{{{labels}}} {val}')

    # SATA: wybrane atrybuty SMART
    attrs = g(data, "ata_smart_attributes", "table") or []
    idmap = {5: "reallocated_sectors", 197: "pending_sectors", 198: "uncorrectable_sectors"}
    for a in attrs:
        aid = a.get("id")
        raw = a.get("raw", {}).get("value") if isinstance(a.get("raw"), dict) else None
        if aid in idmap and isinstance(raw, (int, float)):
            lines.append(f'piterfy_disk_smart_{idmap[aid]}{{{labels}}} {raw}')

    return lines


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "# HELP piterfy_disk_smart_available 1 = SMART odczytany, 0 = niedostępny (np. mostek USB bez passthrough)",
        "# TYPE piterfy_disk_smart_available gauge",
        "# HELP piterfy_disk_smart_health 1 = PASSED, 0 = FAILED",
        "# TYPE piterfy_disk_smart_health gauge",
        "# HELP piterfy_disk_smart_temperature_celsius Temperatura dysku (stopnie C)",
        "# TYPE piterfy_disk_smart_temperature_celsius gauge",
        "# HELP piterfy_disk_smart_percentage_used Zużycie SSD NVMe (procent)",
        "# TYPE piterfy_disk_smart_percentage_used gauge",
        "# HELP piterfy_disk_smart_power_on_hours Przepracowane godziny",
        "# TYPE piterfy_disk_smart_power_on_hours gauge",
        "# HELP piterfy_disk_smart_media_errors Błędy nośnika (NVMe)",
        "# TYPE piterfy_disk_smart_media_errors counter",
        "# HELP piterfy_disk_smart_error_log_entries Wpisy dziennika błędów (NVMe)",
        "# TYPE piterfy_disk_smart_error_log_entries counter",
        "# HELP piterfy_disk_smart_unsafe_shutdowns Niebezpieczne wyłączenia (NVMe)",
        "# TYPE piterfy_disk_smart_unsafe_shutdowns counter",
        "# HELP piterfy_disk_smart_reallocated_sectors Realokowane sektory (SATA)",
        "# TYPE piterfy_disk_smart_reallocated_sectors gauge",
        "# HELP piterfy_disk_smart_pending_sectors Sektory oczekujące (SATA)",
        "# TYPE piterfy_disk_smart_pending_sectors gauge",
        "# HELP piterfy_disk_smart_uncorrectable_sectors Sektory niekorygowalne (SATA)",
        "# TYPE piterfy_disk_smart_uncorrectable_sectors gauge",
    ]
    for dev in whole_disks():
        lines += metrics_for(dev, smart(dev))

    fd, tmp = tempfile.mkstemp(dir=str(OUT_DIR), prefix=".disk_smart.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, OUT)  # zapis atomowy
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    print(f"Zapisano {OUT} ({len(lines)} linii)")


if __name__ == "__main__":
    main()
