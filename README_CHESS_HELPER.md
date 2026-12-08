# Chess Helper

Aplikasi Python untuk membaca papan catur di jendela **Microsoft Edge**
(non-CDP) atau browser Chrome yang sudah berjalan (mode CDP) secara
real-time, menghitung **3 langkah terbaik** dengan **Stockfish**, lalu
menggambar **tiga panah berwarna** beserta persentasenya di atas papan.
Aplikasi **tidak menggerakkan mouse dan tidak mengklik bidak**; interaksi
tetap sepenuhnya manual.

```
┌──────────────────────────────────┐
│  papan web (chess.com/lichess)    │
│      ┌───────────────────┐        │
│      │ ♞╮  56% ┌──►      │  <-- SVG overlay (pointer-events: none)
│      │  ╰──────┘         │        │
│      └───────────────────┘        │
└──────────────────────────────────┘
       ▲ FEN              │ 3 kandidat + %
       │                  ▼
  pembaca DOM  ──────►  Stockfish 19 (MultiPV 3)
```

## Fitur

- `playwright` **sync API** membuka **Microsoft Edge** yang terpasang di
  Windows lewat `channel="msedge"` (profil persisten agar login tersimpan).
  Penanda otomatisasi Playwright disembunyikan (`--enable-automation`
  diabaikan, `AutomationControlled` dinonaktifkan, `navigator.webdriver`
  dibuat `undefined` lewat init script context), dan User-Agent asli Edge
  tidak ditimpa.
- Mode CDP memilih tab **Chess.com yang aktif** dan memantau papan di tab
  tersebut; jendela Chrome tetap menjadi milik pengguna.
- Pembaca DOM yang mendukung:
  - chess.com: `.piece.wp.square-52`, papan `wc-chess-board`, class `flipped`;
  - Lichess: `<cg-board><piece class="white king">`, orientasi
    `orientation-black`, posisi lewat `transform: translate(...)`;
  - papan generik dengan class petak `square-e4`, `sq-e4`, `e4`,
    `data-square="e4"`, atau posisi visual (bounding box).
- Deteksi orientasi papan (putih/hitam di bawah).
- Konversi bidak menjadi **FEN valid** dengan pelacakan langkah legal:
  hak rok, en passant, giliran, dan nomor langkah ikut diperbarui.
- Analisis Stockfish berbatas waktu **0,3 detik** per posisi dengan
  **MultiPV = 3**, sehingga tiga kandidat langkah terbaik tampil sekaligus.
- Skor kandidat (centipawn atau mate) diubah menjadi persentase bobot dengan
  softmax terkalibrasi (suhu 80 centipawn); total selalu 100%.
- Tiga panah berlapis, digambar dari opsi ke-3 ke opsi ke-1 agar kandidat
  terbaik berada di lapisan paling atas:
  - opsi 1: cyan `#00d2ff`, tebal, opasitas 0.9;
  - opsi 2: kuning emas `#ffd000`, sedang, opasitas 0.8;
  - opsi 3: merah `#ff5e5e`, tipis, opasitas 0.65.
- Pangkal dan ujung panah tepat di **titik tengah petak**. Gerakan kuda
  memakai jalur siku (lurus 2 petak lalu berbelok 1 petak), bidak lain
  memakai garis lurus.
- Lencana persentase berlatar gelap `rgba(15, 23, 42, 0.88)` dengan teks
  berwarna senada panah, ditempatkan tepat di atas petak tujuan.
- Overlay `<svg>` transparan dengan `pointer-events: none`, z-index tinggi,
  digambar ulang saat papan digulir/di-resize dan saat posisi berubah.
- Analisis berjalan di thread terpisah, jadi pembacaan papan tetap responsif.
- Mendukung papan di dalam iframe.

## Instalasi

Dari folder proyek (folder ini sudah berisi `stockfish.exe`):

```powershell
python -m pip install -r requirements.txt

# Untuk menjalankan tes otomatis (memakai Chromium bawaan Playwright):
python -m playwright install chromium
```

Aplikasi utama memakai **Microsoft Edge yang sudah terpasang** di Windows
(channel `msedge`), jadi tidak perlu mengunduh browser tambahan untuk
pemakaian normal.

Python 3.10+ disarankan (diuji dengan Python 3.14 dan Stockfish 19).

## Menjalankan

```powershell
python chess_helper.py
```

