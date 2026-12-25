#!/usr/bin/env bash
set -euo pipefail

APP_NAME="ASG PCB"
APP_ID="asg-pcb"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ASSETS_DIR="$SCRIPT_DIR/assets"
TARGET_DIR="$HOME/Apps/$APP_ID"
DESKTOP_DIR="$HOME/.local/share/applications"
DESKTOP_FILE="$DESKTOP_DIR/$APP_ID.desktop"

echo "=== Installer $APP_NAME ==="

# 0. Pastikan folder assets ada
if [ ! -d "$ASSETS_DIR" ]; then
    echo "Error: Folder assets tidak ditemukan di $ASSETS_DIR"
    exit 1
fi

# 1. Buat direktori tujuan
mkdir -p "$TARGET_DIR"
mkdir -p "$DESKTOP_DIR"

# 2. Salin file aplikasi dari folder assets (asg-pcb.py, asg-pcb.png, dan folder venv jika ada)
echo "[1/4] Menyalin file dari $ASSETS_DIR ke $TARGET_DIR ..."
for item in asg-pcb.py asg-pcb.png; do
    if [ -e "$ASSETS_DIR/$item" ]; then
        cp -f "$ASSETS_DIR/$item" "$TARGET_DIR/"
    else
        echo "Peringatan: $item tidak ditemukan di $ASSETS_DIR"
    fi
done

if [ -d "$ASSETS_DIR/venv" ]; then
    rm -rf "$TARGET_DIR/venv"
    cp -r "$ASSETS_DIR/venv" "$TARGET_DIR/"
    # Perbaiki permission eksekusi di dalam venv/bin jika diperlukan
    chmod +x "$TARGET_DIR/venv/bin/"* 2>/dev/null || true
elif [ -d "$ASSETS_DIR/.venv" ]; then
    rm -rf "$TARGET_DIR/.venv"
    cp -r "$ASSETS_DIR/.venv" "$TARGET_DIR/"
    chmod +x "$TARGET_DIR/.venv/bin/"* 2>/dev/null || true
else
    echo "Info: Folder venv tidak ditemukan di $ASSETS_DIR, akan menggunakan python3 sistem."
fi

# 3. Tentukan interpreter Python yang dipakai
if [ -x "$TARGET_DIR/venv/bin/python" ]; then
    PYTHON_EXEC="$TARGET_DIR/venv/bin/python"
elif [ -x "$TARGET_DIR/.venv/bin/python" ]; then
    PYTHON_EXEC="$TARGET_DIR/.venv/bin/python"
else
    PYTHON_EXEC="python3"
fi

# Beri izin eksekusi pada script utama
if [ -f "$TARGET_DIR/asg-pcb.py" ]; then
    chmod +x "$TARGET_DIR/asg-pcb.py"
fi

# 4. Buat file .desktop
echo "[2/4] Membuat desktop entry di $DESKTOP_FILE ..."
cat << EOF > "$DESKTOP_FILE"
[Desktop Entry]
Version=1.0
Type=Application
Name=$APP_NAME
Comment=Aplikasi pembuat layout PCB
Exec=$PYTHON_EXEC $TARGET_DIR/asg-pcb.py
Path=$TARGET_DIR
Icon=$TARGET_DIR/asg-pcb.png
Terminal=false
Categories=Development;Electronics;Engineering;
StartupNotify=true
EOF

chmod 644 "$DESKTOP_FILE"

# 5. Perbarui cache menu desktop
echo "[3/4] Memperbarui database menu aplikasi..."
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
fi
if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 >/dev/null 2>&1 || true
fi

echo "[4/4] Selesai! $APP_NAME sudah terpasang di $TARGET_DIR dan muncul di menu aplikasi."
echo "Catatan: Jika folder venv dipindahkan antar komputer dengan versi Python/path berbeda,"
echo "         Anda mungkin perlu membuat ulang venv di $TARGET_DIR."
