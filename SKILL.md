---
name: rakyat-kecil
description: Use when someone asks for Indonesian stock (IDX/BEI, saham Indonesia) ideas or analysis for a day trade, a one-week swing or a one-month position, wants entry, stop loss, take profit or lot size for an IDX ticker such as BBCA or TLKM, wants to paper trade IDX stocks, or asks how earlier picks turned out. Triggers include "saham apa hari ini", "rekomendasi saham minggu ini", "analisis BBRI", "cek hasil pick", "evaluasi jurnal".
license: MIT
---

# Rakyat Kecil: asisten analisis saham IDX

Script Python menghitung semua angka (skor, harga antre, SL, TP, lot, P&L). Kamu mencari berita, memberi skor sentimen,
memilih, dan menjelaskan. Semua pick masuk jurnal, lalu dinilai dengan harga asli. Jawab user dalam Bahasa Indonesia,
kecuali mereka memakai bahasa lain.

**Sampaikan ke user di pemakaian pertama:** aturan ini belum terbukti untung. Di uji historis sesudah fee, rata-rata per trade
weekly −0,14R, daily −0,22R (Des 2023 – Des 2026), dan monthly −0,06R (2017 – 2026). Karena itu semua mode mulai dari
**paper saja**. Ini alat bantu analisis, bukan nasihat investasi. Kamu tidak pernah memasang order; user yang memutuskan dan
mengeksekusi.

## Pasang (sekali saja)

Butuh Python 3.11+, internet, dan izin menjalankan perintah di terminal.

1. Tanya user mau disimpan di folder mana (usulkan `rakyat-kecil` di folder home). Ini **folder kerja**. Jurnal dan pengaturan
   disimpan di sana, bukan di folder skill, supaya tidak hilang waktu skill diperbarui.
2. Salin seluruh folder `trader/` dari skill ini ke folder kerja, isinya jangan diubah:
   ```
   python -c "import shutil,sys; shutil.copytree(sys.argv[1]+'/trader', sys.argv[2]+'/trader', dirs_exist_ok=True)" "<folder skill>" "<folder kerja>"
   ```
3. Dengan izin user, pasang paketnya: `python -m pip install yfinance pandas numpy`
4. Di folder kerja, salin `trader/config.example.json` jadi `trader/config.json` dan `trader/limits.example.json` jadi
   `trader/limits.json`.
5. Tanya angkanya ke user, lalu isi:

   | File | Isi | Artinya |
   |---|---|---|
   | `config.json` | `capital_idr` | Modal untuk menghitung lot |
   | `config.json` | `buy_pct`, `sell_pct` | Fee broker, dalam persen |
   | `limits.json` | `start_capital_idr` | Total uang di rekening saham: saldo RDN + nilai saham. Untuk paper saja, samakan dengan `capital_idr` |

6. Cek: `python trader/limits.py` harus berakhir dengan `KEPUTUSAN: PAPER SAJA`.

Jalankan semua perintah `python trader/...` dari folder kerja. Kalau folder kerja sudah ada, langsung pakai.
**Memperbarui skill:** timpa hanya `trader/*.py` dan `trader/WORKFLOW.md`. Jangan sentuh `config.json`, `limits.json`,
`universe.txt`, dan `data/`.

## Pilih pekerjaan

