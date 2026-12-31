# Workflow rekomendasi saham (dipakai oleh /daily, /weekly, /monthly)

`MODE` = daily | weekly | monthly (diberikan oleh command yang memanggil file ini).
Semua path relatif terhadap root project (folder yang berisi `trader/` dan `data/`).

**Versi workflow:** v4 (sejak 2026-12-21). `journal.py add` mencatat versi ini di tiap pick.
Naikkan versi (v3, v4, ...) setiap kali aturan seleksi, skala skor, atau `config.json` berubah,
karena hasil versi lama tidak bisa dicampur dengan versi baru.
- v1: pick s/d 2026-12-17 (entry di batas atas zona, tanpa kutipan berita)
- v2: satu harga antre `order_price`, kutipan berita + link + tanggal disimpan di jurnal
  (tidak ada pick yang tercatat di versi ini)
- v3: risk per trade 2,5% (sebelumnya 5%, supaya batas berhenti 10% tidak kena hanya karena
  2 kali SL), cek kalender event di periode pegang, tanda bahaya laporan keuangan (`fin_flags`),
  skor volume dari rata-rata 5 hari vs 50 hari sebelumnya (`volume_ratio_5d`, sebelumnya volume
  1 hari vs 20 hari; candle hari ini yang belum selesai tidak dihitung)
- v4: modal di `config.json` naik. Lot dan P&L Rupiah tidak sebanding dengan versi sebelumnya;
  R masih sebanding. Aturan seleksi sama dengan v3.

Aturan pencatatan (bukan versi baru, karena semua pick lama dihitung ulang dengan
`python trader/journal.py evaluate --all`): sejak 2026-12-22 order dianggap terisi hanya kalau harga
turun **melewati** `order_price`. Kalau harga cuma menyentuh, statusnya tidak terisi.
Sejak 2026-12-23 semua kandidat juga dicatat di jurnal bayangan (`trader/shadow.py`). Aturan seleksi tidak berubah.
Sejak 2026-12-25 kas dan posisi user ditanyakan di awal (`trader/kondisi.py`). Aturan seleksi dan jurnal tidak berubah.
Sejak 2026-12-28 pick yang dibuat saat bursa buka dihitung mulai sisa hari itu (harga 5 menit sesudah analisis), dan hari itu
adalah hari antre ke-1. Hari yang belum selesai tidak dihitung, jadi jalankan `evaluate` sesudah 16:30 WIB.
Sejak 2026-12-31 berita dan skor semua kandidat disimpan di `data/berita/` sebelum memilih. Aturan seleksi dan jurnal tidak berubah.

## Aturan keras

1. **Jangan pernah menghitung angka sendiri.** Semua harga, lot, P&L, R/R berasal dari output
   `analyze.py` atau `plan.py`. Kalau mau mengubah level (entry/SL/TP), jalankan `plan.py`.
   Angka kas, posisi, dan lot riil milik user berasal dari `kondisi.py`, `real.py`, atau `limits.py`.
2. Harga wajib sesuai fraksi BEI. `plan.py` sudah membulatkannya.
3. **Satu harga antre.** Beli hanya di `order_price` (tengah zona), tidak di atasnya. Lot, R/R dan
   P&L dihitung dari harga itu dan jurnal memakai harga yang sama. `entry_low`/`entry_high` hanya
   informasi; jangan ditampilkan sebagai zona beli.
4. Setiap klaim berita wajib punya sumber (link) dan tanggal. Berita > 7 hari untuk daily
   (> 30 hari untuk monthly) dianggap basi kecuali masih relevan.
5. **"Tidak ada trade hari ini" adalah output yang sah.** Jangan memaksakan pick kalau setup jelek.
6. Ini alat bantu analisis, bukan nasihat investasi. Keputusan dan eksekusi ada di user.
7. **Batas berhenti ada di `trader/limits.json` dan dicek oleh `trader/limits.py`.** Jangan
   mengubah, melonggarkan, atau mengakali batas itu (termasuk menaikkan versi workflow supaya
   hitungan ulang). Hanya user yang boleh mengubahnya, dan jangan saat batas sedang/hampir kena.

## Langkah

