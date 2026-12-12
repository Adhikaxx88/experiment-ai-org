# Arsitektur Nusa

Slide 01–02 · [Detail komponen](system-design.md) · [Deployment aktual](deployment.md)

## Batas saat ini

Compose root menjalankan frontend Vite, agent FastAPI, LiteLLM dan PostgreSQL. Dua job awal menyiapkan migrasi dan volume Git. UI Preview menyimulasikan run. Backend hanya mendaftarkan health dan readiness sebagai route aplikasi. Kode worker dan Codex HTTP Bridge terpisah dari alur aplikasi tersebut.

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

**Gap T01–T11.** Stack lokal masih mempublikasikan DB serta LiteLLM di loopback. Empat service Go, pembatasan jaringan target, worker persisten dan integrasi UI live memerlukan implementasi serta pengujian. Tidak ada klaim isolasi produksi pada T00.
