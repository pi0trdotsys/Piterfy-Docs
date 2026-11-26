# Piterfy Monitoring (Prometheus + Grafana)

Lekki, samodzielny stack monitoringu dysków i stanu serwera dla Piterfy. Bez
uprzywilejowanych kontenerów — SMART zbierany jest na hoście i wystawiany przez
`node_exporter` (textfile collector).

## Komponenty
| Kontener | Rola |
|---|---|
| `piterfy-node-exporter` | metryki hosta: systemy plików, I/O dysków, CPU, RAM |
| `piterfy-prometheus` | zbieranie i przechowywanie metryk (retencja 90 dni) |
| `piterfy-grafana` | dashboardy + alerty (e-mail/Telegram), UI pod `/grafana/` |

## Sieć
Wszystko podłącza się do istniejącej sieci Dockera `piterfy-stack_piterfy_net`
(zewnętrznej). Caddy (projekt główny) proxuje `/grafana/*` → `piterfy-grafana:3000`.

## SMART (host → textfile)
- `smart/disk-smart-textfile.py` — dla każdego dysku `smartctl -a -j` (USB: fallback `-d sat`),
  zapis metryk `piterfy_disk_smart_*` do `/var/lib/node_exporter/textfile/disk_smart.prom`.
- `smart/piterfy-smart-collector.service` + `.timer` — uruchamiane jako root co 5 min.

## Uruchomienie
```bash
# 1) sekrety (hasło admina Grafany + hasło aplikacji Gmail do SMTP)
$EDITOR ~/piterfy-stack/monitoring/.env

# 2) kolektor SMART + timer (root)
sudo install -m 0644 ~/piterfy-stack/monitoring/smart/piterfy-smart-collector.service \
                    /etc/systemd/system/piterfy-smart-collector.service
sudo install -m 0644 ~/piterfy-stack/monitoring/smart/piterfy-smart-collector.timer \
                    /etc/systemd/system/piterfy-smart-collector.timer
sudo systemctl daemon-reload
sudo systemctl enable --now piterfy-smart-collector.timer

# 3) stack monitoringu
cd ~/piterfy-stack/monitoring && docker compose up -d

# 4) przeładuj Caddy (po dodaniu trasy /grafana/*)
cd ~/piterfy-stack && docker compose restart piterfy-caddy
```

Grafana: `http://piterfy.prosinski.eu/grafana/` (login `admin` + hasło z `.env`).

## Alerty
W Grafenie (Alerting → Contact points) skonfiguruj **Email** (SMTP z `.env`) i
**Telegram** (`TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` z `~/piterfy-stack/.env`),
a następnie reguły m.in.:
- zajętość FS > 85% / > 92% (`100 - node_filesystem_avail_bytes / node_filesystem_size_bytes*100`),
- `piterfy_disk_smart_health == 0` (SMART FAILED),
- `piterfy_disk_smart_temperature_celsius > 60` (warn) / `> 70` (crit),
- `piterfy_disk_smart_percentage_used > 90`,
- `up == 0` (exporter/prometheus down).

## Uwagi
- Dysk USB (`sda`) często nie udostępnia SMART przez mostek — wtedy
  `piterfy_disk_smart_available{disk="sda"} 0`; zajętość i I/O nadal są widoczne z node_exporter.
- Retencja Prometeusza: 90 dni (zmień w `docker-compose.yml`).