Perintah di atas membuka Microsoft Edge pada halaman analisis Lichess. Buka
papan catur di jendela tersebut (atau jalankan dengan `--url`). Tiga panah
kandidat muncul otomatis setiap kali posisi berubah, lengkap dengan
persentase di atas petak tujuan. Tekan `Ctrl+C` di terminal untuk berhenti.

Contoh:

```powershell
# chess.com
python chess_helper.py --url https://www.chess.com/play/computer

# Lichess
python chess_helper.py --url https://lichess.org/analysis

# halaman demo lokal (tanpa internet, bagus untuk uji cepat)
python chess_helper.py --url "file:///D:/chess-helper/tests/board_demo.html"

# pilih papan tertentu dan paksa orientasi
python chess_helper.py --url https://www.chess.com/play/computer --board "wc-chess-board"
python chess_helper.py --orientation black
```

### Menyambung ke Chrome yang sudah berjalan (CDP)

Jika Chrome sudah terbuka dan login ke Chess.com, jalankan Chrome dengan
remote debugging, lalu sambungkan helper tanpa membuka profil atau jendela
baru:

```powershell
# 1. Tutup semua Chrome, lalu jalankan dengan port debugging
chrome.exe --remote-debugging-port=9222 --user-data-dir="C:\temp\chrome-cdp"

# 2. Buka Chess.com dan mulai permainan di tab tersebut

# 3. Jalankan helper dan sambungkan ke Chrome itu
python chess_helper.py --cdp-url http://127.0.0.1:9222
```

Pada mode ini `--profile`, `--url`, dan `--headless` tidak dipakai; aplikasi
memilih tab Chess.com yang sedang aktif (atau tab terlihat lain yang punya
papan). Saat helper dihentikan, Chrome tetap terbuka. Pastikan hanya satu
proses Chrome yang memakai folder profil tersebut.

Catatan: aplikasi menyembunyikan penanda otomatisasi standar Playwright agar
tidak mengganggu situs, tetapi **tidak menjamin lolos Cloudflare**. Jika
muncul halaman "Performing security verification", selesaikan verifikasi
secara manual di jendela Edge. Aplikasi tidak memecahkan captcha dan tidak
menyamar sebagai manusia. Setelah lolos, cookie disimpan di folder profil.

## Opsi

| Opsi | Default | Keterangan |
| --- | --- | --- |
| `--url URL` | `https://lichess.org/analysis` | Halaman yang dibuka saat mulai. |
| `--engine PATH` | `stockfish.exe` | Lokasi binary Stockfish. |
| `--time DETIK` | `0.3` | Batas waktu analisis per posisi. |
| `--threads N` | `2` | Jumlah thread Stockfish. |
| `--hash MB` | `128` | Ukuran hash Stockfish. |
| `--poll DETIK` | `0.12` | Interval pembacaan DOM. |
| `--board SELECTOR` | otomatis | Selector CSS papan, mis. `#board`. |
| `--orientation auto\|white\|black` | `auto` | Paksa orientasi papan. |
| `--turn auto\|white\|black` | `auto` | Paksa giliran (berguna saat masuk ke posisi tengah permainan). |
| `--profile FOLDER` | `.browser-profile` | Profil browser Edge (cookie/login). |
| `--cdp-url URL` | - | Sambung ke Chrome yang berjalan lewat CDP, mis. `http://127.0.0.1:9222`. |
| `--headless` | mati | Tanpa jendela; untuk pengujian. |
| `--duration DETIK` | `0` | Berhenti otomatis setelah N detik. |
| `--debug` | mati | Log debug. |

## Cara kerja

1. **Baca DOM.** Setiap ±0,12 detik fungsi JavaScript memindai papan yang
   terlihat, mengubah elemen bidak menjadi peta `petak -> bidak`, mendeteksi
   orientasi dan indikator giliran (jam aktif / highlight langkah terakhir).
2. **Bangun FEN.** Jika ada posisi sebelumnya, semua langkah legal dicoba dan
   penempatan hasilnya dibandingkan dengan DOM. Langkah yang cocok
   diterapkan ke objek `chess.Board`, sehingga rokade, en passant, dan
   metadata lain benar. Jika DOM melompat (game baru / papan lain), state
   disusun ulang dari bidak yang terlihat. Hanya FEN yang lolos
   `Board.is_valid()` yang dikirim ke engine.
