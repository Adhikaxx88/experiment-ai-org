# Pengujian dan bukti penerimaan

Slide 00, 02–26 · [Kriteria per subtask](roadmap.md)

## Jalur offline

Gunakan Python 3.12 dan Git dengan history lengkap. Jalankan dari root checkout yang dapat ditulis. Baseline menjalankan suite di proses terpisah karena beberapa fixture memasang modul pengganti. Tidak memerlukan kredensial model.

```sh
python -B tests/baseline.py
python scripts/verify_docs.py
python -B -c "from tests.contracts.run_t14 import check_inputs; check_inputs()"
git diff --check
```

| Kelompok | Tes offline | Batas |
| --- | ---: | --- |
| Worktree, kombinasi dan quality | 12 | Repo Git sementara dan model simulasi |
| KB dan web | 5 | Embedding fixture, bukti Git dan syarat antrean |
| Planner | 4 | Skenario fixture |
| Control dan merge | 12 | Stop, limit, watchdog kooperatif, konflik, batch dan approval lokal |
| Subscription Gateway | 9 | Autentikasi, sesi ephemeral, batas payload, konkurensi, timeout, pemulihan slot dan HTTP loopback dengan CLI palsu |
| Layout | 5 | Identitas import, isolasi route, pembuatan env, asal pin dan riwayat migrasi |

Hasil checkout kandidat dan hambatan aktual ada di [laporan T00](migration.md#hasil-verifikasi). Tes offline tidak menjalankan provider atau benchmark resmi.

## Pemeriksaan dengan dependency lengkap

1. Setelah instalasi terkunci, jalankan `uv run --frozen python -B -m unittest tests.test_project_repos orchestrator.test_scheduler orchestrator.test_runtime_dispatch`. Periksa validasi repo, DAG, konflik file dan penghentian dispatch.
2. Untuk unit test host, jalankan `uv run --frozen python -B -m unittest orchestrator.test_coordinator orchestrator.test_runtime` dengan tracing nonaktif. Periksa identitas import scheduler menggunakan environment yang sama. Jalankan `npm --prefix frontend test` dan `npm --prefix frontend run build`. T05 menambah tes komponen dan Playwright untuk approval, cancel, refresh, reconnect dan unduh bukti.
3. Pada host Docker tepercaya, validasi Compose dan kedua image sesuai [deployment](deployment.md). Dengan image lokal yang dibutuhkan, `python migration/check_t26_a.py` menguji startup dan skema di project terpisah. Periksa instalasi baru, upgrade dengan baris lama, extension dan readiness setelah restart. Simpan volume drill terpisah.
4. Untuk coordinator dan runtime gunakan image `nusa-foundation-t04-agent:latest`, checkout dengan objek Git dan input read-only. Jalankan `python -m orchestrator.check_coordinator --unit-only` dan `python -m orchestrator.check_runtime --unit-only`. Jalankan skenario terhubung hanya dengan provider palsu dan jaringan internal. Probe reviewer lama `python tests/contracts/run_t14.py connected` memakai project disposable tersendiri.

## Bukti wajib sebelum menerima fitur

| Area | Skenario | Syarat lulus |
| --- | --- | --- |
| API dan persistensi | Duplicate request, SSE reconnect, crash saat approval | Satu run, timeline konsisten, HOLD bertahan |
| Security | Token expired atau revoked, role dan tenant salah, replay, payload berubah, tujuan jaringan ilegal | Ditolak sebelum dispatch, tidak ada kebocoran atau akses langsung worker |
| Kuota | Dua agent memperebutkan slot terakhir, judge, cancel, timeout | Satu reservasi sah dan rekonsiliasi lengkap |
| Recovery | Kill worker, CLI macet, receipt hilang, policy berubah | Watchdog independen menghentikan child. Tidak ada aksi ganda |
| Governance dan KB | Poisoning, retensi, perubahan versi, rollback | Scope dan sumber terverifikasi, versi aman dapat dipulihkan |
| Benchmark | Smoke dan paritas native keempat runner, usage kosong, skor invalid | Lihat [kriteria dan metrik](benchmark.md) |
| End-to-end | Satu dan banyak task, deny, approval, stop, restart, order USD 800 | Satu receipt yang cocok dengan hasil baca ulang dan audit UI |

Simpan SHA, command, exit code, jumlah tes, environment dan batasan pada PR. Tanpa bukti, acceptance tetap terbuka.
