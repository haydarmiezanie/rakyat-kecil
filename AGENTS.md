# rakyat-kecil: asisten analisis saham IDX

Script Python menghitung semua angka. Agen mencari berita, memberi skor sentimen, memilih, dan menjelaskan. Yang keluar:
rekomendasi berbahasa Indonesia dan jurnal yang dinilai dengan harga asli.

## Aturan yang selalu berlaku

- Jangan menghitung harga, lot, P&L, atau R/R sendiri; ambil dari output `analyze.py` atau `plan.py`.
- Untuk mengubah level entry, SL, atau TP, jalankan `plan.py`.
- Anggap berita lebih dari 7 hari basi untuk daily, dan 30 hari untuk monthly, kecuali masih relevan.
- Setiap klaim berita harus disertai sumber (link) dan tanggalnya.

Ditulis di sini, bukan hanya di `trader/WORKFLOW.md`, karena juga berlaku untuk pertanyaan di luar workflow.

## Mau apa, buka mana

| Tugas | Buka | Selesai kalau |
|---|---|---|
| Pick harian, mingguan, bulanan | [trader/WORKFLOW.md](trader/WORKFLOW.md), langkah 0 sampai 7 | Pick tercatat di jurnal |
| Evaluasi hasil pick | [.claude/commands/evaluate.md](.claude/commands/evaluate.md) | Baris `KEPUTUSAN` dilaporkan |
| Mencatat beli, jual, atau kas riil | Langkah 0 di [trader/WORKFLOW.md](trader/WORKFLOW.md) | `python trader/real.py` menampilkan posisi yang benar |
| Menguji atau mengulang uji | [PENGUJIAN.md](PENGUJIAN.md) | Hasil dan keputusannya ditulis di sana |
| Mengubah kode | Script di `trader/`, tesnya di `tests/` | `python -m pytest -q tests` lolos |
| Memilih model Claude | [benchmark/README.md](benchmark/README.md) | |
| Memasang atau menjelaskan ke orang baru | [README.md](README.md) | |
| Memakai repo ini sebagai skill | [SKILL.md](SKILL.md) | |

## Isi folder

| Folder | Isi |
|---|---|
| `trader/` | Aturan, script, dan pengaturan. Tetap sama di tiap run |
| `data/` | Hasil tiap run. Pribadi: jangan di-commit, begitu juga `trader/config.json` dan `trader/limits.json` |
| `tests/` | Tes otomatis |
| `benchmark/` | Perbandingan model Claude dan hasilnya |

## Sampai mana sebuah run

Lihat file `<tanggal>_MODE` yang sudah ada: `data/runs/` (angka), `data/berita/` (berita dan skor), `data/picks/` (pilihan),
lalu `python trader/journal.py list`. Lanjutkan dari yang belum ada.
