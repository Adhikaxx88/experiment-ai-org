# Database dan state persisten

Slide 03–04, 08, 16–17 · [Source migrasi](../migration/versions/) · [Startup](deployment.md)

## Fondasi yang dipertahankan dari 0005

Postgres memisahkan database `nusa` dari `litellm`. Diagram pertama menunjukkan relasi aplikasi di `nusa.public`. Kolom dipilih untuk memperlihatkan identitas dan referensi.

```mermaid
erDiagram
    projects o|--o{ runs : project_id
    runs o|--o{ runs : parent_run_id
    runs ||--o{ subtasks : run_id
    subtasks o|--o{ runs : parent_subtask_id
    subtasks ||--o{ subtask_attempts : subtask_id
    subtasks ||--o{ subtask_dependencies : subtask_id
    subtasks ||--o{ subtask_dependencies : depends_on_subtask_id
    projects ||--o{ merge_batches : project_id
    merge_batches o|--o{ merge_batches : parent_batch_id
    merge_batches ||--o{ merge_batch_items : batch_id
    subtasks ||--o{ merge_batch_items : subtask_id
    kb_runs o|--o{ kb_chunks : project_run
    kb_runs ||--o| web_runtime_results : project_id_pair
    runs {
        uuid id PK
        uuid project_id FK
        text goal
        varchar status
        jsonb result
    }
    subtasks {
        uuid id PK
        uuid run_id FK
        jsonb brief
        varchar status
    }
    kb_chunks {
        text project PK
        uuid id PK
        uuid run_id FK
        text body
        vector embedding
    }
```

Kedua ujung dependensi harus berasal dari run yang sama. Self-reference ditolak. Planner tetap perlu mendeteksi siklus panjang. KB memakai pasangan teks project dan UUID, tanpa FK langsung ke projects. Embedding fixture berdimensi 3. T16 perlu strategi re-embedding ketika ukuran model berubah.

## Ledger pada schema gateway_t09

```mermaid
erDiagram
    public_runs ||--o| budget_run_accounts : run_id
    budget_scopes ||--o{ budget_run_accounts : scope_id
    budget_scopes ||--o{ budget_windows : scope_id
    budget_run_accounts ||--o{ budget_opening_receipts : account
    budget_windows ||--o{ budget_opening_receipts : window
    budget_run_accounts ||--o{ reservations : account
    budget_windows ||--o{ reservations : admitted
    budget_windows o|--o{ reservations : settled
    reservations ||--o| reservation_release_audit : released
    reservations ||--o| reservation_writeoff_audit : written_off
    gateway_runs ||--o{ attempts : run_id
    reservations o|--o| attempts : reservation_id
    attempts ||--o| coordinator_links : ledger_id
```

`public_runs` dan `gateway_runs` menamai `public.runs` dan `gateway_t09.runs` di diagram. Receipt pembukaan, reservasi, release dan writeoff memakai constraint serta trigger. Hal ini belum membuktikan seluruh panggilan model sudah direservasi oleh Broker.

| Riwayat | Fungsi |
| --- | --- |
| 0001 | Runs, status dan hasil |
| 0002 | Subtask, dependensi serta attempt bernomor unik per subtask |
| 0003 | Proyek, repo, parent, trace, usage, biaya dan waktu keluaran |
| 0004 | Batch integrasi, parent batch dan urutan anggota |
| 0005 | Adopsi tabel KB, hasil web dan gateway. Validasi skema lama dan perluasan ledger reservasi |

## Transisi run T02

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> RUNNING
    RUNNING --> WAITING_APPROVAL
    WAITING_APPROVAL --> RUNNING: validasi ulang lolos
    WAITING_APPROVAL --> FAILED: ditolak tanpa alternatif
    QUEUED --> STOPPING
    WAITING_APPROVAL --> STOPPING
    RUNNING --> STOPPING
    STOPPING --> CANCELLED: efek sudah diperiksa
    RUNNING --> NEEDS_REVIEW: hasil belum pasti
    STOPPING --> NEEDS_REVIEW: receipt hilang
    NEEDS_REVIEW --> RUNNING: aman dilanjutkan
    RUNNING --> COMPLETED: hasil terverifikasi
    RUNNING --> FAILED
    COMPLETED --> [*]
    CANCELLED --> [*]
    FAILED --> [*]
```

## State persisten 0006

[DDL](../migration/versions/0006_contract_state.up.sql) · [Transaksi Go](../services/internal/store/store.go) · [Pemulihan](migration.md#audit-t02)

| Relasi | Aturan |
| --- | --- |
| Projects, cases, runs | Proyek tanpa repo memakai NULL. Resolver Git menolaknya. Satu case per project dan case_id terhubung ke satu run melalui FK majemuk yang diperiksa saat commit. Run lama tetap ada tanpa case buatan. |
| Runs dan subtasks | `runs.status` tetap huruf kecil. `succeeded` berarti COMPLETED. Tiga status tambahan ialah waiting_approval, stopping dan needs_review. Store mengunci baris dan memeriksa state_version. Brief v1 dan dependensi hanya merujuk task yang sudah ada di run yang sama. |
| Action requests dan keputusan | Aktor aktif dalam project, resource dalam scope, FK ke task dan policy berversi. REQUIRE_APPROVAL menyimpan HOLD 15 menit, hash SHA-256 atas request dan versi policy, lalu WAITING_APPROVAL dalam transaksi yang sama. Ini hanya pencatatan, tanpa izin atau eksekusi bisnis. |
| Lease, receipt dan kuota | Lease memiliki generation dan expiry. Satu receipt per aksi. View run_quota_holds menghubungkan reservasi ledger lama lewat run. |
| Event, evidence dan benchmark | Hanya tabel dengan FK, sequence unik, referensi dan metadata. Audit, penulisan artefak serta runner berada di luar T02. Kunci jawaban tetap di evaluator. |

**Idempotensi.** Kunci run berlaku per project dan owner. Kunci aksi berlaku per run. Request identik mengembalikan ID yang sama, termasuk setelah koneksi putus. Perubahan payload atau versi konfigurasi dengan kunci sama menimbulkan konflik. Pembuatan run, permintaan aksi dan keputusan masing-masing menulis [outbox](../services/internal/store/outbox.go) dalam transaksi yang sama. Kegagalan membatalkan seluruh transaksi terkait.

**Pengiriman.** Klaim memakai SKIP LOCKED dan token lease 30 detik. ACK lama ditolak. Retry memakai jeda 1–256 detik. Pengiriman bisa berulang setelah lease kedaluwarsa, sehingga konsumen wajib melakukan deduplikasi berdasarkan ID pesan. Pesan hanya memuat referensi. Jangan menyimpulkan bahwa tool sudah dijalankan dari keberadaan pesan.
