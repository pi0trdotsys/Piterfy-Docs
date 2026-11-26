#!/bin/sh
# Trwała naprawa (samonaprawa): ntfs-3g + automatyczny ntfsfix przed montażem.
#
# Instaluje unit systemd (srv-media-USB-ntfsfix.service), który przy starcie czyści
# flagę dirty NTFS, oraz dopisuje do fstab opcje x-systemd.wants=… / x-systemd.after=…,
# żeby unit wykonał się ZANIM dysk zostanie zamontowany.
#
# Użycie:  sudo ~/piterfy-stack/ops/apply-fstab-auto-ntfsfix.sh
set -u

SERVICE_FILE="$(dirname "$0")/srv-media-USB-ntfsfix.service"
FSTAB=/etc/fstab
MOUNT=/srv/media/USB
UNIT=srv-media-USB.mount
NEWLINE='UUID=881AF3301AF319C0 /srv/media/USB ntfs-3g rw,nosuid,nodev,noexec,nofail,x-systemd.device-timeout=15s,x-systemd.wants=srv-media-USB-ntfsfix.service,x-systemd.after=srv-media-USB-ntfsfix.service,uid=1000,gid=1000,umask=022 0 0'

if [ "$(id -u)" -ne 0 ]; then
    echo "Uruchom z sudo:  sudo $0" >&2
    exit 1
fi
if [ ! -f "$SERVICE_FILE" ]; then
    echo "BŁĄD: brak pliku $SERVICE_FILE" >&2
    exit 1
fi

echo "== 1/3: instaluję unit systemd =="
install -m 0644 "$SERVICE_FILE" /etc/systemd/system/srv-media-USB-ntfsfix.service

echo "== 2/3: aktualizuję /etc/fstab =="
if ! grep -q '^UUID=881AF3301AF319C0 /srv/media/USB ' "$FSTAB"; then
    echo "BŁĄD: nie znalazłem linii dysku USB w $FSTAB." >&2
    exit 1
fi
BAK="$FSTAB.bak-$(date +%Y%m%d-%H%M%S)"
cp -a "$FSTAB" "$BAK"
echo "Kopia zapasowa fstab: $BAK"
sed -i -E "s|^UUID=881AF3301AF319C0 /srv/media/USB .*|$NEWLINE|" "$FSTAB"
grep -n '/srv/media/USB' "$FSTAB"

echo "== 3/3: przeładowuję systemd i montuję =="
systemctl daemon-reload
if mountpoint -q "$MOUNT"; then
    echo "Dysk już zamontowany — pełne działanie od następnego startu."
else
    if systemctl start "$UNIT"; then
        echo "OK: $MOUNT zamontowany."
    else
        echo "UWAGA: nie udało się zamontować. Sprawdź: journalctl -u $UNIT -n 20" >&2
        exit 1
    fi
fi
