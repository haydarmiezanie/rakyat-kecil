# Asisten Trading Saham IDX (MVP)

Rekomendasi saham berbasis teknikal + fundamental + berita, dipanggil lewat slash command di Claude Code.

## Command

| Command | Fungsi |
|---|---|
| `/daily` | Pick intraday untuk hari bursa berikutnya (maks 3) |
| `/weekly` | Pick swing ~5 hari bursa (maks 5) |
| `/monthly` | Pick posisi ~20 hari bursa, bobot fundamental lebih besar (maks 5) |
| `/evaluate` | Cek hasil pick di jurnal terhadap harga aktual + statistik win rate |
| `/daily BBCA,TLKM` | Analisis ticker tertentu saja |

## Cara pasang

### Yang dibutuhkan

- [Git](https://git-scm.com/downloads)
- [Python](https://www.python.org/downloads/) 3.11 atau lebih baru. Di Windows, centang "Add Python to PATH" waktu memasang.
- [Claude Code](https://code.claude.com/docs/en/setup) versi aplikasi atau terminal, dengan paket berbayar (misalnya Pro).
  Paket gratis tidak termasuk Claude Code.

### Langkah

1. **Clone repo ini.**
   ```
   git clone https://github.com/haydarmiezanie/rakyat-kecil.git
   cd rakyat-kecil
   ```
   Tanpa Git: klik **Code > Download ZIP** di halaman repo, lalu ekstrak.

2. **Pasang paket Python.** Di Windows:
   ```
   python -m pip install yfinance pandas numpy
   ```
   Di Mac atau Linux:
   ```
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install yfinance pandas numpy
   ```

3. **Salin pengaturan contoh.**
   ```
   cp trader/config.example.json trader/config.json
   cp trader/limits.example.json trader/limits.json
   ```

4. **Isi angkamu sendiri sebelum menjalankan apa pun.**

   | File | Isi | Dengan apa |
   |---|---|---|
   | `trader/config.json` | `capital_idr` | Modal yang dipakai untuk menghitung lot |
   | `trader/config.json` | `buy_pct` dan `sell_pct` | Fee beli dan jual di broker kamu, dalam persen |
   | `trader/limits.json` | `start_capital_idr` | Total uang di rekening saham sekarang: saldo RDN + nilai saham |

   `start_capital_idr` jangan dibiarkan sesuai contoh. Batas berhentinya 10% di bawah angka itu, jadi kalau uangmu jauh lebih
   kecil, batasnya langsung kena.

5. **Cek pemasangan.**
   ```
   python trader/limits.py
   python trader/analyze.py --mode weekly --top 3
   ```
   Yang pertama harus berakhir dengan `KEPUTUSAN: PAPER SAJA`. Yang kedua mengunduh data harga dan menampilkan 3 kandidat.

6. **Buka foldernya di Claude Code, lalu ketik `/weekly`.** Di aplikasi: tab Code, lalu pilih folder `rakyat-kecil`. Di terminal:
   jalankan `claude` dari dalam folder itu (di Mac atau Linux, aktifkan `.venv` dulu). Claude akan minta izin menjalankan
   script Python dan mencari berita.

7. **Jawab pertanyaan saldo RDN dan saham yang dipegang.** Belum punya rekening saham? Jawab "belum punya, paper saja".

8. **Sesudah bursa tutup, jalankan `/evaluate`** untuk melihat hasil pick di jurnal.

### Sebelum memakai uang riil

Bawaannya semua mode **paper saja**: pick dicatat dan dinilai, tapi bukan untuk dibeli. Di [uji historis](#uji-historis), aturan
sistem ini belum terbukti untung. Sebuah mode baru terbuka kalau jurnalmu punya 30 trade selesai dengan rata-rata R di atas 0.
Ini alat bantu analisis, bukan nasihat investasi.

### Mengambil versi terbaru

```
git pull
```

Pengaturan dan catatanmu (`trader/config.json`, `trader/limits.json`, dan isi folder `data/`) tidak tertimpa dan tidak ikut
ter-commit.

### Kalau ada masalah

| Yang muncul | Yang perlu dilakukan |
|---|---|
| `ModuleNotFoundError: No module named 'yfinance'` | Ulangi langkah 2 |
| `[config] config.json belum ada` | Ulangi langkah 3. Sementara itu script memakai angka contoh |
| `BATAS KENA` padahal baru memasang | `start_capital_idr` belum disesuaikan. Betulkan, lalu hapus `data/limits_state.json`. Lakukan ini hanya saat baru memasang, bukan saat rugi |
| `/weekly` tidak dikenali | Yang terbuka bukan folder `rakyat-kecil`. Buka folder yang berisi `trader/` dan `.claude/` |

Langkah ini sudah dicoba di Windows 11. Perintah untuk Mac dan Linux belum dicoba.

Mau mengubah kodenya? Pasang `pytest`, lalu jalankan `python -m pytest tests` sebelum commit.

## Cara kerja

1. `trader/analyze.py`: screen saham di `trader/universe.txt` (data harga & fundamental dari yfinance), filter likuiditas,
   skor teknikal & fundamental, lalu hitung plan (entry/SL/TP/lot/P&L sudah termasuk fee).
2. Claude mencari berita market & per kandidat, memberi skor sentimen, membuang yang ada red flag.
3. Pick dicatat ke `data/journal.csv`. `/evaluate` mensimulasikan hasilnya dengan candle harian.
   Harga beli = satu harga antre (`order_price`). Pick sampai 15 Des 2026 memakai aturan lama (batas atas zona).
   Order dianggap terisi hanya kalau harga turun **melewati** harga antre. Kalau cuma menyentuh, antreanmu
   belum tentu kebagian, jadi dihitung tidak terisi.

4. `trader/shadow.py` mencatat **semua** kandidat tiap run (`data/shadow.csv`), termasuk yang dibuang, lalu
   membandingkannya dengan yang dipilih di run yang sama. Ini menguji apakah seleksi dan skor berita berguna.
5. `trader/real.py` mencatat kas dan transaksi riil (`data/real_trades.csv`), supaya batas berhenti dicek dengan
   saldo asli. Contoh: `python trader/real.py kas 1500000`, `python trader/real.py beli ACES 10 376`.
6. `trader/kondisi.py` dipakai di awal `/daily`, `/weekly`, dan `/monthly`: Claude menanyakan sisa saldo RDN dan saham yang
   dipegang, mencocokkannya dengan catatan, lalu memasukkannya ke analisis (posisi vs SL/TP dan batas waktu, jarak ke batas
   berhenti, dan lot yang cukup dengan kas riil). Skor dan jurnal tidak ikut berubah, supaya sistemnya tetap bisa diuji.

Detail aturan ada di `trader/WORKFLOW.md`.

## Uji historis

Daftar semua pengujian dan cara mengulangnya langkah demi langkah ada di [PENGUJIAN.md](PENGUJIAN.md). Di bawah ini rincian hasilnya.

### Harga antre, SL, TP, dan lama pegang

`python trader/backtest_plan.py [--modes weekly daily] [--years 3] [--top 10]` (sekitar 1 menit) menguji 288
kombinasi aturan per mode dengan candle per jam: ambil 10 saham dengan skor teknikal tertinggi, lalu simulasikan
order-nya. Hasil Des 2023 – Des 2026, sesudah fee:

- **Tidak ada kombinasi yang untung**, baik di 2 tahun pertama maupun di tahun terakhir.
- Aturan sekarang: weekly rata-rata −0,14R per trade, daily −0,22R per trade. Daily tetap rugi walau tanpa fee.
- TP1 jarang kena: 6% trade weekly dan 2% trade daily. Sebagian besar trade berakhir karena waktu habis.
- Skor teknikal tidak memprediksi hasil: saham berskor tinggi tidak lebih baik dari saham berskor rendah.
- Candle harian menyesatkan untuk TP dekat. TP 0,5 ATR di mode daily terlihat untung dengan candle harian,
  tapi rugi dengan candle per jam, karena harga tertingginya sering terjadi sebelum order terisi.

### Mode monthly

`python trader/backtest_monthly.py` (sekitar 15 detik) memakai data 2017 – 2026. Syarat lolosnya ditulis di file itu
sebelum hasilnya dilihat.

- Aturan sekarang (skor teknikal + antre/SL/TP): rata-rata −0,06R per trade, dan −0,16R sejak 2023. Tidak terbukti untung.
- Saham yang kuat 12 bulan terakhir: +1,3% per bulan di atas rata-rata saham (t 2,1), belum mencapai syarat t 2,4.
  Kalau hanya memakai 45 saham paling likuid saat itu, keunggulannya jauh mengecil (t 1,1). Pernah turun 53%.
- Saham yang tenang: gagal. Dividen tinggi: tidak lebih baik sampai 2022, dan hilang di 45 saham terlikuid.
- Daftar sahamnya daftar sekarang, jadi hasil sebenarnya kemungkinan lebih jelek.

### Dividen

`python trader/backtest_dividend.py [--detail BBRI]` menguji 919 dividen, 2016 – 2026.

- Beli 5 hari sebelum cum-date lalu jual di cum-date: tidak untung (−0,29% sesudah fee).
- Di ex-date harga turun sekitar 66% dari dividennya, lalu lanjut turun sampai 76% besoknya.
- Menahan 10 hari melewati ex-date tidak terbukti lebih baik daripada menjual di cum-date (t 0,8).

### Yang belum bisa diuji

Yang diuji hanya sinyal teknikal, harga, dan dividen. Skor fundamental, berita, dan penilaian Claude tidak punya data historis,
jadi nilainya hanya bisa diukur lewat jurnal.

### Aturan buang: resistance dan arah IHSG

`python trader/backtest_aturan.py [--mode daily]` (sekitar 30 detik) membandingkan saham yang lolos sebuah aturan dengan yang dibuang.
Hasil weekly Des 2023 – Des 2026: membuang saham yang TP1-nya di atas harga tertinggi 60 hari hampir tidak berpengaruh
(+0,04R, t 0,5). Hanya masuk saat IHSG di atas MA20 dan MA50 sedikit lebih baik (+0,08R, t 1,0), tapi belum meyakinkan dan tetap rugi.
Membuang saham yang SL-nya lebih dari 8% di bawah harga antre gagal: yang lolos malah lebih jelek.

### Sinyal volume

`python trader/backtest_volume.py [--years 3] [--per-year]` membandingkan sinyal volume lama
(1 hari vs 20 hari) dan baru (5 hari vs 50 hari sebelumnya) terhadap return 5 dan 20 hari bursa
berikutnya, setelah fee dan dibanding rata-rata semua saham. Hasil Des 2023 – Des 2026: ukuran baru
sedikit lebih baik secara rata-rata, tapi belum signifikan secara statistik, berubah-ubah tergantung
minggu mulai sampel, dan kalah di 2026. Untuk horizon 5 hari keduanya hampir tidak memprediksi apa pun.
Backtest bisa membuang ide jelek, tapi tidak membuktikan ide bagus.

## Model Claude mana yang dipakai?

Sonnet 5.6 effort low sudah cukup untuk workflow ini. Di ujian ketelitian, skornya seri dengan Opus 5.6 extra, dan satu kali
`/weekly` memakan sekitar sepertiga biayanya. Tabel lengkap, token per perintah, dan batasannya ada di [benchmark/](benchmark/README.md).

## Atur sesuai profil kamu: `trader/config.json`

- `capital_idr`: modal (contoh Rp 10 juta)
- `risk_per_trade_pct`: maksimal rugi per trade (contoh 1% modal)
- `max_position_pct`: maksimal porsi modal per saham (contoh 30%)
- `fees`: fee broker kamu (contoh beli 0,15%, jual 0,25%)
- `modes.*`: jarak SL/TP dalam kelipatan ATR, bobot teknikal vs fundamental
- `trader/universe.txt`: daftar saham yang di-screen
- `trader/limits.json`: batas berhenti uang riil, dicek dengan `python trader/limits.py`.
  Tetapkan sebelum mulai trading dan jangan dilonggarkan saat sedang rugi. Mode di
  `paper_until_proven` hanya boleh paper trading sampai jurnalnya terbukti untung (contoh: ketiga mode).

## Keterbatasan MVP

- Data yfinance gratis: tertunda, kadang tidak lengkap, dan tidak ada foreign flow / broker summary.
- Evaluasi memakai candle harian, jadi urutan intraday tidak diketahui. Kalau SL & TP kena di hari yang sama,
  dihitung rugi (konservatif). Exit hanya di TP1.
- Pick yang dibuat saat bursa buka dihitung dari harga 5 menit sesudah analisis. Yahoo hanya menyimpannya sekitar 60 hari,
  jadi jalankan `/evaluate` sebelum itu. Harga hari ini baru dihitung sesudah 16:30 WIB.
- Berita bergantung pada hasil web search; sering tidak ada berita spesifik emiten.
- Analisis otomatis, bukan nasihat investasi.

## Lisensi

[MIT](LICENSE): bebas dipakai, diubah, dan dibagikan ulang, asal file lisensi tetap disertakan.
Tanpa jaminan apa pun; risiko trading sepenuhnya ada di pemakai.
