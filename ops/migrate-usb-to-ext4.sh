#!/bin/sh
# Migracja dysku USB z NTFS na ext4 — BEZ utraty danych.
#
# Działanie:
#   0) znajduje partycję po UUID, sprawdza, że nie leży na dysku systemowym,
#      i zatrzymuje kontenery muzyczne (stabilny obraz dysku),
#   1) montuje dysk NTFS (w razie potrzeby czyści flagę dirty przez ntfsfix),
#   2) robi pełną kopię zawartości dysku do katalogu docelowego (rsync),
#   3) porównuje kopię z oryginałem sumami kontrolnymi (rsync -c -n -i),
#   4) dopiero po przepisaniu UUID partycji odmontowuje ją i formatuje na ext4,
#   5) podmienia wpis w /etc/fstab (ntfs3 -> ext4),
#   6) montuje i przywraca dane, ponownie porównuje.
#
# Każda różnica i każdy błąd przed formatowaniem kończą skrypt, zanim cokolwiek zostanie skasowane.
#
# Katalog docelowy MUSI być na innym nośniku i mieć wolne miejsce większe niż
# rozmiar danych na dysku USB. Najlepiej pusty: to, co w nim jest, trafi potem na dysk.
#
# Użycie:  sudo ./migrate-usb-to-ext4.sh /sciezka/do/kopii
set -u

UUID=881AF3301AF319C0
LINK=/dev/disk/by-uuid/$UUID
MOUNT=/srv/media/USB
UNIT=srv-media-USB.mount
FSTAB=/etc/fstab
FSTAB_LINE="^UUID=$UUID[[:space:]]+$MOUNT[[:space:]]"
CONTAINERS="piterfy-navidrome piterfy-discover piterfy-beets"
DEST="${1:-}"

# Co z danymi, gdyby skrypt przerwał pracę w tym miejscu
STATE="Niczego nie skasowano. Kontenery uruchomisz przez: docker start $CONTAINERS"

fail() {
    echo "BŁĄD: $*" >&2
    echo "$STATE" >&2
    exit 1
}

# Ustawia PART i DISK. Nazwy typu /dev/sda2 zmieniają się między restartami, więc liczy się tylko UUID.
find_partition() {
    [ -e "$LINK" ] || fail "nie widzę partycji o UUID $UUID. Podłączone dyski pokazuje: lsblk -f"
    PART=$(readlink -f "$LINK")
    DISK=$(lsblk -ndpo PKNAME "$PART")
    [ -n "$DISK" ] || fail "nie umiem ustalić, na którym dysku leży $PART."
    # Na dysku z muzyką nic innego nie jest zamontowane. Jeśli jest (/, /boot, swap...), to nie ten dysk.
    MOUNTED=$(lsblk -nro MOUNTPOINT "$DISK") || fail "nie umiem sprawdzić, co jest zamontowane z dysku $DISK."
    OTHER=$(printf '%s\n' "$MOUNTED" |
        awk -v usb="$MOUNT" '$0 != "" && $0 != usb { printf "%s%s", n++ ? ", " : "", $0 }')
    [ -z "$OTHER" ] || fail "z dysku $DISK zamontowane jest też: $OTHER. To może być dysk systemowy."
}

# W $MOUNT musi być dokładnie ta partycja: inaczej kopia byłaby z innego dysku niż formatowany.
check_mounted() {
    SOURCE=$(findmnt -nrvo SOURCE -M "$MOUNT")
    [ -n "$SOURCE" ] && [ "$(readlink -f "$SOURCE")" = "$PART" ] ||
        fail "w $MOUNT jest zamontowane: ${SOURCE:-nic}, a powinno być $PART."
}

# compare Z DO [opcje rsync]: sukces tylko wtedy, gdy oba katalogi mają tę samą zawartość.
# Różnice wypisuje dopiero -i. Samo -n nic o nich nie mówi i kończy się kodem 0.
compare() {
    FROM=$1
    TO=$2
    shift 2
    DIFF=$(rsync -aAH -c -n -i --delete "$@" "$FROM/" "$TO/" 2>&1)
    RC=$?
    [ "$RC" -eq 0 ] && [ -z "$DIFF" ] && return 0
    echo "Różnice (kod rsync=$RC, \"*deleting\" to plik, który jest tylko w $TO):" >&2
    printf '%s\n' "$DIFF" | head -n 20 >&2
    return 1
}

if [ "$(id -u)" -ne 0 ]; then
    echo "Uruchom z sudo:  sudo $0 /sciezka/do/kopii" >&2
    exit 1
fi
if [ -z "$DEST" ]; then
    echo "BŁĄD: podaj katalog na kopię (inny nośnik!)." >&2
    echo "Użycie: sudo $0 /sciezka/do/kopii" >&2
    exit 1
