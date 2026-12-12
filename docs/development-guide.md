# Panduan pengembangan

Slide 00, 25 dan 26 · [Aturan agent](../AGENTS.md) · [Area per task](roadmap.md#pembagian-tugas)

## Ambil satu task

Baca roadmap, status dan syarat fase. Tentukan satu pemilik, kontrak, file yang boleh diubah, dependensi dan bukti Done When. Bandingkan dengan [matriks reuse](migration.md). Dapatkan persetujuan owner atau PM atas rencana sebelum coding. Contoh untuk T01 setelah T00 diterima, dari clone penuh yang mempunyai remote origin.

```sh
git fetch origin
git worktree add -b feature/T01-foundation ../nusa-t01 origin/develop
cd ../nusa-t01
python scripts/init_env.py
python scripts/check_t01.py --static
python -B tests/baseline.py
python scripts/verify_docs.py
```

## Pembagian tanggung jawab

Foundation memegang migrasi, kontrak, Compose dan store bersama Backend. Backend mengelola REST, Frontend mengelola UI, Gateway mengelola adapter dan kuota bersama Broker. Governance memegang policy dan identitas. Orchestrator, Executor, Control dan Knowledge masing-masing memegang perencanaan, eksekusi, pemulihan dan KB. Benchmark dan Reviewer memeriksa grader secara independen. PM menjaga roadmap dan keputusan. Koordinasikan perubahan lintas area lebih dulu.

## Standar dan perintah

- Pertahankan dependency terkunci. Gunakan `uv sync --locked --no-dev` untuk environment Python dan `npm --prefix frontend ci` untuk frontend. Jangan mengganti revisi Git ketika akses dependency gagal.
- Gunakan tipe yang jelas pada batas modul, error terstruktur, trace yang disaring dan kunci idempoten. Untuk Go gunakan gofmt dan go test setelah module Go tersedia. Frontend memakai TypeScript dan client hasil generate setelah kontrak disepakati.
- Jalankan `python -m compileall -q backend worker`, `uv build --wheel` untuk paket FastAPI, `npm --prefix frontend test` dan `npm --prefix frontend run build` sesuai perubahan. Ikuti [matriks tes](testing.md). Perbarui dokumentasi dengan kontrak dan lokasi aktual.
- Ikuti [pemeriksaan konfigurasi](configuration.md#pemeriksaan-sebelum-startup) dan gunakan project terpisah untuk tes. Gunakan fake provider dan mock tools kecuali ada persetujuan live.

## Serah terima

Setiap agent memperbarui [checklist manual bersama](manual-verification.md) untuk skenario task-nya sebelum review. Gunakan ID yang sudah ada untuk skenario yang sama. Status PENDING MANUAL VERIFICATION mengikuti ketentuan di checklist dan tidak menggantikan approval.

Periksa `git diff --check` serta `git diff --cached --check`. Push branch fitur dan ajukan satu PR ke `develop`. Sertakan task dan owner, ringkasan, SHA, file, perubahan kontrak atau migrasi, perintah dan hasil nyata, screenshot bila perlu, batasan, rollback serta status DONE, PENDING MANUAL VERIFICATION, BLOCKED atau NEEDS DECISION. Reviewer memeriksa semua dependensi. Setelah merge dan backup terverifikasi, branch sementara yang sudah tidak diperlukan boleh dipensiunkan sesuai keputusan owner. [Rilis](deployment.md) mengikuti jalur develop ke main.