3. **Analisis.** FEN terbaru dimasukkan ke antrean; Stockfish dijalankan di
   thread terpisah dengan `chess.engine.Limit(time=0.3)` dan `multipv=3`.
   Permintaan lama otomatis dibuang jika posisi sudah berubah. Skor tiap
   kandidat diubah ke nilai kualitas (centipawn, atau nilai besar untuk mate)
   lalu ke persentase melalui softmax terkalibrasi.
4. **Gambar panah.** Tiga kandidat diubah menjadi petak asal/tujuan. Sebuah
   `<svg>` transparan `position: fixed` dipasang tepat di atas bounding box
   papan. Panah digambar berurutan dari peringkat 3 ke 1, dengan pangkal dan
   ujung di pusat petak, jalur siku untuk kuda, dan badge persentase di atas
   petak tujuan. Overlay mengikuti scroll/resize lewat
   `requestAnimationFrame` dan memakai `pointer-events: none`.

## Struktur file

```
chess_helper.py            # entry point CLI
chesshelper/
  app.py                   # loop Playwright + peluncuran Edge/anti-deteksi
  dom.py                   # JavaScript pembaca DOM + snapshot
  tracker.py               # snapshot -> FEN legal (chess.Board)
  engine.py                # Stockfish MultiPV 3, skor -> persentase
  overlay.py               # 3 panah SVG, jalur kuda, badge persentase
tests/
  board_demo.html          # papan demo ala chess.com (bisa ?auto=1)
  test_app.py              # opsi CLI + pemilihan tab mode CDP
  test_tracker.py
  test_integration.py
  test_engine.py
requirements.txt
README_CHESS_HELPER.md
```

## Pengujian

```powershell
python -m unittest discover -s tests -v
```

Tes mencakup:

- pelacakan FEN (langkah biasa, makan, rokade, en passant, promosi,
  resinkronisasi, orientasi terbalik);
- pembaca DOM chess.com-like dan Lichess-like, termasuk papan di iframe;
- opsi CLI `--cdp-url` dan pemilihan tab Chess.com aktif pada mode CDP;
- overlay SVG (posisi tepat di atas papan, transparan, `pointer-events:none`,
  tiga panah berurutan, warna/ketebalan/opasitas, pusat petak, jalur kuda,
  badge persentase, arah panah untuk orientasi putih/hitam);
- integrasi Stockfish (3 kandidat legal, total persentase 100%, bestmove
  legal dalam ±0,3 detik).

Untuk uji visual cepat tanpa situs eksternal:

```powershell
python chess_helper.py --url "file:///D:/chess-helper/tests/board_demo.html"
```

## Batasan

- Papan yang dirender penuh ke `<canvas>`/WebGL (tanpa elemen bidak di DOM)
  tidak dapat dibaca.
- Papan di dalam Shadow DOM tertutup, atau situs dengan struktur bidak yang
  sangat tidak lazim, mungkin perlu `--board` dan penyesuaian selector.
- Jika masuk ke tengah permainan saat tidak ada indikator giliran/highlight,
  giliran bisa salah ditebak; gunakan `--turn white` atau `--turn black`.
- Hak rok pada posisi awal tengah permainan ditebak dari posisi raja/benteng
  di petak asal. Jika raja/benteng pernah bergerak lalu kembali, hak rok bisa
  lebih besar dari seharusnya. Setelah langkah berikutnya, pelacakan legal
  mengoreksinya.
- Analisis 0,3 detik berarti panah bisa terlambat sedikit pada permainan
  bullet/blitz yang sangat cepat.
- Persentase adalah bobot relatif antar kandidat pada waktu analisis singkat,
  bukan probabilitas kemenangan yang presisi. Beberapa posisi bisa menghasilkan
  persentase berdekatan (mis. 34%/33%/33%).
- User-Agent tidak ditimpa oleh aplikasi. Pada mode `--headless`, Edge sendiri
  masih menambahkan token `HeadlessChrome` pada User-Agent; gunakan mode
  terlihat (tanpa `--headless`) agar identitas Edge asli sepenuhnya tampil.
- Overlay mengikuti persegi papan, bukan animasi bidak; pada papan 3D atau
  bersudut miring, pusat petak bisa bergeser.

## Etika penggunaan

Gunakan alat ini untuk **analisis, latihan, dan belajar**, atau di tempat yang
memang mengizinkan bantuan engine. Menggunakan bantuan engine pada permainan
berating/berhadiah di situs mana pun umumnya melanggar aturan situs tersebut
dan dapat menyebabkan akun diblokir. Tanggung jawab penggunaan ada pada
pengguna.