fi

echo "== 0/6: sprawdzam dysk i zatrzymuję kontenery muzyczne =="
find_partition
grep -qE "$FSTAB_LINE" "$FSTAB" || fail "w $FSTAB nie ma linii UUID=$UUID $MOUNT, którą trzeba będzie podmienić."
docker stop $CONTAINERS 2>/dev/null || true

echo "== 1/6: montuję dysk NTFS (do odczytu) =="
if ! mountpoint -q "$MOUNT"; then
    ntfsfix -d "$PART" || fail "ntfsfix. Użyj chkdsk w Windows przed migracją."
    systemctl start "$UNIT" || fail "montaż: journalctl -u $UNIT -n 20"
fi
check_mounted

echo "== 2/6: kopiuję zawartość dysku do: $DEST =="
mkdir -p "$DEST" || fail "nie mogę utworzyć $DEST."
DEST_SOURCE=$(findmnt -nrvo SOURCE -T "$DEST")
[ -n "$DEST_SOURCE" ] || fail "nie umiem ustalić, na którym dysku leży $DEST."
[ "$DEST_SOURCE" != "$SOURCE" ] || fail "$DEST leży na dysku, który ma być sformatowany. Wybierz inny nośnik."
rsync -aAH --info=progress2 "$MOUNT/" "$DEST/" || fail "kopiowanie nie powiodło się."

echo "== 3/6: porównuję kopię z oryginałem (sumy kontrolne) =="
compare "$MOUNT" "$DEST" || fail "kopia różni się od oryginału."
echo "Kopia zweryfikowana — identyczna z oryginałem."

echo ""
echo "== 4/6: FORMAT na ext4 (kasuje zawartość partycji) =="
lsblk -o NAME,SIZE,FSTYPE,LABEL,MODEL,MOUNTPOINT "$DISK"
echo "    Partycja:  $PART"
echo "    Kopia:     $DEST"
printf "    Aby skasować %s, przepisz jej UUID (%s): " "$PART" "$UUID"
read -r ANSWER
if [ "$ANSWER" != "$UUID" ]; then
    echo "Przerwano — dane pozostają nietknięte."
    echo "$STATE"
    exit 1
fi

# Kopiowanie i pytanie mogły trwać godziny, więc sprawdzam dysk jeszcze raz
find_partition
check_mounted
umount "$MOUNT" || fail "nie mogę odmontować $MOUNT. Co go używa, pokaże: fuser -vm $MOUNT"
STATE="$STATE
Dysk zamontujesz z powrotem przez: systemctl start $UNIT"
ELSEWHERE=$(findmnt -nro TARGET -S "$PART")
[ -z "$ELSEWHERE" ] || fail "$PART jest nadal zamontowana w: $ELSEWHERE"

STATE="Formatowanie już się zaczęło. Dane są w kopii, NIE KASUJ jej: $DEST"
mkfs.ext4 -L 'SSD CX400' "$PART" || fail "formatowanie nie powiodło się."

echo "== 5/6: aktualizuję $FSTAB (ntfs3 -> ext4) =="
NEWUUID=$(blkid -s UUID -o value "$PART")
[ -n "$NEWUUID" ] && [ "$NEWUUID" != "$UUID" ] || fail "nie mogę odczytać nowego UUID po formacie."
BAK="$FSTAB.bak-$(date +%Y%m%d-%H%M%S)"
cp -a "$FSTAB" "$BAK" || fail "nie mogę zrobić kopii $FSTAB."
echo "Kopia zapasowa fstab: $BAK"
sed -E "s|$FSTAB_LINE.*|UUID=$NEWUUID $MOUNT ext4 defaults,nofail,x-systemd.device-timeout=15s 0 2|" "$BAK" > "$FSTAB" ||
    fail "nie mogę zapisać $FSTAB. Poprzednia wersja: $BAK"
grep -n "$MOUNT" "$FSTAB"
systemctl daemon-reload

echo "== 6/6: montuję i przywracam dane =="
systemctl start "$UNIT" || fail "montaż ext4: journalctl -u $UNIT -n 20"
check_mounted
rsync -aAH --info=progress2 "$DEST/" "$MOUNT/" || fail "przywracanie danych nie powiodło się."

echo "Porównuję przywrócone dane z kopią:"
compare "$DEST" "$MOUNT" --exclude=/lost+found || fail "przywrócone dane różnią się od kopii."
echo "OK — dane przywrócone w całości."

echo ""
echo "Uruchamiam kontenery:"
docker start $CONTAINERS
echo "Gotowe. Kopia zostaje w $DEST — skasuj ją dopiero, gdy sprawdzisz muzykę."