### 0. Tanya kondisi user, lalu cek batas berhenti
```
python trader/kondisi.py
```
Tampilkan catatan terakhirnya dan **tanyakan ke user sebelum langkah lain**: sisa saldo RDN sekarang, dan semua
saham yang dipegang (ticker, lot, harga rata-rata). Pakai alat tanya kalau ada, dengan pilihan "Masih sama" dan
"Ada yang berubah", dan tulis angka catatannya di pertanyaan. Yang diminta uang tunai di RDN, bukan buying power
atau trading limit dari broker. Kalau user sudah menyebutkannya di pesan yang sama, jangan tanya lagi.
- Masih sama → `python trader/kondisi.py --sama`
- Berubah → `python trader/kondisi.py --kas <saldo RDN> --pegang TICKER:LOT:HARGA_RATA2 ...` (sebutkan **semua** yang
  dipegang; harga boleh dikosongkan untuk yang lotnya tetap; `--pegang` tanpa isi kalau tidak pegang saham)
- Output `BELUM DISIMPAN` → tanyakan hal yang disebut di situ (biasanya harga jual), catat, lalu ulangi. Jangan menebak.
- Output `kas beda` → tanyakan sebabnya. Modal acuan batas berhenti hanya diubah atas keputusan user.
- User tidak bisa ditanya (sesi otomatis) atau tidak mau menjawab → lanjut dengan catatan terakhir, dan tulis di output
  bahwa kas dan posisi belum dikonfirmasi beserta tanggal catatannya.

Setelah itu:
```
python trader/limits.py
```
Kalau output bilang kas belum dicatat, ingatkan bahwa saldo riil belum dicek; jangan menebak kas.
- Setiap kali user menyebut transaksi riil, catat dengan angka dari user:
  `python trader/real.py beli TICKER LOT HARGA`, `jual TICKER LOT HARGA`, `kas <sisa kas>`, atau
  `posisi TICKER LOT HARGA_RATA2` untuk saham yang sudah dipegang. Order yang belum terisi jangan dicatat.
- `python trader/real.py` menampilkan posisi, kas, dan untung/rugi.
- `KEPUTUSAN: PAPER SAJA` → tetap jalankan workflow dan catat ke jurnal, tapi beri label
  **📝 PAPER SAJA** di judul output, jangan hitung lot riil, dan jangan sarankan beli pakai uang riil.
- Mode tertentu diblokir → perlakukan mode itu sebagai paper saja dengan cara yang sama.
  Termasuk mode di `paper_until_proven` (`trader/limits.json`): paper sejak awal, sampai jurnal punya
  cukup trade selesai dengan rata-rata R di atas batas. `limits.py` yang memutuskan, bukan penilaian sendiri.

### 1. Data kuantitatif
```
python trader/analyze.py --mode MODE --top 10
```
Catat `data_as_of`. Kalau hari ini akhir pekan/libur bursa, rencana berlaku untuk hari bursa berikutnya.
File run tersimpan di `data/runs/<tanggal>_MODE.json`. Lalu bandingkan dengan kondisi user:
```
python trader/kondisi.py --run data/runs/<tanggal>_MODE.json
```
Outputnya saldo dan jarak ke batas berhenti, tiap posisi terhadap SL/TP dan batas waktunya, dan lot riil per kandidat
yang dibatasi kas (hanya kalau mode itu boleh pakai uang riil). Cara memakainya:
- Saham yang dipegang ikut dicari beritanya di langkah 3 (red flag, ex-date, event), walaupun bukan kandidat.
- Kandidat yang sudah dipegang: tulis bahwa user sudah punya, dan jangan sarankan menambah lot.
- Kondisi user **tidak** mengubah skor sentimen, pemilihan pick, atau isi jurnal. Yang berubah hanya saran untuk user.

### 2. Konteks market (web search, jalankan paralel)
- Kondisi IHSG terakhir & sentimen pasar Indonesia, net buy/sell asing
- Wall Street / bursa Asia semalam, harga komoditas yang relevan dengan kandidat
  (batu bara, nikel, emas, CPO, minyak)
- Rupiah, suku bunga BI/Fed, data/agenda makro minggu ini
Tentukan bias market: **risk-on / netral / risk-off**.

### 3. Berita per kandidat (web search, jalankan paralel untuk semua kandidat)
Untuk setiap ticker, cari berita terbaru dan cek khusus:
- **Red flag (langsung buang):** suspensi, UMA, papan pemantauan khusus / FCA, gagal bayar,
  kasus hukum besar, right issue yang dilusif dalam waktu dekat
