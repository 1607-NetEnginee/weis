#!/usr/bin/env bash
# ============================================================
# WEIS Installation Script — Debian 12 (Bookworm)
# WiFi Experience Intelligence System
# ============================================================
# Usage: sudo bash install.sh
# ============================================================

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
CYAN='\033[0;36m'
YELLOW='\033[1;33m'
DIM='\033[2m'
NC='\033[0m'

WEIS_USER="${SUDO_USER:-$USER}"
WEIS_HOME="/home/$WEIS_USER/.weis"
INSTALL_DIR="/opt/weis"
VENV_DIR="$INSTALL_DIR/venv"

log()  { echo -e "${CYAN}[WEIS]${NC} $1"; }
ok()   { echo -e "${GREEN}  ✓${NC} $1"; }
warn() { echo -e "${YELLOW}  ⚠${NC} $1"; }
err()  { echo -e "${RED}  ✗${NC} $1"; exit 1; }

# ── Banner ───────────────────────────────────────────────────────────────────
echo -e "${CYAN}"
cat << 'EOF'
 ██╗    ██╗███████╗██╗███████╗
 ██║    ██║██╔════╝██║██╔════╝
 ██║ █╗ ██║█████╗  ██║███████╗
 ██║███╗██║██╔══╝  ██║╚════██║
 ╚███╔███╔╝███████╗██║███████║
  ╚══╝╚══╝ ╚══════╝╚═╝╚══════╝
EOF
echo -e "${NC}${DIM}WiFi Experience Intelligence System — Debian 12 Installer${NC}"
echo ""

# ── Check Root ───────────────────────────────────────────────────────────────
if [[ $EUID -ne 0 ]]; then
  err "Script ini memerlukan root. Jalankan: sudo bash install.sh"
fi

log "Menginstall WEIS untuk user: $WEIS_USER"

# ── System Dependencies ───────────────────────────────────────────────────────
log "Step 1/6: Install system dependencies..."
apt-get update -qq
apt-get install -y -qq \
  python3.12 \
  python3.12-venv \
  python3.12-dev \
  python3-pip \
  build-essential \
  libssl-dev \
  libffi-dev \
  libjpeg-dev \
  libpango-1.0-0 \
  libharfbuzz0b \
  libfontconfig1 \
  iproute2 \
  iputils-ping \
  net-tools \
  tcpdump \
  tshark \
  iw \
  aircrack-ng \
  wavemon \
  wireguard-tools \
  sqlite3 \
  git \
  curl \
  wget \
  jq
ok "System dependencies terinstall"

# ── Create directories ────────────────────────────────────────────────────────
log "Step 2/6: Setup directories..."
mkdir -p "$INSTALL_DIR"
mkdir -p "$WEIS_HOME"/{logs,snapshots,cache,reports}
chown -R "$WEIS_USER:$WEIS_USER" "$WEIS_HOME"
ok "Directories siap"

# ── Python Virtual Environment ────────────────────────────────────────────────
log "Step 3/6: Buat Python virtual environment..."
python3.12 -m venv "$VENV_DIR"
source "$VENV_DIR/bin/activate"
pip install --upgrade pip wheel setuptools -q
ok "Venv Python 3.12 siap"

# ── Install WEIS ─────────────────────────────────────────────────────────────
log "Step 4/6: Install WEIS dan dependencies..."
# Copy source ke install dir
cp -r "$(dirname "$0")" "$INSTALL_DIR/src" 2>/dev/null || true

# Install dependencies
pip install -q \
  librouteros \
  routeros-api \
  typer[all] \
  rich \
  textual \
  aiohttp \
  pandas \
  numpy \
  ping3 \
  scapy \
  psutil \
  cryptography \
  python-dotenv \
  pyyaml \
  python-telegram-bot \
  aiosqlite \
  jinja2 \
  matplotlib

# Optional: weasyprint untuk PDF (bisa lama)
pip install -q weasyprint || warn "weasyprint gagal install (PDF export tidak tersedia)"

# Install WEIS itself
if [[ -f "$INSTALL_DIR/src/pyproject.toml" ]]; then
  pip install -q -e "$INSTALL_DIR/src/"
fi

ok "WEIS terinstall"

# ── Create CLI wrapper ────────────────────────────────────────────────────────
log "Step 5/6: Buat CLI wrapper..."
cat > /usr/local/bin/weis << WRAPPER
#!/bin/bash
source "$VENV_DIR/bin/activate"
exec python -m weis.cli "\$@"
WRAPPER
chmod +x /usr/local/bin/weis
ok "CLI wrapper: /usr/local/bin/weis"

# ── Setup config template ─────────────────────────────────────────────────────
log "Step 6/6: Setup konfigurasi..."
CONFIG_FILE="$WEIS_HOME/config.yaml"
if [[ ! -f "$CONFIG_FILE" ]]; then
  cat > "$CONFIG_FILE" << 'CONFIG'
# WEIS Configuration — Edit sesuai environment Anda
routers: []   # Tambahkan router MikroTik Anda di sini

database:
  path: ~/.weis/weis.db

telegram:
  token: ""
  chat_id: ""

thresholds:
  rssi_poor: -75
  retry_critical: 35
  airtime_saturated: 90
  ap_overload: 25

performance:
  concurrency: 12
  timeout: 15
CONFIG
  chown "$WEIS_USER:$WEIS_USER" "$CONFIG_FILE"
  chmod 600 "$CONFIG_FILE"
  ok "Config template: $CONFIG_FILE"
else
  warn "Config sudah ada, tidak ditimpa: $CONFIG_FILE"
fi

# ── Post-install message ──────────────────────────────────────────────────────
echo ""
echo -e "${GREEN}╔════════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║      WEIS berhasil diinstall! 🎉           ║${NC}"
echo -e "${GREEN}╚════════════════════════════════════════════╝${NC}"
echo ""
echo -e "${CYAN}Langkah selanjutnya:${NC}"
echo ""
echo "  1. Edit config:"
echo "     ${DIM}nano $WEIS_HOME/config.yaml${NC}"
echo ""
echo "  2. Tambah router MikroTik Anda ke config"
echo "     (gunakan: weis config encrypt-password <password> untuk enkripsi)"
echo ""
echo "  3. Test koneksi:"
echo "     ${DIM}weis client list${NC}"
echo ""
echo "  4. Inspect client:"
echo "     ${DIM}weis client inspect <IP atau MAC>${NC}"
echo ""
echo "  5. Launch dashboard:"
echo "     ${DIM}weis dashboard${NC}"
echo ""
echo -e "${DIM}Dokumentasi lengkap: /opt/weis/src/docs/${NC}"
echo ""
