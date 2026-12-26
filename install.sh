#!/usr/bin/env bash
set -euo pipefail

APP_NAME="ASG PCB"
APP_ID="asg-pcb"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ASSETS_DIR="$SCRIPT_DIR/assets"
TARGET_DIR="$HOME/Apps/$APP_ID"
DESKTOP_DIR="$HOME/.local/share/applications"
DESKTOP_FILE="$DESKTOP_DIR/$APP_ID.desktop"
LIB_DIR="$HOME/.config/pcbku"
VENV="$TARGET_DIR/venv"

die() { echo "Error: $*" >&2; exit 1; }

echo "=== Installer $APP_NAME ==="

# 0. Pemeriksaan awal
[ "$(id -u)" -ne 0 ] || die "Jangan jalankan dengan sudo."
[ -f "$ASSETS_DIR/$APP_ID.py" ] || die "$ASSETS_DIR/$APP_ID.py tidak ditemukan."
command -v python3 >/dev/null 2>&1 || die "python3 belum terpasang."
python3 -c "import venv, ensurepip" 2>/dev/null \
    || die "Modul venv belum ada. Ubuntu/Debian: sudo apt install python3-venv"

# 1. Salin file aplikasi
echo "[1/4] Menyalin file ke $TARGET_DIR ..."
mkdir -p "$TARGET_DIR" "$DESKTOP_DIR"
cp -f "$ASSETS_DIR/$APP_ID.py" "$TARGET_DIR/"
if [ -f "$ASSETS_DIR/$APP_ID.png" ]; then
    cp -f "$ASSETS_DIR/$APP_ID.png" "$TARGET_DIR/"
else
    echo "Peringatan: ikon $APP_ID.png tidak ditemukan."
fi

# Library komponen ke $HOME/.config/pcbku: timpa dengan yang baru, yang lama dicadangkan
if [ -f "$ASSETS_DIR/library.json" ]; then
    mkdir -p "$LIB_DIR"
    if [ -f "$LIB_DIR/library.json" ]; then
        cp "$LIB_DIR/library.json" "$LIB_DIR/library.backup-$(date +%Y%m%d-%H%M%S).json"
    fi
    cp -f "$ASSETS_DIR/library.json" "$LIB_DIR/"
fi

# 2. Buat venv di komputer ini (venv tidak boleh disalin antar komputer)
echo "[2/4] Menyiapkan Python dan PySide6 ..."
if ! "$VENV/bin/python" -c "import PySide6.QtWidgets" >/dev/null 2>&1; then
    rm -rf "$VENV"
    python3 -m venv "$VENV"
    if [ -d "$ASSETS_DIR/wheels" ]; then
        "$VENV/bin/python" -m pip install --no-index --find-links "$ASSETS_DIR/wheels" PySide6 \
            || die "Gagal memasang dari folder wheels."
    else
        "$VENV/bin/python" -m pip install PySide6 \
            || die "Gagal mengunduh PySide6. Periksa koneksi internet."
    fi
fi
"$VENV/bin/python" -c "import PySide6.QtWidgets" || die "PySide6 tidak bisa dimuat (lihat pesan di atas)."

if command -v ldconfig >/dev/null 2>&1 || [ -x /sbin/ldconfig ]; then
    if ! { ldconfig -p 2>/dev/null || /sbin/ldconfig -p; } | grep libxcb-cursor >/dev/null; then
        echo "Peringatan: libxcb-cursor belum ada. Ubuntu/Debian: sudo apt install libxcb-cursor0"
    fi
fi

# 3. Desktop entry
echo "[3/4] Membuat menu aplikasi ..."
cat << EOF > "$DESKTOP_FILE"
[Desktop Entry]
Version=1.0
Type=Application
Name=$APP_NAME
Comment=Aplikasi pembuat layout PCB
Exec="$VENV/bin/python" "$TARGET_DIR/$APP_ID.py"
Path=$TARGET_DIR
Icon=$TARGET_DIR/$APP_ID.png
Terminal=false
Categories=Development;Electronics;Engineering;
StartupNotify=true
EOF
chmod 644 "$DESKTOP_FILE"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
fi
if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 >/dev/null 2>&1 || true
fi

echo "[4/4] Selesai! $APP_NAME terpasang di $TARGET_DIR."