- Aksi korporasi: cum date dividen (harga turun di ex-date), stock split, buyback, RUPS
- Laporan keuangan terbaru vs ekspektasi, kontrak/proyek baru, rekomendasi analis
- **Kalender event di periode pegang** (dari hari ini sampai `entry_valid_days` + `horizon_days`
  hari bursa ke depan): ex-date dividen, RUPS, rilis laporan keuangan, stock split, right issue,
  plus agenda makro besar (RDG BI, FOMC). Harga bisa gap melewati SL saat event, jadi SL bukan
  jaminan. Kalau tanggalnya tidak bisa dipastikan, tulis "belum pasti", jangan ditebak.
Beri skor sentimen **-2 sampai +2** dan satu kalimat alasan untuk **semua** kandidat, termasuk yang akan
dibuang. Tetapkan skornya dari berita, sebelum memutuskan dipilih atau dibuang.

Untuk berita yang paling menentukan skor, salin **satu kalimat persis** dari sumbernya (bukan
parafrase), beserta link dan tanggal terbitnya. Kalimat itu disimpan di jurnal sebagai bukti.
Kalau kalimatnya tidak bisa ditemukan persis di sumber, berita itu jangan dipakai untuk skor.
Kandidat tanpa berita relevan diberi skor 0 dan kolom kutipan dikosongkan.

**Sebelum memilih**, simpan hasil langkah 2 dan 3 ke `data/berita/<tanggal>_MODE.md` (buat foldernya kalau belum ada).
Isinya semua kandidat, ditambah saham yang dipegang user (tanpa skor kalau bukan kandidat):
```
# Berita <tanggal> MODE
Bias market: risk-on | netral | risk-off
- <poin konteks> [sumber](link), <tanggal>

## TICKER: +1
<alasan satu kalimat; tulis red flag dan event di periode pegang beserta tanggalnya>
> <kalimat persis dari sumber> [sumber](link), <tanggal>
```
Langkah 4 memakai skor dari file ini. Kalau sesi terputus, lanjutkan dari sini, jangan mencari ulang dari awal.

### 4. Seleksi
- `final_score = quant_score + 5 × sentiment`
- Buang kandidat dengan red flag, sentimen ≤ -1, atau `plan.rr_ok == false`.
- Buang kandidat yang punya event emiten (ex-date dividen, rilis laporan keuangan, RUPS dengan
  agenda besar) di periode pegang, **kecuali** event itu justru alasan pick. Kalau tetap dipilih,
  tulis event dan risiko gap-nya di output. Ex-date dividen: kalau dividen per saham ≥ jarak
  `order_price` ke `stop_loss`, buang (penurunan harga di ex-date bisa langsung menyentuh SL).
- **Tanda bahaya laporan keuangan** (`fin_flags` di run file, dari laporan tahunan terakhir;
  lihat `fin_summary.tahun_laporan`): piutang atau persediaan tumbuh jauh lebih cepat dari
  penjualan, laba bersih > free cash flow bertahun-tahun, utang naik sambil buyback.
  - **Monthly:** buang kandidat yang punya tanda bahaya, kecuali berita/laporan terbaru
    menjelaskannya (sebut penjelasan dan sumbernya).
  - **Daily/weekly:** hanya info; tulis di output, tidak membuang kandidat.
  - Bank/keuangan tidak dicek (`fin_summary.dicek = false`); jangan dianggap lolos atau gagal.
  Tanda bahaya tidak menambah atau mengurangi skor.
- Jumlah pick: daily maks 3, weekly maks 5, monthly maks 5.
  Market risk-off → maks 1–2 pick atau tidak ada sama sekali.
- Kalau level dari script jelas tidak masuk akal (misal TP tepat di bawah resistance kuat
  `resistance_60d`, atau SL di atas support penting `support_10d`), sesuaikan lewat
  `plan.py` lalu pakai output-nya:
  ```
  python trader/plan.py --mode MODE --close <close> --atr <atr14> --sl <x> --tp1 <y>
  ```
- Untuk memakai harga antre lain, isi `--entry-low` dan `--entry-high` dengan harga yang sama.
- Lot riil diambil dari output `kondisi.py --run`, yang sudah dibatasi kas dan posisi user. Kalau level pick diubah,
  hitung dengan `plan.py --reserved <nilai posisi 1> ...`. Jurnal tetap mencatat versi modal penuh sebagai sinyal.

