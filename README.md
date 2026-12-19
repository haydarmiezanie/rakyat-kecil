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

## Cara kerja

1. `trader/analyze.py`: screen saham di `trader/universe.txt` (data harga & fundamental dari yfinance), filter likuiditas,
   skor teknikal & fundamental, lalu hitung plan (entry/SL/TP/lot/P&L sudah termasuk fee).
2. Claude mencari berita market & per kandidat, memberi skor sentimen, membuang yang ada red flag.
3. Pick dicatat ke `data/journal.csv`. `/evaluate` mensimulasikan hasilnya dengan candle harian.
   Harga beli = satu harga antre (`order_price`). Pick sampai 15 Des 2026 memakai aturan lama (batas atas zona).

Detail aturan ada di `trader/WORKFLOW.md`.

## Uji historis

`python trader/backtest_volume.py [--years 3] [--per-year]` membandingkan sinyal volume lama
(1 hari vs 20 hari) dan baru (5 hari vs 50 hari sebelumnya) terhadap return 5 dan 20 hari bursa
berikutnya, setelah fee dan dibanding rata-rata semua saham. Hasil Des 2023 – Des 2026: ukuran baru
sedikit lebih baik secara rata-rata, tapi belum signifikan secara statistik, berubah-ubah tergantung
minggu mulai sampel, dan kalah di 2026. Untuk horizon 5 hari keduanya hampir tidak memprediksi apa pun.
Backtest bisa membuang ide jelek, tapi tidak membuktikan ide bagus.

## Mulai

1. `pip install yfinance pandas numpy` (Python 3.11).
2. Salin pengaturan contoh, lalu isi angkamu sendiri:
   ```
   cp trader/config.example.json trader/config.json
   cp trader/limits.example.json trader/limits.json
   ```
   Kedua file pribadi itu tidak ikut di-commit (lihat `.gitignore`), begitu juga isi folder `data/`.
   Kalau belum disalin, script memakai file contoh dan memberi peringatan.
3. Buka folder ini di [Claude Code](https://claude.com/claude-code) dan jalankan `/weekly`.

## Atur sesuai profil kamu: `trader/config.json`

- `capital_idr`: modal (contoh Rp 10 juta)
- `risk_per_trade_pct`: maksimal rugi per trade (contoh 1% modal)
- `max_position_pct`: maksimal porsi modal per saham (contoh 30%)
- `fees`: fee broker kamu (contoh beli 0,15%, jual 0,25%)
- `modes.*`: jarak SL/TP dalam kelipatan ATR, bobot teknikal vs fundamental
- `trader/universe.txt`: daftar saham yang di-screen
- `trader/limits.json`: batas berhenti uang riil, dicek dengan `python trader/limits.py`.
  Tetapkan sebelum mulai trading dan jangan dilonggarkan saat sedang rugi.

## Keterbatasan MVP

- Data yfinance gratis: tertunda, kadang tidak lengkap, dan tidak ada foreign flow / broker summary.
- Evaluasi memakai candle harian, jadi urutan intraday tidak diketahui. Kalau SL & TP kena di hari yang sama,
  dihitung rugi (konservatif). Exit hanya di TP1.
- Berita bergantung pada hasil web search; sering tidak ada berita spesifik emiten.
- Analisis otomatis, bukan nasihat investasi.

## Lisensi

[MIT](LICENSE): bebas dipakai, diubah, dan dibagikan ulang, asal file lisensi tetap disertakan.
Tanpa jaminan apa pun; risiko trading sepenuhnya ada di pemakai.
