#!/bin/sh
# Natychmiastowa naprawa: czyści flagę dirty NTFS, montuje dysk USB i startuje
# trzy kontenery muzyczne (piterfy-navidrome, piterfy-discover, piterfy-beets).
#
# Bezpieczne dla danych: ntfsfix -d tylko czyści flagę dirty i resetuje dziennik
# NTFS, nie usuwa żadnych plików.
#
# Użycie:  sudo ~/piterfy-stack/ops/fix-usb-now.sh
set -u

DEV=/dev/disk/by-uuid/881AF3301AF319C0
MOUNT=/srv/media/USB
LIBRARY="$MOUNT/Muzyka"
UNIT=srv-media-USB.mount

if [ "$(id -u)" -ne 0 ]; then
    echo "Uruchom z sudo:  sudo $0" >&2
    exit 1
fi

echo "== 1/3: sprawdzam dysk =="
if mountpoint -q "$MOUNT" && [ -d "$LIBRARY" ]; then
    echo "Dysk jest już zamontowany — pomijam ntfsfix i montaż."
else
    echo "== 2/3: czyszczę flagę dirty (ntfsfix -d) i montuję =="
    ntfsfix -d "$DEV" || {
        echo "BŁĄD: ntfsfix nie powiódł się. Przy poważnym uszkodzeniu NTFS" >&2
        echo "użyj chkdsk /f w Windows lub przejdź na ntfs-3g (patrz README-usb.md)." >&2
        exit 1
    }
    systemctl start "$UNIT" || {
        echo "BŁĄD montażu. Szczegóły: journalctl -u $UNIT -n 20" >&2
        exit 1
    }
    if ! mountpoint -q "$MOUNT" || [ ! -d "$LIBRARY" ]; then
        echo "BŁĄD: po montażu brak katalogu $LIBRARY." >&2
        exit 1
    fi
fi

echo "== 3/3: uruchamiam kontenery muzyczne =="
docker start piterfy-navidrome piterfy-discover piterfy-beets

docker ps -a \
    --filter name=piterfy-navidrome \
    --filter name=piterfy-discover \
    --filter name=piterfy-beets \
    --format 'table {{.Names}}\t{{.Status}}'

echo "Gotowe. Dysk: $(df -h "$MOUNT" | tail -1)"
