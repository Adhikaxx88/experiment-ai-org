# Kontrak API

Slide 03, 05–07, 11 · [State](database.md) · [Gateway internal](subscription-gateway.md)

## Aktual

[FastAPI](../backend/agent.py) mendaftarkan dua endpoint aplikasi. Keduanya lokal, tanpa sesi. `GET /health` mengembalikan 200 dan `{"status":"ok"}`. `GET /ready` mengembalikan hasil yang sama hanya jika DB dapat diakses dan pemeriksaan [skema](../backend/schema_readiness.py) lulus. Saat gagal, 503 memakai field `detail`. Proxy Vite membuang awalan `/api` sehingga `/api/health` diteruskan sebagai `/health`. Route T18 dan T19 historis hanya ada di fixture.

## Target T02, T04 dan T05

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
  "case_id": "case-20",
  "goal": "Pesan 20 kursi hitam",
  "domain": "customer_ops",
  "owner": "owner-a",
  "scope": {"project": "A", "stores": ["Store A"]},
  "risk": "consequential",
  "input_refs": ["quote-7"],
  "limits": {"business_usd": 900, "max_requests": 10},
  "success_criteria": ["jumlah, warna dan harga terverifikasi"],
  "evidence": ["receipt", "read_back"]
}
```

```json
{"run_id":"run-20","status":"QUEUED"}
```

Nilai owner dari client wajib dicocokkan dengan identitas sesi. Oracle benchmark tidak ada di input. Kontrak Task menyimpan ID, objective, done_when, depends_on, capability, workspace dan attempt limit. ActionRequest membawa actor, tool, resource, args dan idempotency_key.

### SSE dan error

```text
id: 17
event: run.status
data: {"run_id":"run-20","status":"WAITING_APPROVAL","approval_id":"ap-7"}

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
