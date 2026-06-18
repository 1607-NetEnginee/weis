#!/bin/bash
# ============================================================
# WEIS — Build Script untuk Paket Debian (.deb)
# WiFi Experience Intelligence System
# ============================================================
# Usage: ./build_deb.sh
# Membutuhkan: dpkg-deb (sudah ada di semua Debian/Ubuntu)
# ============================================================

set -euo pipefail

CYAN='\033[0;36m'
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m'

log()  { echo -e "${CYAN}[BUILD]${NC} $1"; }
ok()   { echo -e "${GREEN}  ✓${NC} $1"; }
err()  { echo -e "${RED}  ✗${NC} $1"; exit 1; }

# ── Baca versi dari pyproject.toml secara otomatis ──────────────────────────
VERSION=$(grep '^version' pyproject.toml | head -1 | sed 's/version = "\(.*\)"/\1/')
PACKAGE_NAME="weis_${VERSION}_all"

echo ""
echo -e "${CYAN}╔══════════════════════════════════════════╗${NC}"
echo -e "${CYAN}║  📦 WEIS .deb Builder v${VERSION}            ║${NC}"
echo -e "${CYAN}╚══════════════════════════════════════════╝${NC}"
echo ""

# ── Validasi: pastikan dijalankan dari root repo ─────────────────────────────
if [ ! -f "pyproject.toml" ] || [ ! -d "weis" ]; then
    err "Jalankan script ini dari root folder repositori WEIS!"
fi

# ── Pastikan dpkg-deb tersedia ────────────────────────────────────────────────
if ! command -v dpkg-deb &> /dev/null; then
    err "dpkg-deb tidak ditemukan. Install dengan: sudo apt install dpkg-dev"
fi

# ── Step 1: Bersihkan sisa build lama ────────────────────────────────────────
log "Step 1/6: Bersihkan build lama..."
rm -rf "$PACKAGE_NAME" "${PACKAGE_NAME}.deb"
ok "Direktori build bersih"

# ── Step 2: Buat struktur folder build sementara ─────────────────────────────
log "Step 2/6: Buat struktur direktori build..."
mkdir -p "$PACKAGE_NAME/DEBIAN"
mkdir -p "$PACKAGE_NAME/opt/weis"
mkdir -p "$PACKAGE_NAME/lib/systemd/system"
ok "Struktur direktori siap"

# ── Step 3: Salin source code Python ─────────────────────────────────────────
log "Step 3/6: Salin source code..."
# Salin package Python (tanpa file cache/bytecode)
cp -r weis "$PACKAGE_NAME/opt/weis/"
# Salin manifes build
cp pyproject.toml "$PACKAGE_NAME/opt/weis/"
# Salin README
[ -f README.md ] && cp README.md "$PACKAGE_NAME/opt/weis/"
# Bersihkan bytecode Python jika ada
find "$PACKAGE_NAME/opt/weis/" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find "$PACKAGE_NAME/opt/weis/" -name "*.pyc" -delete 2>/dev/null || true
ok "Source code disalin ke $PACKAGE_NAME/opt/weis/"

# ── Step 4: Salin file manajemen paket Debian ────────────────────────────────
log "Step 4/6: Salin file kontrol Debian..."
cp debian/DEBIAN/control  "$PACKAGE_NAME/DEBIAN/"
cp debian/DEBIAN/postinst "$PACKAGE_NAME/DEBIAN/"
cp debian/DEBIAN/prerm    "$PACKAGE_NAME/DEBIAN/"
cp debian/DEBIAN/postrm   "$PACKAGE_NAME/DEBIAN/"
# Wajib: chmod +x untuk semua skrip maintainer
chmod 0755 "$PACKAGE_NAME/DEBIAN/postinst"
chmod 0755 "$PACKAGE_NAME/DEBIAN/prerm"
chmod 0755 "$PACKAGE_NAME/DEBIAN/postrm"
ok "File kontrol Debian siap"

# ── Step 5: Salin konfigurasi systemd ────────────────────────────────────────
log "Step 5/6: Salin konfigurasi systemd..."
cp debian/lib/systemd/system/weis.service "$PACKAGE_NAME/lib/systemd/system/"
ok "Systemd service file disalin"

# ── Step 6: Kompilasi menjadi .deb ───────────────────────────────────────────
log "Step 6/6: Kompilasi paket .deb..."
dpkg-deb --root-owner-group --build "$PACKAGE_NAME"

# ── Bersihkan direktori build sementara ──────────────────────────────────────
rm -rf "$PACKAGE_NAME"

# ── Verifikasi hasil ──────────────────────────────────────────────────────────
if [ -f "${PACKAGE_NAME}.deb" ]; then
    SIZE=$(du -sh "${PACKAGE_NAME}.deb" | cut -f1)
    echo ""
    echo -e "${GREEN}╔══════════════════════════════════════════════════╗${NC}"
    echo -e "${GREEN}║  ✨ Build sukses!                                ║${NC}"
    echo -e "${GREEN}╚══════════════════════════════════════════════════╝${NC}"
    echo ""
    echo "  File  : ${PACKAGE_NAME}.deb"
    echo "  Ukuran: $SIZE"
    echo ""
    echo "  Install dengan:"
    echo "    sudo dpkg -i ${PACKAGE_NAME}.deb"
    echo ""
else
    err "Build gagal! File .deb tidak ditemukan."
fi
