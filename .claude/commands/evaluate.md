---
description: Evaluasi hasil rekomendasi di jurnal terhadap harga aktual + statistik performa
---

1. Jalankan `python trader/journal.py evaluate`, `python trader/journal.py stats`, lalu
   `python trader/limits.py` (tambahkan `--cash <kas> --pos TICKER:LOT ...` kalau user sudah
   menyebut saldo riil). Laporkan baris `KEPUTUSAN` dan, kalau status PAPER, progres syarat kembali.
2. Laporkan dalam Bahasa Indonesia:
   - Pick yang baru selesai: ticker, hasil (TP1 / SL / habis waktu / tidak terisi), P&L Rupiah, R.
   - Statistik per mode: win rate **beserta `win_rate_rentang_95_pct`** (jangan sebut win rate
     sebagai satu angka saja), rata-rata R, total P&L, jumlah tidak terisi.
   - **Win rate aktual vs `win_rate_impas_pct`.** Kalau aktual di bawah angka impas, sistem rugi
     walaupun win rate terlihat lumayan. Sebutkan juga `avg_r_saat_untung` vs `avg_r_saat_rugi`.
   - **Pembanding** (laporkan selisihnya, bukan hanya angka mentah):
     - `vs_ihsg`: apakah pick lebih baik daripada membeli IHSG di periode yang sama.
     - `baseline_skor_kuant`: apakah seleksi kita (berita + penilaian) lebih baik daripada
       sekadar mengambil skor kuant tertinggi. Kalau selisihnya ≤ 0, analisis berita belum
       memberi nilai tambah.
   - `per_sentimen` dan `per_versi_workflow`: apakah skor sentimen lebih tinggi memang lebih
     sering untung; jangan campur kesimpulan antar versi workflow.
   - Pola yang terlihat (misal: daily sering "habis waktu" → target terlalu jauh;
     banyak "tidak terisi" → harga antre terlalu rendah).
3. Usulkan perubahan `trader/config.json` **hanya jika** sudah ≥ 30 trade selesai untuk mode itu.
   Di bawah itu, sebutkan bahwa sampel belum cukup. Jangan ubah config tanpa persetujuan user.
   Kalau config atau aturan workflow diubah, naikkan "Versi workflow" di `trader/WORKFLOW.md`.
