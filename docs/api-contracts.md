# Kontrak API

Slide 03, 05–07, 11 · [State](database.md) · [Gateway internal](subscription-gateway.md)

## Aktual

[API Go](../services/cmd/api/main.go) melayani [REST dan SSE T04](../contracts/openapi.yaml) serta [endpoint kesehatan T01](configuration.md#koneksi-dan-health-check). [FastAPI](../backend/agent.py) mempertahankan probe yang sama untuk kompatibilitas. Route T18 dan T19 historis hanya ada di fixture.

## Kontrak v1 T02

[Sumber JSON Schema](../contracts/v1/contracts.schema.json) memakai Draft 2020-12. Ubah skema lebih dulu lalu jalankan `python contracts/generate.py` dengan gofmt di PATH. Commit hasil [Go](../services/internal/contracts/generated.go), [Python](../worker/contracts/generated.py), [TypeScript](../contracts/v1/generated.ts) dan salinan skema yang disematkan Go. Jangan mengedit hasil generator. Tambah versi baru bila perubahan memutus kompatibilitas.

Kelima record di [contoh lintas bahasa](../tests/t02/records.json) bersifat tertutup. Semua field wajib. Gunakan `contracts.Decode` untuk JSON mentah di Go, `worker.contracts.validate` dan [valid](../contracts/v1/validate.ts) untuk nilai JSON yang sudah diparsing. Validasi sebelum menyimpan atau memakai tipe. Batas masuk harus menolak nama field ganda sebelum parsing menghilangkannya. Tipe saja tidak memeriksa input.

ID internal memakai UUID huruf kecil. Nilai uang memakai sen USD bulat dalam rentang aman JavaScript. Argumen operasi merujuk input lewat input_refs dan memakai amount_cents nol untuk operasi tanpa nilai uang. Batasi input ke referensi publik yang sah. Evaluator membaca kunci jawaban dari sumber privat terpisah. Jangan menyalin oracle ke goal, referensi publik, prompt, DB operasional, atau outbox. Skema menolak field tambahan tetapi tidak dapat mendeteksi rahasia dalam teks bebas.

## API lokal T04

Gunakan port host API langsung dari [konfigurasi](configuration.md). Prefix bisnis adalah `/api/v1`. Proxy web mempertahankan `/api/v1` dan menghapus `/api` pada probe health dan ready. [Client T05](../frontend/src/live/generated.ts) dibuat dari spesifikasi dengan `python contracts/generate_client.py`. [OpenAPI 3.1](../contracts/openapi.yaml) memuat bentuk request dan respons. Kirim JSON UTF-8 dengan Content-Type application/json, tanpa parameter query atau field tambahan. Batas body 256 KiB. Kirim ID path sebagai satu segmen yang di-encode.

### Akses lokal

Tanpa grant, hanya probe yang dapat digunakan. Berikan `NUSA_API_GRANTS` kepada proses API sebagai array JSON. Setiap entri memuat `project` (UUID), `actor` (Key), `role` dan `sha256`. Buat kapabilitas berbeda per entri dengan `secrets.token_hex(32)` di Python. Hitung `hashlib.sha256(token.encode()).hexdigest()` untuk konfigurasi. Jaga token mentah di memori client. Jangan menaruhnya di URL, command line, log atau repo. [Contoh Compose terisolasi](../services/internal/api/docker_smoke.py) membuat override lewat stdin tanpa mengubah konfigurasi bersama.

1. Kirim POST /session tanpa body dengan Authorization Bearer berisi kapabilitas lokal. Respons 201 membawa token sesi, waktu kedaluwarsa, project, actor dan role.
2. Gunakan Bearer token sesi untuk operasi lain termasuk SSE melalui fetch streaming. Sesi berlaku 30 menit. DELETE /session menghapus sesi. Restart API menghapus seluruh sesi. Rotasi grant dengan mengganti digest dan memulai ulang API.
3. Batas per menit per IP adalah 20 login dan 600 request terproteksi lainnya. Batas tambahan 120 per project dan actor. Saat 429 patuhi Retry-After. Sesi dan penghitung bersifat lokal pada satu proses.

| Role | Operasi relatif ke prefix | Batas |
| --- | --- | --- |
| admin | POST, GET, PUT, DELETE /project, /kb/{doc}, /policies/{doc} | Project mengikuti UUID grant. Body name untuk project, content untuk dokumen UUID. Hanya project tanpa repo bisa diubah atau dihapus. Hapus draf dahulu. FK melindungi riwayat. |
| owner | POST /runs, GET /cases/{case}, POST /runs/{id}/cancel | Case dan run dibuat bersama. Wajib Idempotency-Key dan identitas sesuai sesi. Replay ekuivalen mengembalikan 202 dengan run_id yang sama. Konflik isi menghasilkan 409. Cancel meminta STOPPING sampai rekonsiliasi. Owner juga boleh membaca project dan draf. |
| owner atau auditor | GET /runs | Hingga 50 run terbaru dalam scope pembaca, berisi run_id, case_id dan status. Daftar kosong jika tidak ada akses. |
| owner atau auditor | GET /runs/{id}/tasks | Array TaskList menurut waktu pembuatan dan ID. Tiap item membawa task v1 beserta depends_on dan status subtask (QUEUED, RUNNING, SUCCEEDED, FAILED atau CANCELLED). Run tanpa task menghasilkan array kosong. Akses salah menghasilkan 403. Brief atau relasi tidak konsisten menghasilkan 503. Hasil internal dan branch tidak dikirim. |
| owner atau auditor | GET /runs/{id}, /runs/{id}/events, /runs/{id}/artifacts/{artifact}, /benchmarks/{id} | Pemilik case atau auditor dalam evidence_readers. ID benchmark adalah run_id. Status, public_summary, penggunaan aktual, ID artefak dan HOLD aktif dibaca dari DB. Nilai belum tersedia tetap null. |
| approver | GET /approvals, GET dan POST /runs/{id}/approvals/{action} | Daftar sampai 100 HOLD terdekat untuk human_owner identitas aktif. Tinjau request dan versi policy, lalu kirim header If-Match berisi ETag persis dari GET serta decision APPROVED atau DENIED. Binding berubah, replay dan expiry ditolak. Approval dan status RUNNING atau FAILED berada dalam satu transaksi dengan audit. |
| worker | POST /claims, POST /runs/{id}/heartbeat | Hanya klien Python tepercaya dari project terkait. Claim mengambil satu run dan ACK run.created secara atomik. Kirim Lease-Generation dari claim sebelum 30 detik untuk memperpanjang lease dan membaca sinyal. Hentikan kerja saat STOPPING, HOLD atau kehilangan lease. Claim ulang RUNNING yang kedaluwarsa menaikkan generation. Tidak ada izin menjalankan tool. |

Draf memakai file privat berawalan draft-, terpisah per project dan jenis. Hanya dokumen kerja tanpa secret, tanpa publikasi policy atau pengindeksan KB. Hasil benchmark dan bukti bersifat baca saja. Worker Compose tetap terisolasi dari API. Tes Python memeriksa kontrak claim tanpa menyalakan dispatcher.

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
{"run_id":"20000000-0000-4000-a000-000000000002"}
```

Nilai owner dari client wajib dicocokkan dengan identitas sesi. Oracle benchmark tidak ada di input. Kontrak Task menyimpan ID, objective, done_when, depends_on, capability, workspace dan attempt limit. ActionRequest membawa actor, tool, resource, args dan idempotency_key.

### SSE dan error

Setiap event audit membawa id sesuai seq persisten dan event sesuai kind. Frame run.status memuat Run v1 tanpa id baru. Gunakan state_version untuk membedakan snapshot. Saat koneksi ditutup (maksimal 20 detik), kirim Last-Event-ID berisi angka desimal terakhir. Cursor 0 membaca sejak awal. Cursor melebihi panjang riwayat menghasilkan 409. Bila pemeriksaan bukti gagal, sinkronkan ulang setelah masalah diperbaiki. Jangan membuat event Preview sebagai pengganti.

| HTTP | Makna dan tindakan |
| --- | --- |
| 400 | Perbaiki schema atau nilai request |
| 401 / 403 | Pulihkan sesi atau tolak aktor di luar scope |
| 409 | Periksa konflik versi atau payload idempotensi |
| 429 | Tunggu ketersediaan kuota tanpa berpindah akun |
| 503 | Tandai layanan tidak siap. Cek efek sebelum retry |

Error bisnis mengikuti skema Error dengan error.code dan error.trace_id. Probe readiness mempertahankan bentuk detail pada 503. Respons tidak memuat exception atau secret.

## Draft kontrak internal T06

Entrypoint gateway menggunakan package `services/internal/providers/` dengan GET `/health`, `/ready` (probe proses); GET `/v1/providers`, `/v1/models`; POST `/v1/jobs`; GET `/v1/jobs/{id}`; POST `/v1/jobs/{id}/cancel`. Route v1 membutuhkan bearer service token. Job request berisi `request_id`, `run_id`, `provider` (codex), `model` (alias registry), `prompt`, opsi `timeout_seconds`, `max_output_bytes`, `schema`. Create 202; replay identik 200; konflik 409; malformed 400; busy 429; disabled 503; unauthorized 401. Status job running/cancelling/completed/failed/timed_out/cancelled. GET job 200 membawa status dan error job (`http_status`, `code`) bila gagal; provider 429 tercatat di error job. Output structured invalid tidak membawa result. Result store in-memory; durable reservation journal mencegah redispatch request ID setelah restart, mengembalikan job yang sama dengan error 503 job_result_unavailable_after_restart. Client internal dan EvaluatorJSON hanya menerima respons yang sesuai kontrak; tidak ada skor fallback. GET /ready menunjukkan execution disabled/configured, bukan status entitlement. Tidak menambahkan route public browser API, compatibility `/v1/chat/completions` atau `/v1/responses`, atau `/v1/usage` T07. Kontrak final menunggu integrasi dan regression.


## T07 · Kontrak internal quota

Kandidat: `GET /v1/usage?project_id=<uuid>&run_id=<uuid>&agent_id=<actor>` (agent opsional) pada Subscription Gateway, bearer service T06. Response `project_id`, `run_id`, `agent_id`, `limits`, `counts`, `tokens`, `subscription_usd_per_call: null`, `cost_basis: "N/A"`. Tidak berisi lease token, prompt, atau provider credential. Token usage yang tidak diketahui tetap null. Status 400 invalid, 401 auth, 403 scope, 409 konflik/deadline/state, 429 kuota habis, 503 ledger tidak tersedia. Jalur job aktif menambah project_id dan agent_id serta purpose model/judge. Tidak ada kompatibilitas OpenAI baru.

Broker internal POST /internal/v1/quota/{reserve,dispatch,release,finish,usage} menerima bearer service dan scope; lease capability hanya untuk layanan tepercaya, replay tidak menerbitkan capability kedua. Provisioning limit tidak diekspos sebagai route umum. Kontrak control-plane belum menjadi API worker; integrasi tool execution di T10. Perubahan kontrak perlu review Foundation sebelum merge.

## T10 · Runtime Broker privat

`POST /internal/v1/actions` menerima ActionRequest v1 dalam JSON, assertion agent bertanda tangan di `Authorization: Bearer` dan header `Nusa-Grant`, `Nusa-Agent-Version`, `Nusa-Tool-Version`, `Nusa-Resource-Version`, `Nusa-Model-Version`. Broker mengikat versi ke IAM serta operasi adapter yang terdaftar. Worker hanya mengakses jaringan dispatch.

Untuk mengaktifkan runtime offline, gabungkan `compose.yaml` dan `compose.broker.yaml`. Operator memasang file policy yang disetujui melalui `NUSA_BROKER_POLICY_PATH`, alias melalui `NUSA_CODEX_MODELS`, pin digest policy per project, grant, kuota dan input immutable sesuai run. Overlay ini tidak membuka egress. Route mengembalikan 202 dengan WAITING_APPROVAL, 403 untuk DENY, 200 untuk hasil, atau NEEDS_REVIEW bila eksekusi perlu direkonsiliasi. Efek order hanya disimpan pada tabel simulasi. Gateway yang diotorisasi diperlukan untuk operasi model. KB membaca konten dari referensi privat yang terikat pada project, run, grant dan resource. Ingestion dan pencarian semantik mengikuti T16.

API manusia tetap memakai sesi approver. Kirim `{"decision":"REVOKED"}` ke endpoint penyelesaian approval dengan ETag binding semula setelah persetujuan dan sebelum admission. Receipt dapat diperiksa melalui API bukti run.

Untuk outcome tidak pasti, operator menjalankan `/service reconcile PROJECT_UUID RUN_UUID ACTION_UUID` di container Broker. Perintah memeriksa order yang sudah tersimpan atau membaca job Gateway yang sudah tercatat, lalu menyelesaikan receipt dan evidence yang kurang apabila hasilnya cocok. Jika bukti tidak cukup, action tetap NEEDS_REVIEW. Perintah ini tidak mengirim pekerjaan baru.
