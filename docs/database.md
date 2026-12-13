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

## Audit T03

[DDL 0007](../migration/versions/0007_audit.up.sql) · [Penulis Go](../services/internal/evidence/write.go) · [Pembaca](../services/internal/evidence/read.go) · [Bukti uji](testing.md#penerimaan-t03)

Setiap event v1 berisi project_id, run_id, seq per run, event_id, recorded_at, trace_id, kind dan status. Untuk aksi, task_id dan agent_id berasal dari ActionRequest persisten. action_id mengikat intent_hash, tool dan resource. Simpan policy_version mulai dari keputusan. T02 memakai action_id sebagai kunci approval. approval_hash mengikat payload dan versi policy. Event lama versi 0 tidak ikut dalam rekonstruksi v1.

| Langkah | Bukti dan aturan |
| --- | --- |
| run.created, action.requested, decision.recorded | Trigger INSERT pada outbox menulis event dengan UUID pesan di transaksi asal. Retry klaim tidak mengulang event. Lock case mengurutkan penulis. |
| approval.resolved | Perubahan HOLD menyimpan keputusan akhir. Bukti approval tidak memberi hak persetujuan. |
| execution.started | Panggil Start sebelum dispatch. Hanya aktor aktif pada run berjalan dengan ALLOW atau approval sah. Konflik memerlukan rekonsiliasi, jangan ulangi aksi. |
| receipt.recorded | Receipt mengikat satu UUID referensi adapter dengan ACK, ERROR atau UNKNOWN. Replay identik aman. |
| outcome.recorded | Outcome mengikat receipt dengan [observasi terstruktur](../services/internal/evidence/artifact.go). Read-back atau evaluator memasok ID hasil, jumlah dan nilai aktual. UNKNOWN dan EVALUATOR_ERROR tidak memberi skor. Hanya VERIFIED dapat melengkapi rantai. |

Gunakan principal dari sesi atau proses tepercaya. Pemilik case dan auditor yang tercantum di evidence_readers untuk project itu dapat membaca Snapshot dan Artifact. Penulis hanya bertindak atas aksi atas namanya. Snapshot memakai satu transaksi repeatable read, memvalidasi urutan, identitas, binding, receipt, masa simpan dan checksum. Untuk run dengan aksi, transisi COMPLETED memeriksa ulang seluruh rantai. Status verifikasi observasi berasal dari adapter atau evaluator tepercaya. T03 tidak mengeksekusi operasi atau menilai kebenaran bisnis secara mandiri.

Trigger menolak perubahan, penghapusan dan TRUNCATE pada event, receipt dan referensi. Batas kepercayaan mencakup proses API dan administrator DB. Jangan memberikan role DB tersebut atau akses filesystem kepada client. Antarmuka baca internal tidak menerbitkan route HTTP.


## T07 · Ledger kuota call-unit

Migration 0008 menambah gateway_t09.call_quota_runs, call_quota_agents, call_quota_reservations dan call_quota_events. FK scope ke case/identity, immutable limits, unique request_id, state transition guard dan audit event. Row-lock run/case dalam transaksi READ COMMITTED menserialisasi admission antaragent. Ledger USD lama tetap utuh; harga subscription tidak dipalsukan. Token nullable; dispatch indeterminate tetap dibebankan. Hanya Broker tepercaya mengakses ledger. Review Foundation dan bukti upgrade/restore wajib sebelum merge.

## T09 · IAM dan registry versioned

[Migration 0009](../migration/versions/0009_identity_access.up.sql) additive setelah 0008. Tidak mengubah kontrak v1, identitas legacy, ledger atau data historis. Readiness dan probe migrasi menuju 0009; project lama tidak didaftarkan otomatis.

| Relasi | Fungsi |
| --- | --- |
| iam_projects, iam_humans | Tenant eksplisit, membership manusia aktif, FK ke projects dan public.identities kanonik. |
| iam_agents, iam_models, iam_tools, iam_resources | Metadata dan version immutable; versi tertinggi dipakai termasuk versi retired. Model Codex-only, FK asset, capability, role dan resource data class. Tool envelope ActionRequest v1. |
| iam_keys, iam_revocations | Public key Ed25519 versioned, assertion ID revoke; tidak menyimpan private key. |
| iam_grants | Exact run, actor, agent/tool/resource version, klasifikasi, nominal, expiry dan parent satu hop. Revocation irreversible. |
| iam_credentials | SHA-256 digest handle acak, action/grant/assertion/policy binding, expiry maksimal lima menit, satu handle belum dicabut per action. Rotasi atomik. |
| iam_events | Authorization evidence append-only, trace ID, scope terverifikasi, versi, hasil dan reason code. Tidak menyimpan secret, prompt atau argumen mentah. |

Seluruh caller DB adalah service/operator tepercaya. IAM tidak menyediakan role DB kepada worker. Migrasi tidak didowngrade langsung; nonaktifkan issuer, rekonsiliasi revocation, lalu restore backup 0008 yang diverifikasi bersama versi aplikasi yang sesuai melalui koordinasi Foundation. Pendaftaran manusia/agent dan policy/credential produksi belum diaktifkan; T10 menangani dispatch.

## T10 · Admission dan read-back

Migrasi 0010 menambahkan binding operasi per versi tool, input immutable per project dan run, penanda dispatch per action, revocation approval dan state order simulasi. Transaksi admission mengunci run, memeriksa ulang grant, policy, quote dan sisa anggaran, lalu menulis marker T03 bersama reservasi bisnis dan dispatch kuota tool. Gateway memakai ledger T07 untuk model. Receipt mengikat action dan pembacaan hasil aktual. Audit serta backup perlu mencakup tabel `broker_*` dan volume evidence privat. [Operasi dan rekonsiliasi](api-contracts.md#t10--runtime-broker-privat).
