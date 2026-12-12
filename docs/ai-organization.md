# AI Organization

Slide 12–17 · **Target T11–T16** · [Kebijakan dan izin](ai-governance.md)

## Perencanaan dan koordinasi

Orchestrator memvalidasi goal, batas, input dan scope. Ambil konteks KB yang diizinkan atau minta klarifikasi. Satu agent cukup untuk pekerjaan sederhana. Planner memilih beberapa agent untuk bagian independen. Tiap brief memberi objective, Done When, input, output, workspace, risiko, dependensi dan tool yang diizinkan.

```mermaid
flowchart TD
    subgraph Tasks["Task DAG · kapan task boleh berjalan"]
        A["A Cek stok"] --> C["C Pilih pemasok"]
        B["B Ambil penawaran"] --> C
        C --> D["D Siapkan pesanan"]
    end
    subgraph Agents["Agent Graph · siapa boleh berkomunikasi"]
        O["Orchestrator"] <--> I["Inventori"]
        O <--> P["Pengadaan"]
        O <--> F["Keuangan"]
    end
```

A dan B bisa berjalan paralel. C menunggu keduanya. Izin bertukar pesan tidak otomatis mengikuti edge dependensi. Mulai dengan topologi bintang. Tree, chain dan mesh memerlukan kebutuhan yang jelas. Pesan memuat ID, run, task, pengirim, penerima, tipe, artifact_ref, kelas data dan expiry. Broker memvalidasi edge dan scope. Inbox, outbox, ACK dan deduplikasi mencegah pengulangan task saat pesan dikirim ulang.

| Tahap | Keputusan dan bukti |
| --- | --- |
| Routing | Cocokkan kemampuan, kebijakan data, kuota dan alias riil. Mulai dari satu alias Codex. Eskalasi hanya ke model yang tersedia dan diizinkan |
| Scheduling | Tolak siklus dan duplikat. Ambil lease untuk task READY sesuai batas paralel dan konflik file. Simpan DAG, attempt, hasil dan checkpoint |
| Subagent | Gunakan filesystem per task, input read-only, batas CPU, memori dan waktu. Manifest domain mengikat versi, skill, schema tool/output, policy dan verifier |
| Quality Loop | Stage artefak. Verifier independen memeriksa schema, grounding, Done When, regresi dan efek terlarang. Rubric atau review manusia melengkapi tes. Maksimal satu retry aman per tier, lalu eskalasi yang sah atau replan terbatas |
| Controlled Release | Gabungkan kandidat coding yang lulus, uji kombinasi dan pisahkan batch gagal. Serialisasi penulisan bisnis yang konflik. Broker memeriksa ulang state, izin dan idempotensi sebelum rilis |
| Hasil | Cocokkan receipt dengan pembacaan state aktual dan bukti wajib. Laporkan hasil parsial atau alasan bila ada task wajib yang terhalang |

DENY, kuota habis, veto kritis dan grader invalid menghentikan retry kualitas. Simpan hasil native. Merge ke main membutuhkan approval tersendiri.

## Recovery dan KB

Watchdog independen mengawasi heartbeat, progres, batas resource dan deadline. Hentikan child macet lewat sandbox, bekukan dispatch dan simpan bukti. Periksa receipt dan kondisi aktual, termasuk ketika timeout terjadi setelah pengiriman. Jika hasil tidak pasti, gunakan NEEDS_REVIEW. Koreksi atau refund memakai permintaan serta izin baru. Lanjut dari checkpoint hanya setelah lease, identitas, policy, approval dan kuota diperiksa lagi. Rekam penyebab, perbaikan, status akhir dan tes regresi.

KB target memverifikasi asal, versi, klasifikasi, masa berlaku dan checksum sebelum chunking. Karantina sumber meragukan. Gabungkan pencarian leksikal dengan pgvector dan model SentenceTransformers lokal berversi. Filter scope sebelum retrieval, batasi top-k dan bawa referensi sumber. Analisis run gagal tetap terpisah dari fakta terverifikasi.

**Reuse dan gap.** [Scheduler](../worker/orchestrator/scheduler.py), [worktree](../worker/executor/worktrees.py), [quality](../worker/evaluators/quality.py) dan [integrasi](../worker/release/integration.py) berasal dari fixture. Planner kalkulator, polling watchdog, KB 3 dimensi dan state aktif di memori belum memenuhi kontrak di atas.
