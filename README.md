# ASG PCB

Aplikasi desktop ringan untuk menggambar layout PCB, dibuat dengan Python dan PySide6 dalam satu file (`asg-pcb.py`). Cocok untuk PCB satu sisi buatan sendiri.

- **Top**: komponen (garis, busur, teks, gambar)
- **Bottom**: jalur dan polygon ground
- **Pad**: tampil di kedua sisi
- Semua ukuran dalam **milimeter**

## Fitur

- Pad bulat dan kotak dengan ukuran dan lubang yang bisa diatur
- Jalur dengan belokan 45° otomatis
- Polygon ground dengan jarak isolasi
- Garis, lingkaran, busur, teks, dan gambar
- Library komponen buatan sendiri, dengan label dan nilai
- Blok seleksi, copy, cut, paste, dan Tile
- Grid dan ALT snap yang bisa diatur
- Undo dan redo
- Export PDF untuk dicetak

<img width="1366" height="768" alt="Screenshot_20261228_213957" src="https://github.com/user-attachments/assets/d0333392-9808-4d01-8fcd-9dbcbf287641" />


## Instalasi (Linux)

Kebutuhan: `python3` beserta modul `venv`, dan koneksi internet untuk mengunduh PySide6 saat pertama kali dipasang. Di Ubuntu/Debian:

```bash
sudo apt install python3-venv libxcb-cursor0
```

Lalu jalankan installer **tanpa sudo**:

```bash
bash install.sh
```

Installer akan:

1. Menyalin aplikasi, ikon, dan library komponen ke `~/Apps/asg-pcb/`
2. Membuat virtual environment di folder tersebut dan memasang PySide6
3. Menambahkan **ASG PCB** ke menu aplikasi

Setelah selesai, buka **ASG PCB** dari menu aplikasi.

### Instalasi tanpa internet

Unduh paketnya di komputer yang terhubung internet (versi Python dan arsitekturnya harus sama), lalu salin folder proyek beserta `assets/wheels/`:

```bash
pip download PySide6 -d assets/wheels
```

Jika folder `assets/wheels/` ada, installer memakainya dan tidak mengunduh apa pun.

### Memperbarui

Jalankan lagi `bash install.sh`. Jika `assets/library.json` ada, library yang terpasang **ditimpa**, dan yang lama dicadangkan sebagai `library.backup-TANGGAL-JAM.json`. Komponen buatan Anda bisa diambil lagi dari cadangan itu.

### Menghapus

Perintah ini juga menghapus library komponen, jadi cadangkan dulu `library.json` jika perlu.

```bash
rm -rf ~/Apps/asg-pcb
rm ~/.local/share/applications/asg-pcb.desktop
```

### Menjalankan tanpa instalasi

```bash
pip install PySide6
python3 assets/asg-pcb.py
```

## Struktur Proyek

```
.
├── install.sh
├── README.md
└── assets/
    ├── asg-pcb.py      # aplikasi
    ├── asg-pcb.png     # ikon
    ├── library.json    # library komponen
    └── wheels/         # opsional, untuk instalasi offline
```

## Navigasi

| Aksi | Kontrol |
|---|---|
| Zoom | Scroll |
| Geser papan kanan/kiri | Ctrl + scroll |
| Geser papan atas/bawah | Shift + scroll |
| Geser bebas | Tahan tombol tengah mouse |
| Tampilan Semua / Top / Bottom | `1` / `2` / `3` |

Ukuran papan diatur lewat **Papan L** (lebar) dan **Papan T** (tinggi).

## Menggambar

| Alat | Tombol | Cara pakai |
|---|---|---|
| Pilih | `S` | Klik untuk memilih, geser untuk memindahkan |
| Pad bulat | `P` | Klik di papan |
| Pad kotak | `K` | Klik di papan |
| Jalur (bottom) | `J` | Klik titik demi titik, selesai dengan klik kanan atau Enter |
| Garis (top) | `G` | Sama seperti jalur |
| Lingkaran / busur (top) | `L` | Klik pusat, lalu klik untuk menentukan jari-jari |
| Polygon / ground (bottom) | `O` | Klik tiap sudut, tutup dengan klik titik awal atau klik kanan |
| Teks | `X` | Klik di papan, lalu isi teksnya |
| Pasang komponen | `C` | Pilih komponen, lalu klik di papan |

