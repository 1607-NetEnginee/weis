# WEIS — WiFi Experience Intelligence System

```
 ██╗    ██╗███████╗██╗███████╗
 ██║    ██║██╔════╝██║██╔════╝
 ██║ █╗ ██║█████╗  ██║███████╗
 ██║███╗██║██╔══╝  ██║╚════██║
 ╚███╔███╔╝███████╗██║███████║
  ╚══╝╚══╝ ╚══════╝╚═╝╚══════╝

WiFi Experience Intelligence System
"Melayani troubleshooting jaringan secepat angin"
```

## Deskripsi

WEIS adalah **portable network troubleshooting OS** berbasis terminal untuk engineer jaringan profesional yang mengelola infrastruktur **MikroTik enterprise multi-gedung**.

WEIS bukan sekadar bandwidth monitor. WEIS fokus pada **Quality of Experience (QoE)** — menjawab pertanyaan sesungguhnya: *"Mengapa user mengeluh WiFi lemot padahal bandwidth masih besar?"*

---

## Filosofi

> "Signal bagus tidak berarti koneksi bagus."

WiFi adalah **airtime sharing**, bukan bandwidth sharing. WEIS memahami ini dan menganalisis:

- Apakah airtime sehat atau tersaturasi?
- Apakah retransmission tinggi karena interference?
- Apakah ada sticky client yang tidak mau roam?
- Apakah ada legacy device menurunkan performa seluruh cell?
- Apakah bufferbloat menyebabkan latency spike?
- Apakah channel terlalu padat dari AP tetangga?

---

## Environment Target

```
12 Gedung × MikroTik Router
├── CAPsMAN Controller (per gedung)
├── Topologi: Cisco Three-Tier (Core/Distribution/Access)
├── Seluruh AP: MikroTik CAPsMAN
├── Akses: RouterOS API (bukan SSH)
└── Engineer: Debian 12 + WireGuard VPN
```

---

## Quick Start

### 1. Instalasi

```bash
# Clone atau download WEIS
git clone https://github.com/yourorg/weis.git
cd weis

# Install (Debian 12)
sudo bash scripts/install.sh
```

### 2. Konfigurasi

```bash
# Edit config
nano ~/.weis/config.yaml

# Enkripsi password router
weis config encrypt-password "adminPassword123"
# Output: ENC:gAAAAAB... (paste ke config.yaml)
```

### 3. Gunakan

```bash
# Inspeksi client berdasarkan IP
weis client inspect 192.168.1.100

# Inspeksi berdasarkan hostname
weis client inspect andi

# Inspeksi berdasarkan MAC
weis client inspect AA:BB:CC:DD:EE:FF

# Lihat semua client bermasalah
weis client list --problem

# Analisis airtime
weis airtime scan

# Deteksi sticky client
weis roaming analyze

# Test bufferbloat
weis qos test 192.168.1.100

# Scan interference
weis interference scan

# Dashboard realtime
weis dashboard
```

---

## Contoh Output

### `weis client inspect andi`

```
╭─────────────────────────────────────────────────────────╮
│ ◉ CLIENT INSPECTOR               QoE Score: 42/100 [RED] │
╰─────────────────────────────────────────────────────────╯

  Hostname          andi-iphone11
  MAC Address       AA:BB:CC:DD:EE:FF
  IP Address        192.168.5.120
  Connected AP      GEDUNG-B-LT2
  Building          GEDUNG-B
  Band / Channel    2.4GHz  CH6

  RSSI              -79 dBm             [POOR]
  SNR               12 dB
  TX Rate           54 Mbps
  CCQ               45%
  TX Retransmit     38%                 [CRITICAL]
  TX Airtime        87%                 [HIGH]

ROOT CAUSE ANALYSIS:
   85%  AIRTIME_CONGESTION       [CRITICAL]
   80%  HIGH_RETRANSMISSION      [CRITICAL]
   65%  STICKY_CLIENT            [MEDIUM]

REKOMENDASI:
  → Pindah client ke AP dengan airtime lebih rendah
  → Aktifkan band steering ke 5GHz
  → Aktifkan kick-on-weak-signal di CAPsMAN (threshold -75 dBm)
  → Cek channel interference — jalankan weis interference scan

Koneksi sangat buruk. Intervensi kritis diperlukan.
```

