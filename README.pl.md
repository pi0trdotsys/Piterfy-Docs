<div align="center">

<img src="ops/piterfy-logo.png" width="96" alt="">

# Piterfy Docs

**Jak zbudowany jest domowy serwer muzyki Piterfy, jak go pilnować i naprawiać: dla autora i dla każdego, kto buduje coś podobnego.**

[🇬🇧 English](README.md) · 🇵🇱 Polski

[![CI](https://github.com/pi0trdotsys/Piterfy-Docs/actions/workflows/ci.yml/badge.svg)](https://github.com/pi0trdotsys/Piterfy-Docs/actions/workflows/ci.yml)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
[![Licencja](https://img.shields.io/github/license/pi0trdotsys/Piterfy-Docs)](LICENSE)

[**Aplikacja Piterfy**](https://github.com/pi0trdotsys/Piterfy-Android/blob/main/README.pl.md) · [Monitoring](monitoring/README.md) · [Naprawa dysku USB](ops/README-usb.md) · [Zgłoś problem](https://github.com/pi0trdotsys/Piterfy-Docs/issues)

</div>

Piterfy to samodzielnie hostowana platforma muzyczna. Strumieniuje własną bibliotekę, codziennie szuka nowej muzyki przez Soulseek, sama ją taguje i robi miksy.

Tutaj opisana jest strona serwera: z jakich kontenerów się składa, jak utwór trafia do biblioteki, jak pilnowane są dyski i co zrobić, gdy dysk z muzyką się nie zamontuje. Kod aplikacji i hasła celowo są gdzie indziej.

## Funkcje

- **Architektura na jednej stronie.** Diagram i tabela ośmiu kontenerów z rolą każdego z nich.
- **Droga utworu.** Od pobrania z Soulseek do odtwarzacza, krok po kroku.
- **Prawdziwa awaria z wyjaśnieniem.** Dysk z muzyką nie zamontował się po zaniku zasilania: objawy, przyczyna, naprawa doraźna i trwała.
- **Gotowy monitoring.** Prometheus i Grafana z panelem dysków, procesora i pamięci oraz alertami przez e-mail i Telegram.
- **Zdrowie dysków.** Skrypt co 5 minut czyta dane SMART, bez uprzywilejowanych kontenerów.
- **Skrypty naprawcze.** Montowanie dysku, zmiana sterownika i przejście z NTFS na ext4 ze sprawdzoną kopią.

## Jak zacząć

Żeby czytać dokumentację, nie trzeba niczego instalować. Zacznij tutaj:

1. [Architektura](#architektura) i [Przepływ muzyki](#przepływ-muzyki) pokazują, jak działa całość.
2. [Dysk USB z biblioteką](#dysk-usb-z-biblioteką) wyjaśnia awarię i jej naprawę. Wszystkie warianty naprawy opisuje [`ops/README-usb.md`](ops/README-usb.md) (po polsku).
3. W [`monitoring/README.md`](monitoring/README.md) (po polsku) są polecenia, które uruchamiają monitoring.

> [!WARNING]
> Skrypty w `ops/` mają wpisany identyfikator jednego konkretnego dysku i ścieżki jednego konkretnego serwera, a `migrate-usb-to-ext4.sh` formatuje dysk. Zanim uruchomisz skrypt u siebie, przeczytaj go i zmień te wartości.

## Architektura

<img src="docs/architecture.svg" alt="Diagram: użytkownik łączy się przez tunel Cloudflare i Caddy z Navidrome, który udostępnia bibliotekę z dysku USB; discover, slskd i beets dokładają nową muzykę" width="100%">

*Tabela wyjaśnia każdy element diagramu.*

| Kontener | Rola |
|---|---|
| `piterfy-navidrome` | serwer muzyki (Navidrome), udostępnia bibliotekę i API |
| `piterfy-caddy` | reverse proxy, dokłada interfejs Piterfy |
| `piterfy-cloudflared` | tunel Cloudflare, dostęp z zewnątrz |
| `piterfy-slskd` | klient Soulseek, wyszukuje i pobiera utwory |
| `piterfy-discover` | codzienne odkrywanie muzyki, playlisty „Odkrywaj”, raporty, podcasty |
| `piterfy-beets` | import i tagowanie (beets), ReplayGain, analiza widma |
| `piterfy-dj` | miksy i radio |
| `piterfy-connect` | mostek API |

## Przepływ muzyki

<img src="docs/data-flow.svg" alt="Diagram: Soulseek, slskd, katalog incoming, beets, biblioteka na dysku USB, Navidrome, Caddy, tunel Cloudflare i słuchacz" width="100%">

1. `discover` i `dj` wyszukują utwory w Soulseek przez `slskd`.
2. `slskd` zapisuje pobrane pliki w katalogu `incoming/`.
3. `beets` przenosi je do biblioteki, poprawia tagi oraz liczy ReplayGain i widmo.
4. `navidrome` udostępnia bibliotekę użytkownikowi przez `caddy` i tunel Cloudflare.

## Dysk USB z biblioteką

Biblioteka leży na zewnętrznym dysku USB montowanym w `/srv/media/USB` (muzyka w `/srv/media/USB/Muzyka`). Korzystają z niej trzy kontenery: `piterfy-navidrome`, `piterfy-discover` i `piterfy-beets`. Montują ją z opcją `create_host_path: false`, więc celowo **nie** startują, gdy dysku nie ma. Inaczej Navidrome oznaczyłby całą bibliotekę jako brakującą.

Po każdym restarcie skrypt `start-after-usb.sh` (crontab `@reboot`) czeka na dysk do 15 minut i dopiero wtedy uruchamia te trzy kontenery.

### Awaria: „volume is dirty” i kontenery Exited (127)

Po zaniku zasilania sterownik jądra `ntfs3` odmówił zamontowania woluminu NTFS oznaczonego jako „dirty”:

```
ntfs3(sda2): It is recommended to use chkdsk.
ntfs3(sda2): volume is dirty and "force" flag is not set!
```

Dysk nie był zamontowany, więc trzy kontenery zakończyły się z `Exited (127)` (błąd OCI runtime: brak ścieżki bind-mount).

<img src="docs/usb-mount-fix.svg" alt="Diagram: czysty wolumin się montuje i kontenery startują; oznaczonego jako dirty ntfs3 nie zamontuje, a naprawą jest doraźnie ntfsfix, a na stałe ntfs-3g" width="100%">

**Naprawa doraźna.** To samo robi skrypt `ops/fix-usb-now.sh`:

```bash
sudo ntfsfix -d /dev/disk/by-uuid/881AF3301AF319C0
sudo systemctl start srv-media-USB.mount
docker start piterfy-navidrome piterfy-discover piterfy-beets
```

**Naprawa trwała.** Zmień sterownik na `ntfs-3g` (`ops/apply-fstab-ntfs-3g.sh`). Domyślnie wykonuje on `recover` i sam montuje „brudny” wolumin. Linia w `/etc/fstab`:

```
UUID=881AF3301AF319C0 /srv/media/USB ntfs-3g rw,nosuid,nodev,noexec,nofail,x-systemd.device-timeout=15s,uid=1000,gid=1000,umask=022 0 0
```

Najtrwalsze jest przeniesienie dysku na ext4 skryptem `ops/migrate-usb-to-ext4.sh`. Kopiuje on wszystko na inny nośnik, porównuje kopię sumami kontrolnymi i formatuje dysk dopiero, gdy przepiszesz jego identyfikator. Szczegóły są w [`ops/README-usb.md`](ops/README-usb.md).

## Monitoring

| Kontener | Rola |
|---|---|
| `piterfy-node-exporter` | metryki serwera: systemy plików, obciążenie dysków, procesor, pamięć |
| `piterfy-prometheus` | zbiera metryki i trzyma je przez 90 dni |
| `piterfy-grafana` | panel i alerty |

Grafana zgłasza alert, gdy:

- system plików jest zapełniony w ponad 85% przez 10 minut,
- SMART zgłasza, że dysk ulega awarii,
- dysk ma ponad 65°C przez 5 minut,
- źródło metryk nie odpowiada przez 2 minuty.

## Technologie

- Serwer: Docker, Navidrome, Caddy, cloudflared, slskd, beets
- Monitoring: Prometheus, Grafana, node_exporter, smartctl
- Obsługa: skrypty powłoki, Python (tylko biblioteka standardowa), jednostki systemd
- Dokumentacja: Markdown i ręcznie pisane diagramy SVG, bez zewnętrznych bibliotek

## Dla deweloperów

| Ścieżka | Co tam jest |
|---|---|
| `docs/` | trzy diagramy SVG |
| `monitoring/` | plik Docker Compose, konfiguracja Prometheusa i Grafany, skrypt SMART |
| `ops/` | skrypty naprawcze dysku USB i generator logo |
| `tests/` | testy skryptu migracji na ext4 na katalogach tymczasowych, bez dotykania prawdziwego dysku |

```bash
python3 -m unittest discover -s tests
```

CI sprawdza też składnię skryptów oraz plików YAML i JSON.

Hasła i tokeny nigdy nie trafiają do repozytorium: `monitoring/.env.example` zawiera tylko nazwy wartości, które trzeba uzupełnić.

## Status projektu

Projekt aktywny. Znane ograniczenia:

- Pliki opisują jeden konkretny serwer. To przykład, a nie gotowy instalator, i nie ma tu pliku Docker Compose kontenerów muzycznych.
- Diagramy i dwa szczegółowe poradniki są tylko po polsku.
- Wiele przejściówek USB nie przekazuje danych SMART. Monitoring pokazuje wtedy tylko zapełnienie i obciążenie dysku.

## Licencja

[MIT](LICENSE)
