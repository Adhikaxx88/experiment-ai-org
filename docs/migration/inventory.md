# Inventaris T00 · 12 Desember 2026

Snapshot sebelum membuat develop dan feature/T00-consolidation. GitHub mengembalikan 21 branch. Baseline main `b5757eaab1bd985bd7d4affac8e4c3c568d26fbb` memuat 188 file, tree `8ce736f45bdf671e0a02d178cd6034bd48ba6b00`. Setiap tip dipatok dengan SHA agar perbandingan tetap bisa diulang.

Angka commit memakai GitHub Compare terhadap baseline. File dihitung dari merge base ke tip. Label isi membandingkan blob tip dengan main, sehingga dokumen yang sudah disunting di main masih dapat terlihat berbeda. Jumlah commit ahead tidak membuktikan fitur belum terintegrasi. Semua branch lama dipertahankan sampai owner memutuskan perbedaan ini.

| Branch | SHA | Ahead / behind | File | Tindakan |
| --- | --- | --- | ---: | --- |
| [build/benchmark](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/fc265955db4631dc39dceeb49dd1d7fbf5172701) | `fc265955db4631dc39dceeb49dd1d7fbf5172701` | 2 / 0 | 1 | Simpan handoff untuk review |
| [build/executor](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/2562fefa4acb9d0d246c76108f8267a33eeaae3c) | `2562fefa4acb9d0d246c76108f8267a33eeaae3c` | 2 / 0 | 1 | Simpan handoff untuk review |
| [build/foundation](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/f75ba718d3edd2642452b6af02a0e9c9f68b9bab) | `f75ba718d3edd2642452b6af02a0e9c9f68b9bab` | 3 / 0 | 4 | Bandingkan stack lama di T01 |
| [build/gateway](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/7cba0af3939f782986ce81ed51a0fe3cfb47b664) | `7cba0af3939f782986ce81ed51a0fe3cfb47b664` | 2 / 0 | 1 | Simpan handoff untuk review |
| [build/kb-frontend](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/f6534e1e5f7741818ed2af4726349b9c60bee994) | `f6534e1e5f7741818ed2af4726349b9c60bee994` | 2 / 0 | 1 | Simpan handoff untuk review |
| [build/merge-control](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/2cadea0b433232276d7cdb9d65e6445008c615a7) | `2cadea0b433232276d7cdb9d65e6445008c615a7` | 2 / 0 | 1 | Simpan handoff untuk review |
| [build/orchestrator](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/6d3e0bbbae1a35403e9268a6cb572243512498af) | `6d3e0bbbae1a35403e9268a6cb572243512498af` | 2 / 0 | 1 | Simpan handoff untuk review |
| [build/reviewer](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/24d3003a46458f86451b4a682f545103c4f89ec2) | `24d3003a46458f86451b4a682f545103c4f89ec2` | 25 / 0 | 4 | Pertahankan bukti review dan tes |
| [codex/docs-reference](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/ee130979a3cd490324f46c79d67c062a25d9bfb0) | `ee130979a3cd490324f46c79d67c062a25d9bfb0` | 1 / 11 | 3 | Bandingkan dengan dokumen hasil review |
| [codex/docs-structure](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/ec7a10eb2f88a68bd3339062a9f28aa3afc5764c) | `ec7a10eb2f88a68bd3339062a9f28aa3afc5764c` | 1 / 11 | 2 | Bandingkan dengan dokumen hasil review |
| [codex/pilot-codex-swebench](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/9ee8b633dcdd0ad4aa8c7fe8ec595e918e6c5684) | `9ee8b633dcdd0ad4aa8c7fe8ec595e918e6c5684` | 1 / 0 | 10 | Evaluasi gateway dan runner di T06 dan T18–T23 |
| [codex/spec-t27a-recovery](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/fdbfb74b3d232da05aec0f7de6005973c44c8abe) | `fdbfb74b3d232da05aec0f7de6005973c44c8abe` | 1 / 11 | 1 | Bandingkan dengan dokumen hasil review |
| [codex/spec-t29a-api](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/1ce4d18d2fa6e5448b1238926036b1339140cd2c) | `1ce4d18d2fa6e5448b1238926036b1339140cd2c` | 1 / 11 | 1 | Bandingkan dengan dokumen hasil review |
| [codex/spec-t33a-merge](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/babdf34da77a9e4a439db75913b73db6841ae99d) | `babdf34da77a9e4a439db75913b73db6841ae99d` | 1 / 11 | 1 | Bandingkan dengan dokumen hasil review |
| [codex/spec-t34a-watchdog](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/5f1ce92ac4394911cb328d05f706c0ba9fd5e083) | `5f1ce92ac4394911cb328d05f706c0ba9fd5e083` | 1 / 11 | 1 | Bandingkan dengan dokumen hasil review |
| [codex/spec-t36a-planner](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/985ec9ad22e1509fef1c82cbe3b7ec4327be285c) | `985ec9ad22e1509fef1c82cbe3b7ec4327be285c` | 1 / 11 | 1 | Bandingkan dengan dokumen hasil review |
| [codex/spec-t38a-backup](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/b4edfe55af1fd921bd695f8012c5b44c0a1ca474) | `b4edfe55af1fd921bd695f8012c5b44c0a1ca474` | 1 / 11 | 1 | Bandingkan dengan dokumen hasil review |
| [codex/t41-a-revision](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/e89ef8a592614c7c2c1be7841c224d3a0564726e) | `e89ef8a592614c7c2c1be7841c224d3a0564726e` | 4 / 11 | 2 | Bandingkan dengan dokumen hasil review |
| [main](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/b5757eaab1bd985bd7d4affac8e4c3c568d26fbb) | `b5757eaab1bd985bd7d4affac8e4c3c568d26fbb` | 0 / 0 | 0 | Baseline |
| [pm/docs](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/ba50befe2faf2821c8b7b610e71ed40a1a870182) | `ba50befe2faf2821c8b7b610e71ed40a1a870182` | 97 / 57 | 52 | Rekonsiliasi manual per file |
| [reviewer/t04](https://github.com/Adhikaxx88/Nusa-AI-Organization/commit/903f00d8099434773f2c5afa6aabca9d32f59086) | `903f00d8099434773f2c5afa6aabca9d32f59086` | 1 / 56 | 1 | Pertahankan bukti review dan tes |

## Perubahan per branch

### build/benchmark

Merge base `b5757eaab1bd985bd7d4affac8e4c3c568d26fbb`

- added `bench/HANDOFF.md` • belum ada di main

### build/executor

Merge base `b5757eaab1bd985bd7d4affac8e4c3c568d26fbb`

- added `executor/HANDOFF.md` • belum ada di main

### build/foundation

Merge base `b5757eaab1bd985bd7d4affac8e4c3c568d26fbb`

- added `HANDOFF.md` • belum ada di main
- added `docker-stack/docker-compose.yml` • belum ada di main
- added `docker-stack/init.sql` • belum ada di main
- added `docker-stack/litellm_config.yaml` • belum ada di main

### build/gateway

Merge base `b5757eaab1bd985bd7d4affac8e4c3c568d26fbb`

- added `gateway/HANDOFF.md` • belum ada di main

### build/kb-frontend

Merge base `b5757eaab1bd985bd7d4affac8e4c3c568d26fbb`

- added `kb/HANDOFF.md` • belum ada di main

### build/merge-control

Merge base `b5757eaab1bd985bd7d4affac8e4c3c568d26fbb`

- added `merge/HANDOFF.md` • belum ada di main

### build/orchestrator

Merge base `b5757eaab1bd985bd7d4affac8e4c3c568d26fbb`

- added `orchestrator/HANDOFF.md` • belum ada di main

### build/reviewer

Merge base `b5757eaab1bd985bd7d4affac8e4c3c568d26fbb`

- added `REVIEW.md` • belum ada di main
- added `tests/contracts/HANDOFF.md` • belum ada di main
- added `tests/contracts/run_t14.py` • belum ada di main
- added `tests/contracts/t14_contract.py` • belum ada di main

### codex/docs-reference

Merge base `0143737cd46f26bfec8bdd1b9ab6594da41a939a`

- added `docs/budget-and-control.md` • isi berbeda
- added `docs/development-guide.md` • isi berbeda
- added `docs/glosarium.md` • isi berbeda

### codex/docs-structure

Merge base `0143737cd46f26bfec8bdd1b9ab6594da41a939a`

- added `docs/api-routes.md` • isi berbeda
- added `docs/folder-structure.md` • isi berbeda

### codex/pilot-codex-swebench

Merge base `b5757eaab1bd985bd7d4affac8e4c3c568d26fbb`

- added `bench/codex_pilot/Dockerfile` • belum ada di main
- added `bench/codex_pilot/run.py` • belum ada di main
- added `bench/codex_pilot/test_run.py` • belum ada di main
- added `docker/codex-pilot/README.md` • belum ada di main
- added `docker/codex-pilot/compose.yaml` • belum ada di main
- added `docker/codex-pilot/evaluator.compose.yaml` • belum ada di main
- added `docker/codex-pilot/test_integration.py` • belum ada di main
- added `gateway/codex_pilot/Dockerfile` • belum ada di main
- added `gateway/codex_pilot/server.py` • belum ada di main
- added `gateway/codex_pilot/test_server.py` • belum ada di main

### codex/spec-t27a-recovery

Merge base `0143737cd46f26bfec8bdd1b9ab6594da41a939a`

- added `docs/specs/T27-a-recovery-spec.md` • isi berbeda

### codex/spec-t29a-api

Merge base `0143737cd46f26bfec8bdd1b9ab6594da41a939a`

- added `docs/specs/T29-a-api-contract.md` • isi berbeda

### codex/spec-t33a-merge

Merge base `0143737cd46f26bfec8bdd1b9ab6594da41a939a`

- added `docs/specs/T33-a-merge-queue-spec.md` • isi berbeda

### codex/spec-t34a-watchdog

Merge base `0143737cd46f26bfec8bdd1b9ab6594da41a939a`

- added `docs/specs/T34-a-watchdog-spec.md` • isi berbeda

### codex/spec-t36a-planner

Merge base `0143737cd46f26bfec8bdd1b9ab6594da41a939a`

- added `docs/specs/T36-a-planner-spec.md` • isi berbeda

### codex/spec-t38a-backup

Merge base `0143737cd46f26bfec8bdd1b9ab6594da41a939a`

- added `docs/specs/T38-a-backup-restore-spec.md` • isi berbeda

### codex/t41-a-revision

Merge base `0143737cd46f26bfec8bdd1b9ab6594da41a939a`

- added `kb/HANDOFF.md` • belum ada di main
- added `kb/T26-a-schema-spec.md` • isi berbeda

### pm/docs

Merge base `4e184f6d4e1759c1355532fd686c766c790fd4b4`

- modified `.gitignore` • isi berbeda
- added `AGENTS.md` • identik
- added `CHANGELOG.md` • belum ada di main
- modified `README.md` • isi berbeda
- added `docker-stack/docker-compose.yml` • belum ada di main
- added `docker-stack/init.sql` • belum ada di main
- added `docker-stack/litellm_config.yaml` • belum ada di main
- added `docs/IMPLEMENTATION.md` • belum ada di main
- added `docs/README.md` • isi berbeda
- added `docs/STRUCTURE.md` • belum ada di main
- added `docs/api-routes.md` • isi berbeda
- modified `docs/arsitektur.md` • isi berbeda
- added `docs/budget-and-control.md` • isi berbeda
- modified `docs/database.md` • isi berbeda
- added `docs/decisions.md` • belum ada di main
- added `docs/development-guide.md` • isi berbeda
- added `docs/fitur.md` • isi berbeda
- modified `docs/flow.md` • isi berbeda
- added `docs/folder-structure.md` • isi berbeda
- added `docs/glosarium.md` • isi berbeda
- modified `docs/konsep.md` • isi berbeda
- modified `docs/roadmap.md` • isi berbeda
- added `docs/tasks/README.md` • belum ada di main
- added `docs/tasks/gaps-2026-12-04.md` • belum ada di main
- added `docs/tasks/release-2026-12-04.md` • belum ada di main
- added `docs/tasks/resume.md` • belum ada di main
- added `docs/tasks/status.md` • belum ada di main
- added `pm/AUDIT-2026-12-04.md` • belum ada di main
- added `pm/CHECKPOINT-2026-12-04-b.md` • belum ada di main
- added `pm/CODEX-REVIEW-2026-12-05.md` • belum ada di main
- added `pm/DECISIONS.md` • belum ada di main
- added `pm/FORECAST.md` • belum ada di main
- added `pm/GAPS-2026-12-04.md` • belum ada di main
- added `pm/HANDOFF.md` • belum ada di main
- added `pm/RELEASE-2026-12-04.md` • belum ada di main
- added `pm/RESUME.md` • belum ada di main
- added `pm/ROADMAP.md` • belum ada di main
- added `pm/STATUS.md` • belum ada di main
- added `pm/STRUCTURE_PLAN.md` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/01-task-desktop.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/02-project-clarification.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/03-run-in-progress.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/04-run-stopped.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/05-merged-and-diff.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/06-queued-for-merge.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/07-broken-branch.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/08-retries-exhausted.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/09-reported-child-task.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/10-knowledge-base.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/11-knowledge-base-search.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/12-mobile-task-dark.png` • belum ada di main
- added `pm/ui-screenshots/preview-2026-12-02/13-mobile-history-dark.png` • belum ada di main

### reviewer/t04

Merge base `c6b6f2756248cf8d287f95b1c50f550889f57fe8`

- added `REVIEW.md` • belum ada di main

## Schema

| Revisi | Objek utama |
| --- | --- |
| 0001 | runs |
| 0002 | subtasks, subtask_dependencies, subtask_attempts |
| 0003 | projects dan metadata run |
| 0004 | merge_batches dan merge_batch_items |
| 0005 | adopsi tabel KB dan gateway, scope, window, rekening, receipt, reservasi dan audit |

Sumber [migration/versions](../../migration/versions). Ini inventaris source. Versi database aktif belum diperiksa. [Hasil verifikasi dan pemulihan](verification.md).
