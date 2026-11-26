#!/bin/sh
# Trwała naprawa (Opcja A): zamienia sterownik ntfs3 na ntfs-3g dla dysku USB.
#
# ntfs-3g domyślnie wykonuje "recover", więc po tej zmianie dysk sam się zamontuje
# nawet po nieczystym restarcie (ntfs3 tego nie robi i odmawia montowania "dirty").
#
# Skrypt robi kopię /etc/fstab, podmienia jedną linię i przeładowuje systemd.
#
# Użycie:  sudo ~/piterfy-stack/ops/apply-fstab-ntfs-3g.sh
set -u

FSTAB=/etc/fstab
MOUNT=/srv/media/USB
UNIT=srv-media-USB.mount

if [ "$(id -u)" -ne 0 ]; then
    echo "Uruchom z sudo:  sudo $0" >&2
    exit 1
fi

if ! grep -q '/srv/media/USB' "$FSTAB"; then
    echo "BŁĄD: nie znalazłem linii /srv/media/USB w $FSTAB." >&2
    exit 1
fi

if grep -q '/srv/media/USB ntfs-3g ' "$FSTAB"; then
    echo "Linia już używa ntfs-3g — nic do zrobienia."
else
    BAK="$FSTAB.bak-$(date +%Y%m%d-%H%M%S)"
    cp -a "$FSTAB" "$BAK"
    echo "Kopia zapasowa fstab: $BAK"
    sed -i -E 's|(/srv/media/USB) ntfs3 |\1 ntfs-3g |' "$FSTAB"
    echo "Zamieniono ntfs3 -> ntfs-3g:"
    grep -n '/srv/media/USB' "$FSTAB"
fi

systemctl daemon-reload

if mountpoint -q "$MOUNT"; then
    echo "Dysk jest już zamontowany — zmiana zadziała w pełni od następnego startu."
else
    echo "Montuję dysk..."
    if systemctl start "$UNIT"; then
        echo "OK: $MOUNT zamontowany."
    else
        echo "UWAGA: nie udało się zamontować. Sprawdź: journalctl -u $UNIT -n 20" >&2
        exit 1
    fi
fi