| User minta | Lakukan |
|---|---|
| Pick hari ini, intraday | `trader/WORKFLOW.md` dengan MODE = `daily` |
| Pick minggu ini, swing, atau tidak menyebut jangka waktu | `trader/WORKFLOW.md` dengan MODE = `weekly` |
| Pick sekitar sebulan | `trader/WORKFLOW.md` dengan MODE = `monthly` |
| Ticker tertentu | Sama, tambahkan `--tickers BBCA,TLKM` di `analyze.py` |
| Hasil pick, statistik, evaluasi | Bagian [Evaluasi](#evaluasi) |
| Mengubah entry, SL, atau TP | `python trader/plan.py` (lihat langkah 4 di WORKFLOW.md) |
| Mencatat beli, jual, atau kas | `python trader/real.py` (lihat langkah 0 di WORKFLOW.md) |

Untuk tiga mode pick: **baca `trader/WORKFLOW.md` sampai habis, lalu ikuti langkah 0 sampai 7 berurutan.** Mulai dengan
menanyakan saldo RDN dan saham yang dipegang, dan tunggu jawabannya. Kalau user belum punya rekening saham, lewati
`kondisi.py --kas` dan lanjut sebagai paper; kas Rp 0 yang tercatat langsung mengunci batas berhenti. `/daily`, `/weekly`, `/monthly`, dan `/evaluate` di file itu berarti baris yang sesuai di tabel ini.

## Aturan yang paling sering dilanggar

- **Jangan menghitung harga, lot, P&L, atau R/R sendiri**, termasuk "kira-kira". Ambil dari output script.
- Setiap klaim berita punya link dan tanggal. Kutipan disalin persis dari sumbernya. Tidak ketemu berarti skor 0.
- Semua kandidat diberi skor sentimen **sebelum** memilih, dan yang tidak dipilih ditulis di `considered`.
- "Tidak ada trade" adalah jawaban yang sah.
- `KEPUTUSAN: PAPER SAJA` berarti tidak ada lot riil dan tidak ada saran beli dengan uang riil, walaupun user mendesak.
  Jangan mengubah `limits.json` untuk membukanya. Hanya user yang boleh, dan bukan saat batasnya sedang atau hampir kena.

## Evaluasi

Jalankan sesudah 16:30 WIB, karena hari yang belum selesai tidak dihitung. Kalau user menyebut transaksi riil, catat dulu.

```
python trader/journal.py evaluate
python trader/journal.py stats
python trader/shadow.py
python trader/real.py
python trader/limits.py
```

Laporkan:
1. Pick yang baru selesai: ticker, hasil (TP1, SL, habis waktu, atau tidak terisi), P&L, dan R.
2. Per mode: win rate **beserta** `win_rate_rentang_95_pct`, dibandingkan dengan `win_rate_impas_pct`, lalu rata-rata R, total
   P&L, dan jumlah tidak terisi. Win rate di bawah angka impas berarti rugi.
3. Pembanding: `vs_ihsg` (lebih baik dari IHSG?) dan `baseline_skor_kuant` (lebih baik dari sekadar skor tertinggi?).
4. Jurnal bayangan: `selisih_r` dan `n_run`. Di bawah 20 run, tulis bahwa hasilnya belum bisa disimpulkan.
5. Baris `KEPUTUSAN`.

Usulkan perubahan `config.json` hanya kalau mode itu sudah punya 30 trade selesai, dan ubah hanya dengan persetujuan user.
Setiap kali config atau aturan berubah, naikkan "Versi workflow" di `trader/WORKFLOW.md`.

## Kalau ada masalah

| Yang muncul | Lakukan |
|---|---|
| `No module named 'yfinance'` | Ulangi langkah 3 di Pasang |
| `[config] config.json belum ada` | Ulangi langkah 4 dan 5. Sementara itu script memakai angka contoh |
| `BATAS KENA` padahal baru dipasang | `start_capital_idr` masih angka contoh. Betulkan, lalu hapus `data/limits_state.json`. Hanya untuk pemasangan baru, bukan saat rugi |
| Data ticker kosong atau dilewati | Yahoo Finance kadang tidak lengkap. Sebutkan ke user, jangan menebak harganya |

## Batasan

- Data gratis dari Yahoo Finance: tertunda dan kadang tidak lengkap, tanpa data broker atau aliran dana asing.
- Hasil jurnal adalah simulasi. Order dianggap terisi hanya kalau harga turun melewati harga antre, dan kalau SL dan TP kena di
  hari yang sama, dihitung rugi.
- Jam komputer diasumsikan WIB.