### `weis airtime scan`

```
           Airtime Analysis
AP Name              Building    Clients  TX Airtime%  Status
────────────────────────────────────────────────────────────
GEDUNG-A-LT1         GEDUNG-A       8        35%     ● HEALTHY
GEDUNG-A-LT2         GEDUNG-A      12        52%     ● MODERATE
GEDUNG-B-LT1         GEDUNG-B      22        88%     ● HIGH
GEDUNG-B-LT2         GEDUNG-B      27        94%     ● SATURATED
GEDUNG-C-LT1         GEDUNG-C       5        28%     ● HEALTHY
```

### `weis roaming analyze`

```
Terdeteksi 3 sticky client

  AA:BB:CC:DD:EE:FF - Current: GEDUNG-B-LT1 (-82 dBm) → Better: GEDUNG-B-LT2 (-55 dBm)
  11:22:33:44:55:66 - Current: GEDUNG-A-LT2 (-79 dBm) → Better: GEDUNG-A-LT3 (-61 dBm)
  99:88:77:66:55:44 - Current: GEDUNG-C-LT1 (-77 dBm) → Better: GEDUNG-C-LT2 (-58 dBm)
```

---

## Architecture

```
weis/
├── cli.py                    # Entry point CLI (Typer)
├── core/
│   ├── inspector.py          # Orchestrator utama
│   └── config_loader.py      # Config + encryption
├── api/
│   ├── mikrotik/
│   │   └── client.py         # Async RouterOS API client
│   └── telegram/
│       └── bot.py            # Telegram bot integration
├── wireless/
│   ├── capsman/
│   │   └── collector.py      # CAPsMAN data collector
│   └── roaming/
│       └── analyzer.py       # Roaming & sticky client analysis
├── analyzer/
│   ├── rootcause/
│   │   └── engine.py         # Rule-based RCA engine (CORE)
│   ├── airtime/
│   │   └── scanner.py        # Airtime analysis
│   └── qos/
│       └── bufferbloat.py    # Bufferbloat detection
├── diagnostics/
│   └── latency.py            # ICMP latency prober
├── storage/
│   └── database.py           # SQLite async storage
├── dashboards/
│   └── tui/
│       └── app.py            # Textual TUI dashboard
├── reports/
│   └── exporters.py          # HTML/PDF/JSON report generator
├── snapshots/
│   └── manager.py            # Config backup & diff
└── config/
    └── config.example.yaml   # Example configuration
```

---

## Root Cause Analysis Engine

Engine RCA WEIS adalah **rule-based intelligent troubleshooting engine** — bukan AI generatif. Menggunakan logika deterministik berbasis pengalaman engineer senior.

### Rules yang diimplementasikan:

| Rule | Trigger | Severity |
|------|---------|----------|
| `AIRTIME_CONGESTION` | Airtime > 75-90% | CRITICAL/HIGH |
| `HIGH_RETRANSMISSION` | TX Retry > 20-35% | CRITICAL/HIGH |
| `WEAK_SIGNAL` | RSSI < -75 dBm | HIGH |
| `STICKY_CLIENT` | RSSI < -72 dBm (tidak roam) | MEDIUM |
| `LOW_PHY_RATE` | Rate rendah relatif band | MEDIUM |
| `AP_OVERLOAD` | > 25 client per AP | HIGH |
| `LEGACY_CLIENT` | Rate ≤ 54 Mbps di 2.4GHz | MEDIUM |
| `BAND_STEERING_NEEDED` | RSSI OK di 2.4GHz | LOW |
| `BUFFERBLOAT` | Latency > 100ms | HIGH |
| `DNS_LATENCY` | DNS > 50ms | MEDIUM |

Setiap rule menghasilkan `probability (%)` dan setelah semua rules dijalankan, engine menghitung:
- **Primary cause** (probabilitas tertinggi)
- **QoE Score** (0-100, dikurangi per severity)
- **Recommendations** yang spesifik dan actionable

---

## MikroTik API Integration

