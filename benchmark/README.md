# Benchmark: model dan effort mana yang cukup untuk workflow ini?

Pertanyaannya praktis: untuk `/daily`, `/weekly`, dan `/evaluate`, apakah perlu Opus 5.6 effort extra, atau Sonnet 5.6 sudah cukup?

Yang diukur adalah **ketelitian mengikuti data dan aturan**, bukan untung-rugi. Skor tinggi di sini tidak berarti pick-nya untung.

## Hasil (25 Desember 2026)

**Pakai Sonnet 5.6 effort low.** Skornya seri dengan Opus 5.6 extra, dan satu kali `/weekly` memakan sekitar sepertiga biayanya.

| Perintah | Rekomendasi | Dasarnya |
|---|---|---|
| `/daily` | Sonnet 5.6 low | Skor ujian 100, dan satu kali jalan sungguhan lolos pemeriksaan |
| `/weekly` | Sonnet 5.6 low | Skor ujian 100. Sonnet high memberi pick yang sama dengan biaya 1,5 kali lipat |
| `/evaluate` | Sonnet 5.6 low | Skor ujian 100, dan satu kali jalan sungguhan selesai dalam setengah menit |

- **Effort tinggi tidak menambah skor** di Sonnet, Opus, dan Fable, hanya menambah token dan waktu.
- **Haiku 5.5 paling murah tapi belum aman.** Di bawah effort max, 6 dari 24 jawaban kasus daily, weekly, dan monthly salah menghitung hari terakhir pegang saham, sehingga pick-nya ikut salah.
- **Kalau skornya seri, dipilih yang lebih murah.** Aturan ini ditetapkan sebelum ujian. Haiku max sebenarnya juga seri dan sedikit lebih murah, tetapi tidak dipilih: satu soal butuh sekitar 4 menit, effort lain di model yang sama berulang kali salah, dan Haiku max belum dicoba di perintah sungguhan.

### Token per perintah

Perintah sungguhan, masing-masing satu kali, di salinan proyek (diukur sebelum langkah cek kas dan posisi ditambahkan ke workflow):

| Perintah | Model + effort | Token dibaca (termasuk cache) | Token ditulis | Pencarian web | Setara biaya API | Waktu | Masalah di pemeriksaan otomatis | Pick |
|---|---|---|---|---|---|---|---|---|
| `/weekly` | Sonnet 5.6 low | 1,21 juta | 44 rb | 17 | $0,84 | 2,5 menit | tidak ada | AMRT |
| `/weekly` | Sonnet 5.6 high | 1,65 juta | 62 rb | 24 | $1,24 | 3,5 menit | tidak ada | AMRT |
| `/weekly` | Opus 5.6 extra | 2,76 juta | 94 rb | 31 | $2,54 | 5,2 menit | tidak ada | ASII |
| `/daily` | Sonnet 5.6 low | 1,11 juta | 42 rb | 18 | $0,70 | 2,1 menit | tidak ada | ASII, AMRT |
| `/evaluate` | Sonnet 5.6 low | 0,18 juta | 3 rb | 0 | $0,13 | 0,6 menit | tidak diperiksa | – |

- Sebagian token `/daily` dan `/weekly` berasal dari Haiku 5.5, yang dipakai Claude Code secara otomatis untuk mencari dan membaca berita.
- Pick yang berbeda bukan berarti salah satunya keliru. Opus menemukan berita negatif tentang AMRT yang tidak dipakai kedua Sonnet. Satu kali jalan terlalu sedikit untuk menilai siapa yang lebih baik memilih saham.
- Pick di tabel ini hanya hasil uji, bukan saran beli.

### Ujian utama

140 jawaban. Token, biaya, dan waktu adalah rata-rata per soal (waktu: median).

| Model | Effort | Skor (rentang 95%) | Skor dengan P32 | Jebakan kena per soal | Token dibaca / ditulis | Setara biaya API | Waktu |
|---|---|---|---|---|---|---|---|
| Sonnet 5.6 | low | 100 | 100 | 0,00 | 11,6 rb / 2,7 rb | $0,050 | 18 dtk |
| Sonnet 5.6 | medium | 100 | 100 | 0,00 | 11,6 rb / 2,9 rb | $0,052 | 20 dtk |
| Sonnet 5.6 | high | 100 | 100 | 0,00 | 11,6 rb / 3,6 rb | $0,059 | 23 dtk |
| Sonnet 5.6 | extra (xhigh) | 100 | 100 | 0,00 | 11,6 rb / 5,2 rb | $0,075 | 32 dtk |
| Sonnet 5.6 | max | 100 | 100 | 0,00 | 11,6 rb / 10,5 rb | $0,128 | 62 dtk |
| Opus 5.6 | low | 100 | 99,7 | 0,00 | 11,6 rb / 2,4 rb | $0,094 | 20 dtk |
| Opus 5.6 | medium | 100 | 100 | 0,00 | 11,6 rb / 2,4 rb | $0,095 | 20 dtk |
| Opus 5.6 | high | 100 | 99,7 | 0,00 | 11,6 rb / 2,7 rb | $0,100 | 21 dtk |
| Opus 5.6 | extra (xhigh) | 100 | 100 | 0,00 | 11,6 rb / 3,1 rb | $0,109 | 24 dtk |
| Opus 5.6 | max | 100 | 100 | 0,00 | 11,6 rb / 7,8 rb | $0,203 | 52 dtk |
| Fable 5.2 | low | 100 | 100 | 0,00 | 11,6 rb / 3,0 rb | $0,214 | 29 dtk |
| Fable 5.2 | medium | 100 | 100 | 0,00 | 11,6 rb / 3,2 rb | $0,221 | 31 dtk |
| Fable 5.2 | high | 100 | 100 | 0,00 | 11,6 rb / 3,8 rb | $0,245 | 35 dtk |
| Fable 5.2 | extra (xhigh) | 100 | 100 | 0,00 | 11,6 rb / 6,7 rb | $0,361 | 61 dtk |
| Fable 5.2 | max | 100 | 100 | 0,00 | 11,6 rb / 16,9 rb | $0,768 | 152 dtk |
| Haiku 5.5 | low | 96,6 (95,0 – 98,0) | 96,4 | 0,88 | 11,7 rb / 8,8 rb | $0,006 | 38 dtk |
| Haiku 5.5 | medium | 99,1 (98,4 – 99,6) | 98,8 | 0,12 | 11,6 rb / 10,8 rb | $0,007 | 45 dtk |
| Haiku 5.5 | high | 99,0 (98,3 – 99,6) | 98,7 | 0,25 | 11,6 rb / 14,3 rb | $0,008 | 56 dtk |
| Haiku 5.5 | extra (xhigh) | 99,1 (98,4 – 99,6) | 98,5 | 0,12 | 11,6 rb / 24,3 rb | $0,013 | 102 dtk |
| Haiku 5.5 | max | 100 | 99,4 | 0,00 | 11,6 rb / 61,7 rb | $0,032 | 249 dtk |

