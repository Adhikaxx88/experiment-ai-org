# Arsitektur Nusa

Slide 01–02 · [Detail komponen](system-design.md) · [Deployment aktual](deployment.md)

## Batas saat ini

Compose T01 mendefinisikan tujuh layanan dan satu job migrasi. [Topologi saat ini](../README.md#arsitektur-t01) melayani [workspace live](configuration.md#workspace-t05), Preview terpisah, pemeriksaan status dan [API Go T04](api-contracts.md). Worker memeriksa Broker, yang memeriksa gateway dan runner. API memeriksa skema PostgreSQL. FastAPI, fixture LiteLLM dan Codex HTTP Bridge tetap terpisah.

## Target tujuh container

```mermaid
flowchart TD
    User["Pengguna"] --> Web["1 Web"]
    Web -->|REST dan SSE| API["2 API"]
    Job["Benchmark job"] -->|Case publik| API
    API -->|Run dan outbox| PG[("7 Postgres")]
    PG -->|Lease dan state| W["3 Worker"]
    W -->|Permintaan bertipe| B["4 Broker"]
    B -->|Policy dan receipt| PG
    B -->|Job model| G["5 Gateway"]
    B -->|Tool yang diizinkan| S["6 Sandbox Runner"]
    G --> CLI["CLI resmi"]
    S --> Isolated["Workspace per task"]
    API -->|Baca sesuai scope| A[("Volume bukti privat")]
    B -->|Simpan hasil| A
    A -->|Snapshot terbatas| V["Grader independen"]
```

| Container | Teknologi dan tanggung jawab | Batas |
| --- | --- | --- |
| Web | React, TypeScript, Tailwind. Submit, DAG, persetujuan, hasil | Browser tidak menerima secret model atau akses DB |
| API | Go. Auth, validasi case, state, sesi dan SSE | Hanya API serta web boleh dipublikasikan ke loopback |
| Worker | Python, LangGraph dan Deep Agents. Rencana, scheduling, evaluasi | Tidak ada kredensial provider, socket Docker host atau jalur bisnis langsung |
| Runtime Broker | Go. Otorisasi tiap operasi, approval, audit | Satu jalur tindakan termasuk model, KB, tool dan data keluar |
| Subscription Gateway | Go. HTTP internal ke sesi CLI, kuota dan pembatalan | Login tetap di profil privat. Alternatif enam container dan satu gateway host yang diizinkan |
| Sandbox Runner | Go. Lease, alokasi workspace dan penghentian child | Rootless, input read-only, akses jaringan terbatas |
| PostgreSQL | PostgreSQL dengan pgvector. Antrian persisten, KB dan bukti terstruktur | Peran dan akses dibatasi per layanan serta proyek |

**Urutan startup target.** Postgres sehat, job migrasi selesai, layanan inti siap, lalu web. Migrasi, benchmark Python dan workspace eksekusi hidup sesuai kebutuhan. Grader memiliki akses terpisah ke oracle. Artefak besar berada di volume privat. Status dan bukti kembali melalui API.

**Batas T03.** [Evidence Store](database.md#audit-t03) tersedia sebagai modul internal Go. Log JSON lokal menyambungkan probe HTTP worker, Broker, gateway dan runner. Hanya API memasang volume privat. [Store Go](../services/internal/store/) menyimpan state dan outbox. T04 mengekspos pembacaan bukti melalui sesi. Belum ada dispatcher bisnis. Worker mendapat skema publik tanpa kredensial database. Lihat [mode default dan dev](configuration.md#mode-default-dan-development) serta [bukti Docker](manual-verification.md). [T04](../services/internal/api/) menyediakan klaim lease dan heartbeat untuk klien Python tepercaya. Worker Compose tetap hanya terhubung ke Broker. Integrasi runtime melalui Broker, CLI dan UI live mengikuti task masing-masing. Diagram target di atas menunjukkan alur produk setelah integrasi.

**Kandidat T06.** Gateway Go port 1589 dihubungkan ke handler jobs, CLI resmi terpin, journal dan typed client internal. Default offline; hanya overlay yang secara eksplisit diizinkan dapat memakai profil khusus dan egress terbatas. Worker tetap tidak mempunyai direct route atau credential. Dispatch policy dan kuota T07/T10 belum terintegrasi. Lihat [gateway](subscription-gateway.md).

## Worker T25

Pada profil offline, Worker tetap hanya berada pada jaringan `dispatch`. Proxy privat membatasi akses API ke login Worker, claim dan heartbeat run. Python menyimpan generasi lease dan ID action pada volume privat. Mode procurement terbatas pada Broker membaca status PostgreSQL, memeriksa generasi dan mengeksekusi melalui policy, IAM, kuota, approval dan evidence yang sudah ada. Titik eksekusi pembelian memeriksa generasi dan status run dalam transaksi order. [Konfigurasi profil](deployment.md#t25-offline-worker) · [implementasi Broker](../services/internal/broker/offline.go) · [Worker](../worker/offline_service.py).
