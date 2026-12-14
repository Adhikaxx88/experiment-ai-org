# Desain komponen dan kontrak internal

Slide 01, 03–18 · **Target** · [Alur](system-flow.md) · [Kontrak HTTP](api-contracts.md)

| Komponen | Input dan interface | Proses dan output | Jika gagal |
| --- | --- | --- | --- |
| Intake web | Project, goal, file, risiko, domain, limit dan kuota | Client OpenAPI mengirim case. Monitor menggabungkan snapshot dan SSE | Pulihkan snapshot serta cursor. Pisahkan mode demo |
| API dan store | Case, sesi dan kunci idempotensi | Validasi scope dan transaksi run + outbox. Kembalikan ID run | Rollback keduanya jika transaksi gagal. Tolak penggunaan ulang kunci untuk payload berbeda |
| Dispatcher | Outbox dan lease worker | Klaim tugas, set batas konkurensi, simpan checkpoint dan attempt | Periksa receipt dan masa lease sebelum melanjutkan |
| Planner | Goal, kemampuan, batas dan konteks sah | Pilih single atau multi, buat DAG dan brief minimal | Klarifikasi input ambigu, tolak siklus dan duplikat |
| Scheduler dan router | DAG, status parent, file, tier, kuota | Kirim pekerjaan READY ke agent yang memenuhi syarat | Tahan konflik resource. Kembalikan alasan jika tidak ada model yang layak |
| Broker | ActionRequest, identitas, registry, policy dan state | Validasi operasi, putuskan izin, simpan intent dan panggil adapter | Tanpa bukti atau otorisasi yang lengkap, hentikan dispatch |
| Gateway | Job model dari Broker dengan ID stabil | Reservasi slot, jalankan CLI, parse hasil dan selesaikan ledger | Batalkan child saat timeout. Rekonsiliasi status yang belum pasti |
| Sandbox | Lease, manifest domain, input dan batas | Buat filesystem tugas. Kembalikan artefak, checksum dan log | Reap child, simpan bukti dan bersihkan secara idempoten |
| KB | Permintaan dalam scope beserta identitas | Cari top-k dan lampirkan versi sumber | Karantina dokumen tidak valid. Keluarkan data tanpa hak akses |
| Evaluator dan release | Artefak staging, rubric dan Done When | Uji mandiri lalu gabungan. Broker melakukan aksi dan verifikasi ulang hasil | Isolasi konflik. Kesalahan grader tidak menghasilkan skor sah |
| Watchdog | Heartbeat, progres, resource dan deadline | Bekukan dispatch dan rekonsiliasi checkpoint | State tidak pasti masuk NEEDS_REVIEW |
| Evidence store | Event berurutan, receipt dan artefak | Simpan referensi ber-checksum, saring data sensitif, sediakan audit | Bukti wajib hilang menghalangi status selesai |
| Benchmark | Case publik berversi dan state awal | Reset, eksekusi melalui API, evaluasi native dan ekspor hasil | Catat error terpisah dari kegagalan tugas |

## Invarian lintas komponen

Satu case bisa menghasilkan satu run yang berisi banyak task. Setiap percobaan memiliki identitas tersendiri. Retry terhadap satu tindakan memakai kunci idempotensi yang sama. Koreksi atas aksi yang sudah terjadi memerlukan permintaan baru. Trace mengikat ID run, task, actor, aksi dan versi policy. Status terminal mensyaratkan hasil aktual dan bukti wajib.

**Batas implementasi.** T02 mempertahankan [tipe fixture lama](../contracts/__init__.py) dan memakai [kontrak v1](api-contracts.md) untuk [store dan outbox](database.md). T03 menyediakan [audit internal](database.md#audit-t03) dan tracing lokal. T04 menyediakan [REST, lease dan SSE](api-contracts.md). Dispatch dan otorisasi runtime masih menunggu integrasi. Lihat [matriks migrasi](migration.md).
