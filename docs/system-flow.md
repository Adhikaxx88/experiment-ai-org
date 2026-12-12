# Dari permintaan ke hasil terverifikasi

Slide 03–16 dan 26 · **Target**. Contoh ini memakai transaksi simulasi. Tombol Run Preview belum menjalankan alur ini.

```mermaid
flowchart TD
    A["Terima case dan verifikasi identitas"] --> B["Simpan run dan outbox"]
    B --> C["Worker membuat DAG dan brief"]
    C --> D["Broker memeriksa permintaan"]
    D -->|DENY| Stop["Catat alasan dan hentikan aksi"]
    D -->|REQUIRE_APPROVAL| Hold["Simpan HOLD"]
    Hold -->|Ditolak atau kedaluwarsa| Stop
    Hold -->|Disetujui| Check["Periksa ulang izin, state dan kuota"]
    D -->|ALLOW| Check
    Check -->|Tidak valid| Stop
    Check -->|Valid| Stage["Jalankan di sandbox dan verifikasi"]
    Stage -->|Revisi aman terbatas| C
    Stage -->|Lulus| Release["Broker memeriksa ulang dan merilis"]
    Release --> Read["Cocokkan receipt dan kondisi aktual"]
    Read -->|Belum pasti| Review["Rekonsiliasi atau NEEDS_REVIEW"]
    Read -->|Terverifikasi| Done["Hasil dan bukti di UI"]
```

## Contoh persetujuan untuk 20 kursi hitam

```mermaid
sequenceDiagram
    participant UI as Pemohon dan approver
    participant API as API dan store
    participant W as Worker
    participant B as Broker
    participant T as Adapter simulasi
    UI->>API: Submit case dengan limit USD 900
    API-->>UI: 202 dan run_id
    W->>API: Klaim run dari antrean
    W->>B: Periksa stok dan penawaran
    B->>T: Operasi baca dalam scope
    T-->>B: Store A, 20 unit, USD 800
    B-->>W: Penawaran dengan bukti
    W->>B: Ajukan pesanan yang telah diverifikasi
    B->>API: Simpan HOLD dan hash payload
    API-->>UI: SSE WAITING_APPROVAL
    UI->>API: Approver sah meninjau dan menyetujui
    API->>B: Keputusan dan versi policy
    alt Payload berubah atau izin dicabut
        B-->>API: Tahan atau tolak dan catat alasan
    else Semua pemeriksaan lulus
        B->>T: Pesan satu kali dengan kunci idempoten
        T-->>B: Receipt
        B->>T: Baca ulang jumlah, warna dan harga
        T-->>B: State aktual
        B->>API: Simpan receipt dan hasil verifikasi
        API-->>UI: SSE hasil dan bukti sesuai izin
    end
```

Jika koneksi putus, UI membaca status dan melanjutkan SSE. Stop meminta pembatalan persisten. Timeout setelah dispatch memerlukan pemeriksaan receipt sebelum keputusan retry. [State dan recovery](database.md) · [Aturan otorisasi](ai-governance.md).
