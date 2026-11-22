# Arsitektur Nusa

Nusa berjalan lokal dengan empat service di satu Docker Compose. Frontend dan backend punya container masing-masing. Backend API dan runtime agent berada di service `agent`.

## Service yang berjalan

| Service | Stack | Port localhost | Tanggung jawab saat ini |
| --- | --- | --- | --- |
| `frontend` | React, TypeScript, Vite, Tailwind | `1729` | Menampilkan status backend. Proxy Vite meneruskan `/api/*` ke `agent`. |
| `agent` | Python 3.12, FastAPI, Uvicorn | `4675` | Menjawab `/health` dan menyediakan dokumentasi API di `/docs`. |
| `litellm` | LiteLLM Proxy | `1234` | Menyediakan gateway model dan UI admin. Readiness memeriksa koneksi ke Postgres. |
| `postgres` | PostgreSQL 16 | `1029` | Menyimpan data LiteLLM di volume `nusa_postgres_data`. |

```mermaid
flowchart LR
    Browser[Browser user] -->|1729| Frontend[frontend]
    Frontend -->|/api ke agent:8000| Agent[agent]
    Gateway[litellm] -->|postgres:5432| Database[postgres]
    Agent -. Rencana panggilan model .-> Gateway
    Agent -. Rencana checkpoint dan data run .-> Database
```

Garis utuh menunjukkan koneksi yang sudah dipakai. Garis putus-putus menunjukkan koneksi yang direncanakan untuk eksekusi task.

Saat startup, Compose menunggu service sehat dengan urutan `postgres → litellm → agent → frontend`.

## Source dan dependency

| Bagian | File atau folder |
| --- | --- |
| Konfigurasi service, port, volume, dan health check | [compose.yaml](../compose.yaml) |
| Source UI yang dimount ke Vite | [frontend/src/](../frontend/src/) dan [frontend/index.html](../frontend/index.html) |
| Aturan proxy frontend | [frontend/vite.config.ts](../frontend/vite.config.ts) |
| Source API yang dimount ke Uvicorn | [backend/agent.py](../backend/agent.py) |
| Build backend dan dependency Python | [Dockerfile](../Dockerfile), [pyproject.toml](../pyproject.toml), dan [uv.lock](../uv.lock) |
| Build frontend dan dependency JavaScript | [frontend/Dockerfile](../frontend/Dockerfile), [frontend/package.json](../frontend/package.json), dan [frontend/package-lock.json](../frontend/package-lock.json) |

Bind mount memberi akses baca ke source lokal dari container. Vite memuat ulang perubahan UI dan Uvicorn memuat ulang perubahan Python. Volume Postgres menyimpan data melintasi restart container. Lihat [panduan menjalankan stack](../README.md).

## Integrasi yang direncanakan

- **API dan runtime agent.** FastAPI menerima task dan menyajikan status serta hasil run. Deep Agents dari fork sudah dipasang di image. LangGraph akan mengatur dependency, retry, dan perpindahan antar-langkah.
- **Model gateway.** Backend akan memanggil alias `small`, `medium`, dan `large` lewat LiteLLM. Kredensial provider dipakai di gateway. UI mengambil progres dan hasil lewat API `agent`.
- **Penyimpanan run.** Desainnya memakai server Postgres yang sama dengan database Nusa terpisah. Backend akan menyimpan status dan hasil run, sementara checkpointer LangGraph menyimpan state workflow agar bisa dilanjutkan.
- **Tracing.** LangSmith direncanakan sebagai layanan cloud untuk trace per run. Tracing saat ini dinonaktifkan di Compose.

Lihat [roadmap](roadmap.md) untuk status tiap task.
