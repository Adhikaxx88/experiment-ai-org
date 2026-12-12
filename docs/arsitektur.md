# Arsitektur Nusa

PDF *Skenario Gabung Repo Model Routing dengan LangChain Ecosystem.pdf* menetapkan empat container runtime dan satu job migrasi database sekali jalan saat setup. Docker Compose menyediakan susunan tersebut dan menambah job sekali jalan `project-repos-init`.

## Service yang berjalan

| Service | Stack | Port localhost | Tanggung jawab saat ini |
| --- | --- | --- | --- |
| `frontend` | React, TypeScript, Vite, Tailwind | `1729` | Menampilkan workspace, run Preview, dan status backend. Proxy Vite meneruskan `/api/*` ke `agent`. |
| `agent` | Python 3.12, FastAPI, Uvicorn, SQLAlchemy, psycopg | `4675` | Menjawab `/health`, mengecek tabel `runs` lewat `/ready`, dan menyediakan Swagger di `/docs`. |
| `litellm` | LiteLLM Proxy | `1234` | Terhubung ke Postgres dan menyediakan UI admin. Daftar model masih kosong. |
| `postgres` | `pgvector/pgvector:pg16` | `1029` | PostgreSQL 16.15 Debian menyimpan `litellm` dan `nusa` pada volume `nusa_postgres_pgvector_data`. Ekstensi `vector` 0.8.6 aktif hanya di `nusa`. |

`project-repos-init` membuat root checkout pada volume `product_repos` jika diperlukan dan menyiapkan hak milik agar agent bisa menulis di sana. Root dapat diatur melalui `NUSA_PROJECT_REPO_ROOT`. [Compose](../compose.yaml)

`migrate` menjalankan bagian migrasi dari Step 1. Job ini menyiapkan database `nusa`, menerapkan migrasi, lalu keluar dengan status `Exited (0)` jika berhasil.

Pada 26 November 2026, Compose beralih ke volume hasil restore setelah hitungan baris dan revisi `0002` terverifikasi. Job migrasi kemudian menerapkan revisi `0003` dan `0004` pada volume baru. Volume Alpine `nusa_postgres_data` disimpan di revisi `0002`. Tabel KB masih direncanakan. [Catatan restore](database.md#uji-restore-pgvector)

```mermaid
flowchart LR
    Browser[Browser user] -->|1729| Frontend[frontend]
    Frontend -->|/api ke agent:8000| Agent[agent]
    Gateway[litellm] -->|postgres:5432| Database[postgres]
    Agent -->|Database nusa| Database
    Migrate[migrate] -->|Upgrade schema nusa| Database
    Init[project-repos-init] -->|Siapkan product_repos| Agent
```

Saat startup, Compose menunggu Postgres siap sebelum menjalankan `litellm` dan `migrate`. Agent mulai setelah gateway sehat serta job migrasi dan inisialisasi repo sukses. Frontend mulai setelah readiness agent lolos.

## Source dan dependency

| Bagian | File atau folder |
| --- | --- |
| Konfigurasi service, port, volume, dan health check | [compose.yaml](../compose.yaml) |
| Source UI yang dimount ke Vite | [frontend/src/](../frontend/src/) dan [frontend/index.html](../frontend/index.html) |
| Aturan proxy frontend | [frontend/vite.config.ts](../frontend/vite.config.ts) |
| Source API yang dimount ke Uvicorn | [backend/agent.py](../backend/agent.py) |
| Model database dan revisi Alembic | [backend/models.py](../backend/models.py) dan [migration/versions/](../migration/versions/) |
| Build backend dan dependency Python | [Dockerfile](../Dockerfile), [pyproject.toml](../pyproject.toml), dan [uv.lock](../uv.lock) |
| Build frontend dan dependency JavaScript | [frontend/Dockerfile](../frontend/Dockerfile), [frontend/package.json](../frontend/package.json), dan [frontend/package-lock.json](../frontend/package-lock.json) |

Bind mount memberi akses baca ke source lokal dari container. Vite memuat ulang perubahan UI dan Uvicorn memuat ulang perubahan Python. Volume Postgres menyimpan data melintasi restart container. Lihat [panduan menjalankan stack](../README.md).

## Topologi target PDF

PDF mempertahankan empat container runtime saat fitur KB ditambahkan. Job migrasi tetap berjalan sekali saat setup. LangSmith adalah layanan cloud untuk tracing. CLI dihapus dari desain antarmuka user. Perintah Docker dan migrasi di docs dipakai untuk operasional stack lokal.

| Container | Peran dalam desain PDF |
| --- | --- |
| `litellm` | Gateway untuk alias `small`, `medium`, `large`, dan alias model embedding lewat API provider. LiteLLM mencatat spend dan menegakkan budget cap. |
| `postgres` | Menyimpan data gateway, checkpoint LangGraph, dan knowledge base (KB) per project. Infrastruktur pgvector Step 13 sudah tersedia. Penyimpanan checkpoint dan tabel KB masih direncanakan. |
| `agent` | Menyediakan API aplikasi. Orchestrator, subagent dengan evaluator masing-masing, scheduler, quality loop, merge queue, serta ingest dan pencarian KB berjalan di container ini. |
| `frontend` | Antarmuka web untuk mengirim task, memakai **Stop run**, mengelola KB, dan membaca hasil serta biaya run melalui API di `agent`. **Stop run** saat ini hanya bekerja di Preview. |

Runtime agent, API aplikasi di luar health dan readiness, checkpoint LangGraph, dan KB masih belum dibuat. Tracing LangSmith masih dinonaktifkan di Compose. PDF membagi pekerjaan menjadi step inti dan tahap lanjut. Lihat [roadmap dan status tiap step](archive/roadmap-14-step.md).
