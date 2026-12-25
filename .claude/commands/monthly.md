---
description: Rekomendasi saham IDX untuk posisi ~1 bulan (teknikal + fundamental + berita)
argument-hint: "[opsional: daftar ticker, misal BBCA,TLKM]"
---

Jalankan workflow rekomendasi saham dengan **MODE = monthly**.

Baca dan ikuti `trader/WORKFLOW.md` langkah demi langkah. Mulai dari langkah 0: tanyakan saldo RDN dan saham yang
dipegang user, tunggu jawabannya, baru lanjut ke analisis.

Jika user memberi argumen ticker (`$ARGUMENTS`), analisis hanya ticker tersebut:
`python trader/analyze.py --mode monthly --top 10 --tickers $ARGUMENTS`
Jika tidak ada argumen, screen seluruh `trader/universe.txt`.
