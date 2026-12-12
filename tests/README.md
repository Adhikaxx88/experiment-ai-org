# Regresi offline

Dari root checkout lengkap, jalankan `python tests/baseline.py` dengan Python 3.12 dan Git. Tes fixture membaca `0d11e3b:contracts/__init__.py`. Gunakan clone dengan history. Setiap suite berjalan di proses terpisah. Exit nonzero jika ada kegagalan.

| Area | Lokasi | Kebutuhan tambahan |
| --- | --- | --- |
| Executor, KB, fixture planner | [baseline.py](baseline.py) | Git, direktori sementara yang bisa ditulis |
| API dan scheduler | [backend](../backend), [orchestrator](../orchestrator) | Environment terkunci di uv.lock |
| Control dan merge | [control](../control), [merge](../merge) | Commit lama di [catatan verifikasi](../docs/migration/verification.md) |
| Coordinator dan runtime | [AGENTS.md](../AGENTS.md) | Image probe lokal dan object store read-only |
| UI | [frontend](../frontend) | npm ci, npm test, npm run build di frontend |
| Probe integrasi | [panduan development](../docs/development-guide.md) | Project Compose terisolasi dan fake provider |

Suite offline hanya mencakup sebagian regression. Probe tetap di modul asal agar bind mount dan import lama berfungsi.
