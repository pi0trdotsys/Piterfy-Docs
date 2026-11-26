#!/bin/sh
# Migracja dysku USB z NTFS na ext4 — BEZ utraty danych.
#
# Działanie:
#   0) zatrzymuje kontenery muzyczne (stabilny obraz dysku),
#   1) montuje dysk NTFS (w razie potrzeby czyści flagę dirty przez ntfsfix),
#   2) robi pełną kopię zawartości dysku do katalogu docelowego (rsync),
#   3) weryfikuje kopię sumami kontrolnymi (rsync -c -n),
#   4) dopiero po wpisaniu "TAK" formatuje /dev/sda2 na ext4,
#   5) podmienia wpis w /etc/fstab (ntfs3 -> ext4),
#   6) montuje i przywraca dane, ponownie weryfikuje.
#
# Katalog docelowy MUSI być na innym nośniku i mieć wolne miejsce większe niż
# rozmiar danych na dysku USB.
#
# Użycie:  sudo ./migrate-usb-to-ext4.sh /sciezka/do/kopii
set -u

DEV=/dev/disk/by-uuid/881AF3301AF319C0
PART=/dev/sda2
MOUNT=/srv/media/USB
UNIT=srv-media-USB.mount
DEST="${1:-}"

if [ "$(id -u)" -ne 0 ]; then
    echo "Uruchom z sudo:  sudo $0 /sciezka/do/kopii" >&2
    exit 1
fi
if [ -z "$DEST" ]; then
    echo "BŁĄD: podaj katalog na kopię (inny nośnik!)." >&2
    echo "Użycie: sudo $0 /sciezka/do/kopii" >&2
    exit 1
fi

echo "== 0/6: zatrzymuję kontenery muzyczne (stabilny obraz dysku) =="
docker stop piterfy-navidrome piterfy-discover piterfy-beets 2>/dev/null || true

echo "== 1/6: montuję dysk NTFS (do odczytu) =="
if ! mountpoint -q "$MOUNT"; then
    ntfsfix -d "$DEV" || { echo "BŁĄD: ntfsfix. Użyj chkdsk w Windows przed migracją." >&2; exit 1; }
    systemctl start "$UNIT" || { echo "BŁĄD montażu: journalctl -u $UNIT -n 20" >&2; exit 1; }
fi
mountpoint -q "$MOUNT" || { echo "BŁĄD: dysk nie jest zamontowany." >&2; exit 1; }

echo "== 2/6: kopiuję zawartość dysku do: $DEST =="
mkdir -p "$DEST"
rsync -aAH --info=progress2 "$MOUNT/" "$DEST/" || { echo "BŁĄD kopiowania." >&2; exit 1; }

echo "== 3/6: weryfikuję kopię (sumy kontrolne) =="
OUT=$(rsync -aAH -c -n "$MOUNT/" "$DEST/" 2>&1)
RC=$?
if [ "$RC" -ne 0 ] || [ -n "$OUT" ]; then
    echo "BŁĄD: kopia różni się od oryginału (kod rsync=$RC):" >&2
    echo "$OUT" >&2
    exit 1
fi
echo "Kopia zweryfikowana — identyczna z oryginałem."

echo ""
echo "== 4/6: FORMAT /dev/sda2 na ext4 (kasuje zawartość dysku) =="
echo "    Partycja:  $PART  (dysk 'SSD CX400')"
echo "    Kopia:     $DEST"
printf "    Aby kontynuować wpisz TAK: "
read -r ANSWER
if [ "$ANSWER" != "TAK" ]; then
    echo "Przerwano — dane pozostają nietknięte."
    exit 1
fi

mkfs.ext4 -L 'SSD CX400' "$PART" || { echo "BŁĄD formatowania." >&2; exit 1; }

echo "== 5/6: aktualizuję /etc/fstab (ntfs3 -> ext4) =="
NEWUUID=$(blkid -s UUID -o value "$PART")
[ -n "$NEWUUID" ] || { echo "BŁĄD: nie mogę odczytać UUID po formacie." >&2; exit 1; }
BAK="/etc/fstab.bak-$(date +%Y%m%d-%H%M%S)"
cp -a /etc/fstab "$BAK"
echo "Kopia zapasowa fstab: $BAK"
sed -i -E "s|^UUID=881AF3301AF319C0 /srv/media/USB .*|UUID=$NEWUUID /srv/media/USB ext4 defaults,nofail,x-systemd.device-timeout=15s 0 2|" /etc/fstab
grep -n '/srv/media/USB' /etc/fstab
systemctl daemon-reload

echo "== 6/6: montuję i przywracam dane =="
systemctl start "$UNIT" || { echo "BŁĄD montażu ext4." >&2; exit 1; }
rsync -aAH --info=progress2 "$DEST/" "$MOUNT/" || { echo "BŁĄD przywracania." >&2; exit 1; }

echo "Weryfikacja po przywróceniu:"
OUT2=$(rsync -aAH -c -n "$DEST/" "$MOUNT/" 2>&1)
RC2=$?
if [ "$RC2" -ne 0 ] || [ -n "$OUT2" ]; then
    echo "UWAGA: występują różnice (kod rsync=$RC2):" >&2
    echo "$OUT2" >&2
else
    echo "OK — dane przywrócone w całości."
fi

echo ""
echo "Uruchamiam kontenery:"
docker start piterfy-navidrome piterfy-discover piterfy-beets
echo "Gotowe."
