# Naprawa montowania dysku USB z muzyką (Piterfy)

## Problem

Dysk USB „SSD CX400” (`/dev/sda2`, NTFS, UUID `881AF3301AF319C0`) po restarcie
serwera nie montuje się w `/srv/media/USB`, bo sterownik jądra `ntfs3` odmawia
montowania woluminu oznaczonego jako „dirty” (nieczyste odmontowanie — najpewniej
zanik zasilania lub twardy reset przy podłączonym dysku).

W logu jądra widać:

```
ntfs3(sda2): It is recommended to use chkdsk.
ntfs3(sda2): volume is dirty and "force" flag is not set!
```

Skutek: trzy kontenery muzyczne wymagają katalogu `/srv/media/USB/Muzyka`
(bind-mount z `create_host_path: false`), więc kończą działanie z `Exited (127)`:

- `piterfy-navidrome`
- `piterfy-discover`
- `piterfy-beets`

Istniejący `start-after-usb.sh` (crontab `@reboot`) czeka na dysk i dopiero wtedy
uruchamia kontenery. Skoro dysk się nie montuje, skrypt po 15 minutach kończy pracę
i zostawia kontenery zatrzymane — dlatego trzeba naprawić **samo montowanie**, a nie
skrypt startujący kontenery.

## Krok 1 — napraw teraz (bez utraty danych)

`ntfsfix -d` tylko czyści flagę dirty i resetuje dziennik NTFS — **nie usuwa plików**.

```bash
sudo ~/piterfy-stack/ops/fix-usb-now.sh
```

Skrypt: czyści flagę dirty, montuje dysk i startuje trzy kontenery muzyczne.

## Krok 2 — rozwiązanie trwałe (wybierz JEDNO)

### Opcja A — zamiana sterownika na `ntfs-3g` (rekomendowana)

`ntfs-3g` **domyślnie** wykonuje `recover` (odtwarza dziennik NTFS i montuje
„brudny” wolumin), więc po tej zmianie dysk sam się zamontuje nawet po kolejnym
nieczystym restarcie. Zmiana dotyczy jednej linii w `/etc/fstab`.

```bash
sudo ~/piterfy-stack/ops/apply-fstab-ntfs-3g.sh
```

Nowa linia (dla podglądu):

```
UUID=881AF3301AF319C0 /srv/media/USB ntfs-3g rw,nosuid,nodev,noexec,nofail,x-systemd.device-timeout=15s,uid=1000,gid=1000,umask=022 0 0
```

Minus: `ntfs-3g` to sterownik FUSE (nieco wolniejszy od jądrowego `ntfs3`) — przy
muzyce i imporcie beets bez znaczenia. Poważne uszkodzenie NTFS nadal wymaga
`chkdsk` z Windowsa.

### Opcja B — `ntfs3` + automatyczny `ntfsfix` przed montażem

Zostajesz przy szybkim sterowniku jądra, a przy każdym starcie unit systemd czyści
flagę dirty **przed** montażem.

```bash
sudo ~/piterfy-stack/ops/apply-fstab-auto-ntfsfix.sh
```

Instaluje plik `srv-media-USB-ntfsfix.service` do `/etc/systemd/system/` i dopisuje
do linii fstab opcje `x-systemd.wants=…` oraz `x-systemd.after=…`.

### Opcja C — migracja dysku na `ext4` (najtrwalsza)

Całkowicie eliminuje problemy NTFS. Muzyka zostaje na dysku zewnętrznym — zmienia
się tylko system plików. Wymaga **katalogu na kopię na innym nośniku** (o pojemności
większej niż zawartość dysku USB).

```bash
sudo ~/piterfy-stack/ops/migrate-usb-to-ext4.sh /sciezka/do/kopii
```

Skrypt znajduje partycję po UUID (nazwa `/dev/sda2` może się zmienić po restarcie),
montuje ją, robi pełną kopię i porównuje ją z oryginałem sumami kontrolnymi. Dopiero
po przepisaniu UUID partycji odmontowuje ją, formatuje na ext4, aktualizuje fstab
i przywraca dane (z ponownym porównaniem).

Każda różnica i każdy błąd przed formatowaniem kończą skrypt, zanim cokolwiek zostanie
skasowane. Skrypt odmawia też, gdy z tego samego dysku zamontowane jest coś jeszcze
(np. `/`, `/boot` albo swap) oraz gdy katalog na kopię leży na formatowanej partycji.

### Odrzucone: `ntfs3` + `force`

Montowanie „brudnego” woluminu NTFS do zapisu z `force` może pogłębić niespójności —
przy wymogu „zero utraty danych” nie używaj tego jako domyślnego rozwiązania.
Ewentualnie jednorazowo, tylko do odczytu, w sytuacji awaryjnej.

## Po naprawie

Po każdym restarcie `start-after-usb.sh` sam uruchomi kontenery muzyczne, gdy dysk
będzie zamontowany. Nie trzeba zmieniać crontaba.