WEIS menggunakan RouterOS API (port 8728/8729-SSL) karena SSH dimatikan.

### Router User yang diperlukan (minimal privilege):

```
/user add name=weis-readonly group=read
/user set weis-readonly password=secure_password
```

### CAPsMAN Paths yang diquery:

```
/caps-man/registration-table    # Active wireless clients
/caps-man/remote-cap            # Connected APs (CAPs)
/caps-man/interface             # CAPsMAN interfaces
/interface/wireless/registration-table  # Fallback jika non-CAPsMAN
```

---

## VPN Integration (WireGuard)

WEIS dirancang untuk engineer remote. Konfigurasi WireGuard:

```ini
# /etc/wireguard/wg0.conf
[Interface]
PrivateKey = <engineer_private_key>
Address = 10.99.0.2/24
DNS = 10.99.0.1

[Peer]
PublicKey = <server_public_key>
Endpoint = vpn.perusahaan.com:51820
AllowedIPs = 192.168.1.0/24, 192.168.2.0/24, ..., 192.168.12.0/24
PersistentKeepalive = 25
```

```bash
# Aktifkan VPN
sudo wg-quick up wg0

# Verifikasi route ke semua router gedung
ping 192.168.1.1
ping 192.168.2.1

# Jalankan WEIS
weis client list
```

---

## Telegram Bot Setup

```bash
# 1. Buat bot via @BotFather di Telegram
# 2. Dapatkan token

# 3. Tambah ke config
nano ~/.weis/config.yaml
# telegram:
#   token: "1234567890:ABCdef..."
#   chat_id: "123456789"

# 4. Jalankan bot
weis bot start

# Atau sebagai service:
sudo systemctl enable weis-bot
sudo systemctl start weis-bot
```

**Commands bot:**
```
/inspect andi          → Inspeksi client "andi"
/inspect 192.168.1.100 → Inspeksi by IP
/status                → Status semua gedung
/airtime               → Airtime summary
/alerts                → Active alerts
/clients               → Problematic clients
```

---

## Database Schema (SQLite)

Enam tabel utama:

| Tabel | Isi |
|-------|-----|
| `clients` | Registry client (MAC, hostname, IP) |
| `client_metrics` | Time-series metrics (RSSI, retry, airtime) per client |
| `roaming_events` | History roaming, disconnect, sticky detection |
| `alerts` | Alert log dengan status resolved |
| `ap_metrics` | Snapshot metric per AP |
| `config_snapshots` | Backup config router + versioning |

---

## Troubleshooting Workflow

### Skenario: "WiFi Gedung B lantai 2 lambat"

```bash
# Step 1: Lihat semua client Gedung B yang bermasalah
weis client list --building GEDUNG-B --problem

# Step 2: Inspeksi client yang dilaporkan
weis client inspect andi

# Step 3: Cek airtime AP di Gedung B lantai 2
weis airtime scan --building GEDUNG-B

# Step 4: Cek sticky client
weis roaming analyze --building GEDUNG-B

# Step 5: Scan interference jika perlu
weis interference scan

# Step 6: Export report untuk dokumentasi
weis report export andi --format html

# Step 7: Kirim ke tim via Telegram
# (otomatis jika alert threshold terlewati)
```

---

## Roadmap

### v1.1 (Near-term)
- [ ] Auto-remediation: kick sticky client otomatis
- [ ] Anomaly detection berbasis baseline
- [ ] Notifikasi WhatsApp / Email
- [ ] REST API untuk integrasi eksternal

### v1.2
- [ ] Prediktif: kapasitas AP akan jenuh dalam X menit
- [ ] Bandwidth trending per client
- [ ] Multi-tenant support (banyak organisasi)

### v2.0
- [ ] ML-based anomaly detection (offline, on-device)
- [ ] Topologi map visual (gedung floor plan)
- [ ] Integration dengan Grafana/Prometheus
- [ ] Network digital twin simulation

---

## License

MIT License. Lihat [LICENSE](LICENSE).

---

*WEIS dibuat dengan filosofi: engineer seharusnya bisa troubleshoot jaringan dari mana saja, secepat angin.*
