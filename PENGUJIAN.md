# Panduan pengujian

Satu tempat untuk semua pengujian di repo ini: apa yang sudah diuji, hasilnya, dan cara mengulang atau menambah uji baru.
Cukup baca file ini; riwayat percakapan lama tidak diperlukan. Di sesi Claude Code baru, tulis misalnya:
"Baca PENGUJIAN.md, lalu ulangi backtest" atau "Baca PENGUJIAN.md, lalu uji aturan ini: ...".

## 1. Mau menguji apa?

| Yang mau diketahui | Langkah | Lama |
|---|---|---|
| Kode masih benar setelah diubah | [A](#a-tes-otomatis) | beberapa detik |
| Hasil backtest lama masih berlaku dengan data terbaru | [B](#b-mengulang-backtest) | di bawah 2 menit |
| Sebuah aturan "buang saham kalau ..." berguna atau tidak | [C](#c-menguji-aturan-buang-yang-baru) | sekitar 30 detik |
| Cara baru memilih saham untuk ~1 bulan | [D](#d-menguji-cara-baru-memilih-saham-monthly) | di bawah 2 menit |
| Model atau effort Claude mana yang cukup | [E](#e-membandingkan-model-claude) | belasan menit, memakai kuota |
| Sistemnya untung atau tidak | [F](#f-uji-maju-jurnal) | berminggu-minggu |

Berita, skor sentimen, skor fundamental, dan penilaian Claude tidak punya data historis. Hal itu hanya bisa diuji lewat F.

## 2. Yang sudah diuji

| # | Tanggal | Pertanyaan | Skrip | Hasil | Keputusan |
|---|---|---|---|---|---|
| 1 | 6 Des 2026 | Uji kecil: 12 sinyal 20 Nov, daily dan weekly | tidak ada | Tidak ada pick daily yang kena TP1; weekly 4 dari 6 untung tipis | Terlalu kecil, digantikan nomor 3 |
| 2 | 19 Des 2026 | Volume 5 hari vs 50 hari lebih baik daripada 1 hari vs 20 hari? | `backtest_volume.py` | Sedikit lebih baik, belum meyakinkan | Ukuran baru dipakai sejak v3 |
| 3 | 22 Des 2026 | Harga antre, SL, TP, dan lama pegang mana yang untung? (288 kombinasi per mode) | `backtest_plan.py` | 0 dari 288 untung. Aturan sekarang: weekly −0,14R, daily −0,22R per trade | `/daily` hanya paper |
| 4 | 23 Des 2026 | Buang saham yang TP1-nya di atas harga tertinggi 60 hari? | `backtest_aturan.py` | Weekly +0,04R (t 0,5), daily +0,04R (t 1,9). Belum meyakinkan | Jangan dijadikan alasan tunggal membuang saham |
| 5 | 23 Des 2026 | Hanya masuk saat IHSG di atas MA20 dan MA50? | `backtest_aturan.py` | Weekly +0,08R (t 1,0), daily +0,02R (t 0,8). Yang lolos tetap rugi | Tidak dijadikan aturan |
| 6 | 25 Des 2026 | Aturan monthly sekarang untung? | `backtest_monthly.py` bagian 1 | −0,06R per trade, −0,16R sejak 2023 | `/weekly` dan `/monthly` juga hanya paper |
| 7 | 25 Des 2026 | Saham yang kuat 12 bulan, tenang, atau berdividen tinggi lebih baik? | `backtest_monthly.py` bagian 2 dan 3 | Tidak ada yang lolos. Terdekat: kuat 12 bulan (t 2,1; syarat 2,4), melemah di 45 saham terlikuid (t 1,1), pernah turun 53% | Tidak dipakai |
| 8 | 25 Des 2026 | Beli menjelang cum-date dividen untung? | `backtest_dividend.py` | Tidak (−0,29% sesudah fee). Di ex-date harga turun sekitar 66% dari dividennya | Dividen dekat bukan alasan beli atau menahan |
| 9 | 25 Des 2026 | Model dan effort Claude mana yang cukup? | [benchmark/](benchmark/README.md) | Sonnet, Opus, dan Fable sama-sama 100; Haiku kadang salah tanggal | Sonnet 5.6 low disarankan |
| 10 | berjalan | Pick sistem ini untung? | `journal.py` | Belum cukup trade | Tunggu 30 trade selesai per mode |
| 11 | berjalan | Seleksi dan skor berita berguna? | `shadow.py` | Belum cukup run | Tunggu 20 run |
| 12 | 25 Des 2026 | Buang saham yang SL-nya lebih dari 8% di bawah harga antre? | `backtest_aturan.py` | Gagal: yang lolos malah lebih jelek (weekly −0,10R, t −1,3; daily −0,06R, t −1,0) | Tidak dipakai |

Nomor 7 dicek ulang dengan harga yang disesuaikan dividen (Adj Close) dan hasilnya sama (t 2,2). Rincian nomor 2, 3, 6, 7, dan 8
ada di [README](README.md#uji-historis). Semua backtest dijalankan ulang pada 25 Des 2026 dan angkanya cocok dengan tabel ini.
Angka jurnal (nomor 10 dan 11) tidak ditulis di sini karena data pribadi; lihat dengan langkah F.

**Sudah dicoba, jangan diulang dengan sedikit variasi:** menyetel jarak SL/TP atau lama pegang, filter resistance, filter arah IHSG,
batas jarak SL, dan mengejar dividen. Menambah indikator teknikal ke skor juga kecil peluangnya, karena di uji nomor 3 skor teknikal tidak
memprediksi hasil. Terus mencoba variasi di data yang sama pada akhirnya menghasilkan
sesuatu yang terlihat bagus karena kebetulan. Boleh diuji lagi kalau ada data baru, misalnya setahun ke depan.

## 3. Langkah demi langkah

Semua perintah dijalankan dari folder utama repo. Sekali di awal: `pip install yfinance pandas numpy pytest`.

### A. Tes otomatis

1. `python -m pytest -q tests`
2. Semua harus `passed`. Tes tidak mengunduh data dan tidak memanggil Claude.
3. Jalankan setiap kali kode diubah, sebelum commit.

### B. Mengulang backtest

1. Jalankan yang diperlukan. Keempatnya boleh bersamaan:
   ```
   python trader/backtest_volume.py
   python trader/backtest_plan.py
   python trader/backtest_monthly.py
   python trader/backtest_dividend.py
   ```
   Untuk uji nomor 4, 5, dan 12: `python trader/backtest_aturan.py`, lalu sekali lagi dengan `--mode daily`.
2. Baca hasilnya:
   - **R** = hasil dibagi risiko rencana. −0,14R berarti rata-rata rugi 14% dari jarak ke SL, sesudah fee.
   - **t** = seberapa yakin hasilnya bukan kebetulan. Di bawah 2 belum meyakinkan.
   - **A dan B** (atau latih dan uji) = periode awal dan akhir. Hasil yang bagus harus bagus di keduanya.
3. Bandingkan dengan tabel bagian 2. Beda kecil wajar karena datanya bertambah.
4. Kalau kesimpulannya berubah, perbarui tabel bagian 2 dan README. Jangan langsung mengubah `config.json`: aturan `/evaluate`
   mensyaratkan 30 trade selesai dan persetujuan pemilik.

`backtest_monthly.py` dan `backtest_dividend.py` menyimpan unduhan hari itu di `data/cache/`. Hapus file `.pkl` di sana kalau mau
mengunduh ulang.

### C. Menguji aturan buang yang baru

1. Tulis aturannya dalam satu kalimat, lengkap dengan angkanya, **sebelum** melihat hasil apa pun.
2. Tambahkan satu baris di `ATURAN` di `trader/backtest_aturan.py`. Contoh bentuknya (uji nomor 12, sudah ada di sana):
   ```python
   "SL paling jauh 8%": lambda q: q["sl"] / q["order"] >= 0.92,
   ```
   `True` berarti lolos. Kolom yang tersedia ditulis di awal file itu.
3. `python trader/backtest_aturan.py` (tambah `--mode daily` untuk daily).
4. Baca vonisnya: `LOLOS`, `BELUM MEYAKINKAN`, atau `GAGAL`. Batas t otomatis naik kalau aturannya bertambah, jadi aturan lama
   jangan dihapus.
5. `LOLOS` hanya berarti aturan itu memilah. Lihat juga R yang lolos: kalau tetap minus, sistemnya tetap rugi.
6. Apa pun hasilnya, tambahkan satu baris di tabel bagian 2.

### D. Menguji cara baru memilih saham (monthly)

1. Tulis idenya, alasannya, dan syarat lolosnya di docstring `trader/backtest_monthly.py` sebelum menjalankan.
2. Tambahkan perhitungannya di fungsi yang menghitung `MOMENTUM`, `CALM`, dan `DIVIDEND`, dan naikkan `MIN_T`. Untuk empat ide 2,5.
3. Tulis tesnya di `tests/test_backtest_monthly.py`, terutama bahwa skornya tidak memakai data masa depan.
4. `python trader/backtest_monthly.py`, lalu baca bagian 3 juga: ide yang baik tetap baik di 45 saham terlikuid, dengan jumlah saham
   berbeda, dan dengan tanggal yang digeser.
5. Catat di tabel bagian 2.

### E. Membandingkan model Claude

1. `python benchmark/akun.py` untuk melihat paket mana yang akan dipakai. Login command line bisa berbeda dari login aplikasi.
   Kalau bukan akun yang dimaksud, jalankan `python benchmark/akun.py login` dan pastikan akunnya benar di browser.
2. Cek sisa kuota di aplikasi dan tetapkan batas berhenti.
3. Model baru: tambahkan nama dan harganya di `HARGA` di `benchmark/laporan.py`.
4. Tentukan mulai dari mana:
   - **Menambah ronde:** `python benchmark/jalankan.py --ulangan 3 --rencana`, lalu ulangi tanpa `--rencana`. Hasil lama tidak diulang.
   - **Mulai dari nol**, wajib kalau `benchmark/soal.py` diubah karena kuncinya ikut berubah: pindahkan `benchmark/hasil/mentah.jsonl`
     ke luar folder itu, lalu jalankan tanpa `--ulangan`.
5. Coba sedikit dulu: tambahkan `--maks 8`. Lihat apakah kuota yang bergerak memang kuota yang benar, baru lanjutkan.
   Batasi model dengan `--model claude-sonnet-5-6` dan effort dengan `--effort low high`.
6. `python benchmark/laporan.py --tulis` untuk tabelnya.
7. Kalau banyak model salah di soal yang sama, baca soalnya. Bisa jadi soalnya yang ambigu, seperti P32.
8. Perintah sungguhan: `python benchmark/babak_akhir.py claude-sonnet-5-6:low:weekly`. Jalan di salinan, jurnal asli tidak tersentuh.
9. Perbarui tabel di `benchmark/README.md`.

### F. Uji maju (jurnal)

Ini satu-satunya uji yang menilai sistem secara utuh, termasuk berita dan penilaian Claude.

1. Jalankan `/weekly` (atau `/daily`, `/monthly`) sebelum bursa buka. Pick dan semua kandidat tercatat otomatis.
2. Setelah bursa tutup, jalankan `/evaluate`.
3. Baca kesimpulannya hanya kalau sampelnya cukup: 30 trade selesai per mode untuk jurnal, 20 run untuk jurnal bayangan.
4. Uang riil baru dibuka kalau `python trader/limits.py` menyatakan boleh.
5. Jangan mengubah aturan seleksi di tengah jalan. Kalau harus, naikkan versi di `trader/WORKFLOW.md`, karena hasil antar versi
   tidak boleh dicampur.

## 4. Aturan main

1. Tulis pertanyaan dan syarat lolos sebelum melihat hasil.
2. Semakin banyak ide dicoba, semakin tinggi syaratnya. Batas t: 1 ide 1,96; 2 ide 2,24; 3 ide 2,4; 4 ide 2,5.
3. Harus bagus di periode awal **dan** akhir.
4. Selalu sesudah fee, dan bandingkan dengan pembanding (rata-rata saham lain atau IHSG).
5. Hasil gagal tetap dicatat, supaya tidak diuji ulang.
6. Backtest bisa membuang ide jelek, tapi tidak membuktikan ide bagus. Bukti akhirnya tetap jurnal.
7. Uji di salinan kalau skripnya bisa menulis ke `data/`. Data pribadi (`data/`, `config.json`, `limits.json`) tidak boleh ikut ter-commit.

## 5. Jebakan yang pernah terjadi

- **Candle harian menipu untuk TP dekat.** Harga tertinggi hari itu bisa terjadi sebelum order terisi. Pakai candle per jam.
- **Harga yang cuma menyentuh harga antre belum tentu terisi.** Jurnal dan backtest menghitungnya tidak terisi.
- **Hari yang belum selesai bukan candle lengkap.** Jurnal melewatkannya sampai 16:30 WIB, dan pick yang dibuat saat bursa buka hanya
  memakai harga sesudah analisis. Kalau aturan jurnal berubah, hitung ulang dengan `journal.py evaluate --all` lalu `shadow.py --all`.
- **Daftar saham adalah daftar sekarang.** Saham yang sudah delisting tidak ikut, jadi hasil backtest cenderung terlalu bagus.
- **Pesan `1h data not available ... within the last 730 days`** untuk satu dua saham bisa diabaikan; saham itu memakai candle harian.
- **Kuota yang dipantau belum tentu yang terpakai.** Benchmark pernah berjalan di akun yang salah karena login command line berbeda.
- **Soal terlalu mudah.** Kalau semua model dapat 100 di uji coba, soalnya belum bisa membedakan.
- **Kunci jawaban juga bisa salah.** Periksa soal yang banyak salahnya sebelum menyalahkan model.

## 6. Mencatat pengujian baru

Tambahkan baris di tabel bagian 2 dengan format ini, lalu jalankan langkah A dan commit:

```
| nomor | tanggal | pertanyaan | skrip | hasil dengan angka dan t | keputusan |
```
