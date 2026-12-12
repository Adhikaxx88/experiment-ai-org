# Kontrak API

Slide 03, 05–07, 11 · [State](database.md) · [Gateway internal](subscription-gateway.md)

## Aktual

[API Go](../services/cmd/api/main.go) hanya menyediakan [endpoint kesehatan T01](configuration.md#koneksi-dan-health-check). [FastAPI](../backend/agent.py) mempertahankan probe yang sama untuk kompatibilitas. Route T18 dan T19 historis hanya ada di fixture.

## Kontrak v1 T02

[Sumber JSON Schema](../contracts/v1/contracts.schema.json) memakai Draft 2020-12. Ubah skema lebih dulu lalu jalankan `python contracts/generate.py` dengan gofmt di PATH. Commit hasil [Go](../services/internal/contracts/generated.go), [Python](../worker/contracts/generated.py), [TypeScript](../contracts/v1/generated.ts) dan salinan skema yang disematkan Go. Jangan mengedit hasil generator. Tambah versi baru bila perubahan memutus kompatibilitas.

Kelima record di [contoh lintas bahasa](../tests/t02/records.json) bersifat tertutup. Semua field wajib. Gunakan `contracts.Decode` untuk JSON mentah di Go, `worker.contracts.validate` dan [valid](../contracts/v1/validate.ts) untuk nilai JSON yang sudah diparsing. Validasi sebelum menyimpan atau memakai tipe. Batas masuk harus menolak nama field ganda sebelum parsing menghilangkannya. Tipe saja tidak memeriksa input.

ID internal memakai UUID huruf kecil. Nilai uang memakai sen USD bulat dalam rentang aman JavaScript. Argumen operasi merujuk input lewat input_refs dan memakai amount_cents nol untuk operasi tanpa nilai uang. Batasi input ke referensi publik yang sah. Evaluator membaca kunci jawaban dari sumber privat terpisah. Jangan menyalin oracle ke goal, referensi publik, prompt, DB operasional, atau outbox. Skema menolak field tambahan tetapi tidak dapat mendeteksi rahasia dalam teks bebas.

## Target T04 dan T05

API Go memakai prefix `/api/v1`, sesi lokal terautentikasi, izin sesuai project, validasi OpenAPI dan rate limit. Client TypeScript dihasilkan dari kontrak bersama. Sesuaikan aturan proxy ketika API baru mempertahankan prefix. PDF menetapkan operasi berikut. Bentuk JSON adalah contoh pemetaan, belum skema final.

| Operasi | Input | Respons dan perilaku |
| --- | --- | --- |
| `POST /runs` | Case Contract dan header `Idempotency-Key` | 202 dengan `run_id`. Simpan run dan outbox dalam satu transaksi |
| `GET /runs/{id}` | ID dalam scope sesi | Snapshot status, hasil, penggunaan dan referensi bukti |
| `GET /runs/{id}/events` | `Accept: text/event-stream` dan `Last-Event-ID` saat reconnect | Event berurutan dari penyimpanan persisten |
| Cancel | ID run dan aktor berizin | Simpan sinyal berhenti. Tunggu hasil rekonsiliasi sebelum status terminal |
| Keputusan approval | ID approval, keputusan dan bukti binding | Periksa role, expiry, actor, resource, versi policy dan hash argumen |
| CRUD dan hasil | Project, KB, policy, benchmark atau artefak sesuai izin | Validasi per objek dan minimalkan field keluaran |

T04 menetapkan path final kontrol, CRUD, bentuk cursor, mekanisme sesi dan respons error di `contracts/openapi.yaml`. Path tersebut belum tersedia untuk dipanggil.

### Contoh case simulasi

```json
{
  "schema_version": "1.0",
  "case_id": "case-20",
  "goal": "Pesan 20 kursi hitam",
  "domain": "customer_ops",
  "owner": "owner-a",
  "scope": {"project": "10000000-0000-4000-a000-000000000001", "resources": ["store-a"]},
  "risk": "consequential",
  "input_refs": ["quote-7"],
  "limits": {"business_cents": 90000, "max_requests": 10},
  "success_criteria": ["jumlah, warna dan harga terverifikasi"],
  "evidence": ["receipt", "read_back"]
}
```

```json
{"run_id":"20000000-0000-4000-a000-000000000002","status":"QUEUED"}
```

Nilai owner dari client wajib dicocokkan dengan identitas sesi. Oracle benchmark tidak ada di input. Kontrak Task menyimpan ID, objective, done_when, depends_on, capability, workspace dan attempt limit. ActionRequest membawa actor, tool, resource, args dan idempotency_key.

### SSE dan error

```text
id: 17
event: run.status
data: {"run_id":"20000000-0000-4000-a000-000000000002","status":"WAITING_APPROVAL","approval_id":"ap-7"}

```

Setelah reconnect kirim `Last-Event-ID: 17`. Dedup event menurut run dan sequence. Jika cursor tidak lagi tersedia, pulihkan snapshot dan sinkronkan ulang sesuai kontrak. Restart worker tidak boleh menghapus approval.

| HTTP | Makna dan tindakan |
| --- | --- |
| 400 | Perbaiki schema atau nilai request |
| 401 / 403 | Pulihkan sesi atau tolak aktor di luar scope |
| 409 | Periksa konflik versi atau payload idempotensi |
| 429 | Tunggu ketersediaan kuota tanpa berpindah akun |
| 503 | Tandai layanan tidak siap. Cek efek sebelum retry |

Contoh usulan error terstruktur untuk penolakan adalah `{"error":{"code":"APPROVER_DENIED","trace_id":"trace-20"}}`. Hilangkan token, konfigurasi privat dan data tenant lain.