### 5. Catat ke jurnal
Tulis `data/picks/<tanggal>_MODE.json`:
```json
{"picks": [{"ticker": "XXXX", "sentiment": 1, "note": "alasan singkat",
            "news_quote": "satu kalimat persis dari sumber", "news_url": "https://...",
            "news_date": "YYYY-MM-DD", "plan": null}],
 "considered": [{"ticker": "YYYY", "sentiment": -1, "reason": "alasan dibuang"}]}
```
`considered` berisi semua kandidat lain dari run itu. Kalau tidak ada pick, tulis `"picks": []` dan tetap isi
`considered`. (`plan` diisi output `plan.py` hanya jika level diubah; selain itu `null`.)
Lalu jalankan:
```
python trader/journal.py add --run data/runs/<tanggal>_MODE.json --picks data/picks/<tanggal>_MODE.json
python trader/shadow.py
```
`shadow.py` mencatat semua kandidat ke jurnal bayangan dan memperingatkan kalau ada yang belum diberi skor
sentimen. Lengkapi sebelum menjalankannya, karena run yang sudah tercatat tidak diubah lagi. Isi jurnal
bayangan bukan sinyal beli; jangan ditampilkan sebagai pick.

### 6. Panduan waktu (sesi BEI; cek ulang kalau BEI mengubah jadwal)
- Pre-opening 08:45–09:00. Sesi I: 09:00–12:00 (Jumat 09:00–11:30).
- Sesi II: 13:30–15:50 (Jumat 14:00–15:50). Pre-closing 15:50–16:00.
- **Daily:** hindari 15 menit pertama. Pasang antrean beli di `order_price` sekitar 09:15–10:30;
  batalkan jika belum terisi. Jika TP belum kena, keluar sebelum pre-closing (15:45) atau ikuti SL.
- **Semua mode:** jika harga naik meninggalkan `order_price`, **jangan dikejar** dan jangan naikkan
  harga antre. Tidak terisi adalah hasil yang sah.
- **Weekly:** antre di `order_price` selama `entry_valid_days` hari bursa, tahan sampai TP/SL atau
  maksimal `horizon_days` hari bursa (hari terisi dihitung hari ke-1).
- **Monthly:** antre di `order_price` selama `entry_valid_days` hari bursa, evaluasi mingguan,
  maksimal `horizon_days` hari bursa.

### 7. Format output (Bahasa Indonesia)

```
📅 {MODE} PICKS — {hari, tanggal rencana} (data per {data_as_of})

💼 KONDISI KAMU (dikonfirmasi {tanggal}, atau "⚠️ belum dikonfirmasi, catatan {tanggal}")
   Kas Rp {kas} + saham Rp {nilai} = Rp {total} | jarak ke batas berhenti Rp {jarak} | kalau semua SL kena Rp {jarak_sl}
   {TICKER} {lot} lot @ {harga rata-rata}: {untung/rugi} | SL {sl} | TP1 {tp1} | {status hari pegang}
      → {tahan sesuai rencana, atau keluar sesuai rencana + alasannya} | {berita/event penting + sumber, atau "tidak ditemukan"}

🌐 MARKET: {bias} — IHSG {close} ({change_1d}%), tren {ihsg_trend}. {2–3 poin konteks + sumber}

#1 {TICKER} — {nama} | Skor {final} (Tek {tech} · Fund {fund} · Sentimen {+/-})
   Teknikal  : {2–3 alasan dari tech_reasons}
   Fundamental: {2–3 poin dari fund_reasons} | Lap. keuangan {tahun}: {fin_flags, atau "tanpa tanda bahaya", atau "tidak dicek (bank)"}
   Berita    : {1–2 kalimat} [sumber](link), {tanggal berita}
   📍 Plan   : Antre beli di {order_price} (jangan di atas itu) | TP1 {tp1} ({tp1_pct}%) | TP2 {tp2} | SL {stop_loss} ({sl_pct}%)
   ⏰ Waktu  : {panduan waktu sesuai mode}
   💰 {lots} lot (≈ Rp {position_value}): TP1 +Rp {pnl_tp1} | TP2 +Rp {pnl_tp2} | SL −Rp {pnl_sl}
      R/R {risk_reward_tp1} · BEP {breakeven_price} · sudah termasuk fee
   👤 Buat kamu: {maks lot riil dari kondisi.py, atau "PAPER SAJA", atau "sudah dipegang {lot} lot, jangan ditambah"}
   📆 Event  : {event di periode pegang + tanggal, atau "tidak ditemukan"}
   ⚠️ Risiko : {risiko utama}

❌ Dipertimbangkan tapi dibuang: {ticker: alasan singkat, ...}

📒 Tercatat di jurnal. Jalankan /evaluate setelah horizon selesai untuk cek hasilnya.
⚠️ Analisis otomatis, bukan nasihat investasi. Keputusan & risiko ada di kamu.
```

Format angka Rupiah dengan titik ribuan (Rp 1.250.000).