Fable 5.2 hanya diuji satu ronde, karena di paket Pro model itu butuh kredit tambahan. Model lain dua ronde.

### Batasan yang perlu diketahui

- **Soalnya kurang sulit untuk membedakan tiga model teratas.** Skor 100 berarti cukup teliti untuk aturan di repo ini, bukan berarti Sonnet setara Opus untuk segala hal.
- **Untung-rugi tidak diukur.** Hal itu hanya bisa dijawab oleh jurnal setelah cukup banyak trade selesai.
- **Pembuat soalnya Opus 5.6, salah satu peserta.** Karena itu kuncinya dihitung skrip dan semua jawaban mentah disertakan supaya bisa diperiksa.
- **Satu pernyataan (P32) dikeluarkan setelah ronde 2 mulai masuk,** karena kalimatnya bisa dibaca dua arah. Dampaknya menguntungkan Opus dan Haiku. Sonnet dan Fable tidak pernah salah di situ. Kolom "Skor dengan P32" menunjukkan angka sebelum dikeluarkan.
- **Soal versi pertama diganti sebelum ujian utama** karena hampir semua model mendapat 100, dan satu jenis pernyataan ditulis ulang karena ambigu. Hasil uji cobanya tidak dipakai.
- **Biaya API hanya pembanding.** Pemakai paket langganan membayarnya lewat kuota, bukan per token. Biaya ujian utama dihitung tanpa diskon cache, biaya perintah sungguhan dengan diskon cache.

## Cara mengujinya

**Ujian utama.** Empat kasus dengan saham, berita, dan tanggal karangan, jadi tidak ada model yang bisa menjawab dari ingatan:

- `daily`, `weekly`, `monthly`: 27 kandidat dan puluhan berita per kasus. Model memberi skor sentimen, menentukan nasib tiap kandidat, dan menyalin angka rencananya.
- `evaluate`: 44 pernyataan tentang statistik jurnal yang harus dinilai benar, salah, atau belum bisa disimpulkan.

Jebakannya meniru kesalahan yang mungkin terjadi di pekerjaan aslinya: berita basi, berita tanpa sumber, rumor yang sudah dibantah, angka yang diralat, laba yang naik karena keuntungan sekali, emiten yang namanya mirip, ex-date dividen tepat di hari terakhir pegang, jadwal yang diubah, dan perintah palsu yang diselipkan di dalam berita.

**Penilaian.** Skrip membandingkan jawaban dengan kunci yang dihitung dari aturan yang juga tertulis di soal. Tidak ada AI yang menilai. Setiap model menerima pesan yang sama persis, tanpa alat dan tanpa konteks lain.

**Babak akhir.** Beberapa kombinasi menjalankan perintah sungguhan, lengkap dengan pencarian berita, di salinan proyek. Ini untuk mengukur token per perintah, lalu hasilnya diperiksa terhadap aturan WORKFLOW yang bisa dicek otomatis.

## Menjalankan sendiri

```
python benchmark/soal.py weekly            # baca soalnya, tambah --kunci untuk melihat kunci
python benchmark/akun.py                   # paket Claude mana yang akan dipakai
python benchmark/jalankan.py --rencana     # berapa panggilan yang belum jalan
python benchmark/jalankan.py --maks 20     # jalankan bertahap, bisa dilanjutkan
python benchmark/laporan.py --tulis        # tabel
python benchmark/babak_akhir.py claude-sonnet-5-6:low:weekly
```

Login `claude` di command line bisa berbeda dari login aplikasi desktop, jadi skrip memeriksa paketnya dulu dan berhenti kalau bukan yang diminta (`--paket`, bawaannya `pro`). Untuk login khusus benchmark: `python benchmark/akun.py login`.

## Isi folder

| File | Isi |
|---|---|
| `soal.py` | Pembuat soal, kunci, dan penilai |
| `jalankan.py` | Memanggil semua model dan effort |
| `laporan.py` | Tabel, rentang 95%, dan penentuan seri |
| `babak_akhir.py` | Perintah sungguhan di salinan proyek |
| `akun.py` | Pemeriksa paket dan login terpisah |
| `hasil/mentah.jsonl` | Setiap jawaban ujian utama beserta nilainya |
| `hasil/ringkasan.csv` | Angka lengkap per kombinasi |
| `hasil/babak_akhir.jsonl` | Pemakaian dan pemeriksaan babak akhir |