`Esc` membatalkan gambar yang sedang dibuat.

Untuk busur, gunakan **Sudut awal** dan **Besar busur**. Pintasannya: `F` (360°), `H` (180°), `Q` (90°).

### Jalur 45°

Belokan mengikuti arah gerak mouse pertama.

- `Spasi`: menukar urutan (mendatar dulu atau tegak dulu)
- `A`: mematikan atau menyalakan belokan otomatis
- **Sudut 45°**: panjang belokan, isi `0` untuk siku

### Ground

1. Klik ganda pada pad atau jalur untuk menandainya sebagai ground. Semua yang tersambung ikut ditandai (garis hijau). Klik ganda lagi untuk membatalkan.
2. Gambar area dengan alat **Polygon**.
3. Atur **Jarak isolasi** lebih dari `0` agar area menjauhi objek yang bukan ground. Nilai `0` berarti tanpa isolasi.

## Seleksi dan Edit

| Aksi | Kontrol |
|---|---|
| Pilih atau batalkan satu objek | Shift + klik |
| Blok seleksi | Shift + geser (objek harus seluruhnya di dalam kotak) |
| Pilih semua | Ctrl + A |
| Geser per grid | Tombol panah |
| Geser 10 grid | Shift + panah |
| Putar 90° | `R` |
| Copy / Cut / Paste | Ctrl + C / X / V |
| Hapus | Delete atau Backspace |
| Tile | Ctrl + T |
| Undo / Redo | Ctrl + Z / Ctrl + Y |
| Edit teks, label, atau nilai | `E` |
| Menu cepat | Klik kanan pada objek (mode Pilih) |

### Tile

Memperbanyak objek terpilih dalam susunan kolom dan baris. Jumlah X dan Y sudah termasuk objek asli. Jarak diukur dari satu titik ke titik yang sama pada salinan berikutnya. Nilai negatif membuat salinan ke kiri atau ke atas.

### ALT snap

Tahan **Alt** untuk memakai langkah yang lebih halus (awalnya 0.1 mm, diatur di **ALT snap**), baik saat menggeser dengan panah atau mouse maupun saat menggambar.

> Di sebagian desktop Linux, Alt + geser mouse dipakai untuk memindahkan jendela. Klik tahan dulu baru tekan Alt, atau ubah tombol pemindah jendela menjadi Super.

## Komponen

**Membuat komponen:**

1. Gambar pad dan garisnya.
2. Blok semuanya, lalu tekan **Ctrl + M**.
3. Isi nama dan awalan label (misalnya `R`, `C`, `U`).

Pad pertama menjadi titik acuan komponen. Jalur dan polygon tidak ikut disimpan.

**Mengubah komponen:** pecah dengan **Ctrl + B**, edit, blok semua bagiannya, lalu **Ctrl + M** dengan nama yang sama.

**Menghapus:** menu **Komponen → Hapus dari library**.

Library disimpan di `library.json`, di folder yang sama dengan `asg-pcb.py` (hasil instalasi: `~/Apps/asg-pcb/`).

`N` menampilkan atau menyembunyikan label, dan `V` untuk nilai.

## Gambar

- **Ctrl + I**: sisipkan PNG, JPG, atau BMP (diubah menjadi hitam-putih)
- `+` / `-`: perbesar atau perkecil
- `T`: pindahkan gambar atau teks antara layer top dan bottom

## File dan Export

| Aksi | Kontrol |
|---|---|
| Buka | Ctrl + O |
| Simpan | Ctrl + S |
| Simpan sebagai | Ctrl + Shift + S |
| Export PDF | Ctrl + E |

Proyek disimpan dalam format JSON.

PDF berisi dua halaman: **bottom** (jalur dan pad), lalu **top** (komponen). Tersedia opsi mirror tiap halaman, menyembunyikan pad di top, serta mencetak label dan nilai.

> Cetak dengan skala **100% / actual size** agar ukurannya tepat, lalu cek dengan penggaris sebelum dipakai.
