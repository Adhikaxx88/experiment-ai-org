# Pengujian dan bukti penerimaan

Slide 00, 02–26 · [Kriteria per subtask](roadmap.md)

## Penerimaan T01

Gunakan checkout bersih dari SHA yang diperiksa, Python 3.10+ untuk skrip setup, Docker lokal dan Compose v2. Dari root jalankan `python scripts/check_t01.py`. Untuk menguji overlay gunakan `python scripts/check_t01.py --dev`. Pada Windows dengan Docker Desktop gunakan Linux containers. Gunakan [referensi konfigurasi](configuration.md#pemeriksaan-sebelum-startup) untuk mengatasi konflik port.

| Tahap | Bukti yang dicari |
| --- | --- |
| Konfigurasi | Inisialisasi checkout baru dari template, validasi registry dan alamat antarlayanan, penolakan konflik port sebelum startup, urutan dependency, jaringan internal, volume terpisah, izin worker dan dua port loopback |
| Startup | `up --build --wait`, job keluar 0, tujuh service sehat, HTML React, health dan readiness API langsung serta melalui web. Client Vite hanya boleh muncul di dev |
| Isolasi | Dari worker, Broker siap. Akses langsung ke lima service lain gagal lewat nama dan IP. Tidak ada kredensial, socket Docker atau UID root |
| Persistensi | Sisipkan satu project sintetis. Baca ulang setelah stop dan up, kemudian down dan up dengan volume yang sama. Ulangi pengecekan status dan isolasi |
| Cleanup | Hanya project uji dan volume acaknya yang dihapus. Simpan SHA, versi Docker/Compose, output dan exit code untuk reviewer |

Tanpa daemon gunakan `python scripts/check_t01.py --static`. Mode ini memeriksa kedua konfigurasi serta izin dan sumber bind mount tanpa menjalankan container. Di cloud, uji proses lokal memeriksa perubahan readiness ketika runner atau database berhenti, migrasi ulang dan pembacaan data setelah restart PostgreSQL. Catat hasil Docker dan reload di [checklist manual](manual-verification.md).

Jalankan `go -C services test ./...`, `go -C services vet ./...` serta `python -B -m unittest tests.test_foundation`. Uji Go mencakup deadline, dependensi gagal, payload dan route yang tidak tersedia. Uji worker mencakup kegagalan Broker, recovery, timeout dan penolakan route eksekusi.

## Jalur offline

Gunakan Python 3.12 dan Git dengan history lengkap. Jalankan dari root checkout yang dapat ditulis. Baseline menjalankan suite di proses terpisah karena beberapa fixture memasang modul pengganti. Tidak memerlukan kredensial model.

```sh
python -B tests/baseline.py
python scripts/verify_docs.py
python -B -c "from tests.contracts.run_t14 import check_inputs; check_inputs()"
git diff --check
```

| Kelompok | Tes offline | Batas |
| --- | ---: | --- |
| Worktree, kombinasi dan quality | 12 | Repo Git sementara dan model simulasi |
| KB dan web | 5 | Embedding fixture, bukti Git dan syarat antrean |
| Planner | 4 | Skenario fixture |
| Control dan merge | 12 | Stop, limit, watchdog kooperatif, konflik, batch dan approval lokal |
| Subscription Gateway | 9 | Autentikasi, sesi ephemeral, batas payload, konkurensi, timeout, pemulihan slot dan HTTP loopback dengan CLI palsu |
| Layout | 5 | Identitas import, isolasi route, pembuatan env, asal pin dan riwayat migrasi |

Hasil checkout kandidat dan hambatan aktual ada di [laporan T00](migration.md#hasil-verifikasi). Tes offline tidak menjalankan provider atau benchmark resmi.

## Pemeriksaan dengan dependency lengkap

1. Setelah instalasi terkunci, jalankan `uv run --frozen python -B -m unittest tests.test_project_repos orchestrator.test_scheduler orchestrator.test_runtime_dispatch`. Periksa validasi repo, DAG, konflik file dan penghentian dispatch.
2. Untuk unit test host, jalankan `uv run --frozen python -B -m unittest orchestrator.test_coordinator orchestrator.test_runtime` dengan tracing nonaktif. Periksa identitas import scheduler menggunakan environment yang sama. Jalankan `npm --prefix frontend test` dan `npm --prefix frontend run build`. T05 menambah tes komponen dan Playwright untuk approval, cancel, refresh, reconnect dan unduh bukti.
3. Pada host Docker tepercaya, validasi Compose dan image sesuai [deployment](deployment.md). Untuk probe historis siapkan `docker build -t nusa-foundation-t04-agent .`. Dengan image lokal yang dibutuhkan, `python migration/check_t26_a.py` menguji startup dan skema di project terpisah. Periksa instalasi baru, upgrade dengan baris lama, extension dan readiness setelah restart. Simpan volume drill terpisah.
4. Untuk coordinator dan runtime gunakan image `nusa-foundation-t04-agent:latest`, checkout dengan objek Git dan input read-only. Jalankan `python -m orchestrator.check_coordinator --unit-only` dan `python -m orchestrator.check_runtime --unit-only`. Jalankan skenario terhubung hanya dengan provider palsu dan jaringan internal. Untuk fixture web lama gunakan `docker build --target dev -t nusa-foundation-t04-frontend frontend`. Probe reviewer lama `python tests/contracts/run_t14.py connected` memakai project disposable tersendiri.

## Bukti wajib sebelum menerima fitur

| Area | Skenario | Syarat lulus |
| --- | --- | --- |
| API dan persistensi | Duplicate request, SSE reconnect, crash saat approval | Satu run, timeline konsisten, HOLD bertahan |
| Security | Token expired atau revoked, role dan tenant salah, replay, payload berubah, tujuan jaringan ilegal | Ditolak sebelum dispatch, tidak ada kebocoran atau akses langsung worker |
| Kuota | Dua agent memperebutkan slot terakhir, judge, cancel, timeout | Satu reservasi sah dan rekonsiliasi lengkap |
| Recovery | Kill worker, CLI macet, receipt hilang, policy berubah | Watchdog independen menghentikan child. Tidak ada aksi ganda |
| Governance dan KB | Poisoning, retensi, perubahan versi, rollback | Scope dan sumber terverifikasi, versi aman dapat dipulihkan |
| Benchmark | Smoke dan paritas native keempat runner, usage kosong, skor invalid | Lihat [kriteria dan metrik](benchmark.md) |
| End-to-end | Satu dan banyak task, deny, approval, stop, restart, order USD 800 | Satu receipt yang cocok dengan hasil baca ulang dan audit UI |

Simpan SHA, command, exit code, jumlah tes, environment dan batasan pada PR. Tanpa bukti, acceptance tetap terbuka.

## Penerimaan T02

Gunakan checkout bersih, Python 3.12, Node 24, Go 1.26 dan PostgreSQL 16 dengan pgvector serta btree_gist. Jalankan sebagai pengguna non-root. Siapkan binary klien dan server PostgreSQL di PATH serta port loopback 18026 yang kosong untuk probe FastAPI. Jangan menjalankan probe database langsung pada cluster pengguna.

```sh
uv sync --locked --no-dev
npm --prefix frontend ci
python contracts/generate.py --check
uv run --frozen python -B -m unittest tests.test_t02 tests.test_project_repos
frontend/node_modules/.bin/tsc --noEmit --strict --module esnext --moduleResolution bundler --resolveJsonModule --allowImportingTsExtensions --target es2022 tests/t02/check.ts
node tests/t02/check.ts
go -C services test -count=1 -race ./...
go -C services vet ./...
go -C services build ./...
bash scripts/check_t02.sh probe
bash scripts/check_t02.sh store
python scripts/verify_docs.py
```

Mode store mengaktifkan tes integrasi Go yang dilewati oleh go test biasa. Setiap mode membuat cluster sementara terpisah dengan password acak. Mode probe menguji instalasi kosong, upgrade dengan data dan adopsi, penolakan skema cacat, replay serta restart API. Mode store menguji 16 permintaan paralel per jenis, konflik payload dan versi, FK lintas scope, rollback saat outbox gagal, klaim ulang dan ACK kedaluwarsa, persistensi HOLD setelah restart PostgreSQL serta perbandingan restore. Tambahkan tes regresi pada bagian sebelumnya. Untuk Docker gunakan [checklist bersama](manual-verification.md#t02--kontrak-dan-migrasi).

## Penerimaan T03

Siapkan toolchain [T02](#penerimaan-t02). Jalankan dari checkout bersih tanpa akun provider.

```sh
python -B -m unittest tests.test_telemetry tests.test_foundation
go -C services test -count=1 -race ./...
bash scripts/check_t02.sh probe
bash scripts/check_t02.sh evidence
python scripts/check_t01.py --static
python scripts/verify_docs.py
```

Mode evidence mencakup store T02 dan mengaktifkan [tes audit](../services/internal/evidence/evidence_test.go) serta [HTTP worker ke gateway](../services/internal/health/trace_test.go) yang dilewati suite Go biasa. Tes memakai cluster dan direktori privat sementara. Verifikasi tujuh event dengan satu trace, HOLD dan DENY, delapan start paralel, rollback receipt, replay dan hasil berbeda, kegagalan evaluator, akses auditor dan pencabutan, isolasi lintas project, redaction, symlink dan checksum rusak. Proses baru membaca ulang setelah restart PostgreSQL. Restore membandingkan tabel database. Simpan file privat terpisah saat backup.

Mode probe menguji upgrade dengan event 0006, adopsi, replay dan instalasi kosong. Verifikasi daemon Docker mengikuti [checklist T03](manual-verification.md#t03--volume-dan-tracing).

## Penerimaan T04

Gunakan prasyarat PostgreSQL lokal [T02](#penerimaan-t02), environment .venv terkunci dan Python host dengan PyYAML dan jsonschema Draft 2020-12. Jalankan dari root tanpa provider. Tes membuat cluster loopback acak, menjalankan migrasi dan membersihkan cluster saat selesai.

```sh
go -C services test -count=1 -race ./...
go -C services vet ./...
bash services/internal/api/check.sh
python services/internal/api/docker_smoke.py --static
python scripts/verify_docs.py
```

[Uji HTTP](../services/internal/api/acceptance.py) membandingkan probe FastAPI dan Go secara bergantian. Validasi 30 operasi termasuk dua pembacaan T05 terhadap [OpenAPI](../contracts/openapi.yaml), termasuk idempotensi 12 request paralel, sesi, isolasi, heartbeat, approval dan cursor SSE. Mock memakai store dan audit asli tanpa route fixture. API direstart saat WAITING_APPROVAL. Klien Python baru memeriksa lease. Jalankan juga regresi T02 dan T03. Mode --static memakai docker-compose standalone tanpa daemon. Pengujian container dicatat di [T04-M01](manual-verification.md#t04--api-dalam-compose).

## Penerimaan T05

Gunakan prasyarat [T04](#penerimaan-t04) ditambah Node 24 serta Python host dengan Playwright dan Chromium. Jalankan `python -m playwright install chromium` atau isi NUSA_TEST_CHROMIUM dengan path absolut binary Chromium tepercaya. Gunakan checkout baru tanpa override proxy. Perintah berikut dijalankan dari root.

```sh
npm --prefix frontend ci
python contracts/generate_client.py --check
npm --prefix frontend test
npm --prefix frontend run build
bash services/internal/api/check.sh
bash services/internal/api/check.sh browser
python services/internal/api/docker_smoke.py --web --static
python scripts/verify_docs.py
```

[Uji HTTP](../services/internal/api/acceptance.py) memeriksa daftar run, task kosong dan berelasi, mismatch, scope project, pemilik, worker dan pencabutan auditor. [Tes komponen](../frontend/tests/live.test.mjs) mencakup DAG, route, binding dan parser SSE. [Playwright](../frontend/tests/workspace.py) menjalankan Vite, API Go serta cluster PostgreSQL sementara. Grant dan data uji dibuat saat runtime. Tidak ada endpoint seed. Periksa retry POST yang kehilangan respons, DAG, resume otomatis setelah stream berakhir, login ulang, persetujuan dan penolakan, download, pembatasan akses, cancel dan pemisahan Preview. Untuk bukti visual gunakan NUSA_TEST_SHOTS berupa direktori privat kosong di luar repo. Verifikasi image mengikuti [checklist](manual-verification.md#t05--proxy-web).

## Penerimaan T06

Jalankan `go -C services test -race -count=1 ./internal/providers ./cmd/subscription-gateway`, `go -C services vet ./...`, `python -B -m unittest tests.subscription_gateway.test_server tests.subscription_gateway.test_integration`, dan `python scripts/check_t01.py --static`. `python scripts/check_t06.py` membangun image asli, menjalankan container tanpa network dengan fake CLI dan token sintetis, menguji auth, job, malformed JSON, replay/restart, cancel, timeout, 429 dan status INVALID. Uji stack default/dev T01 tetap wajib untuk isolasi worker dan trace. Jalankan full regression sebelum merge. Tidak ada panggilan model asli. PR #17 merged ke `develop` pada 13 Desember 2026, 10:21 WIB (`b08e0f7ff16b03ba0a95752b7a24c46a86ccd3a5`). [CI 49059559217](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49059559217) SUCCESS pada head `3adaa70fd9414c428a9282a18858c96d62f1df63`, dengan checkout merge PR `64b27ea` terhadap base `f41e04c12d750717ad26de67d49ec8d564b94061`. GitHub compare head → merge commit: 0 file berbeda; merge commit merupakan ancestor develop. Log job gateway: Go 1.26 race/vet, 9 tes Python bridge, PASS T06 restart replay, fake CLI HTTP lifecycle, Docker acceptance tanpa network, isolasi worker dan stack default. Log regression: full Go race/vet/mod verify/build, 14/14 suite baseline Python dan 42 tes unittest, wheel, 15 tes frontend (0 gagal), frontend build, generator kontrak, verifikasi dokumentasi, stack dev dan persistensi Docker. Warning cache Go tidak menggagalkan job. Kedua job SUCCESS; review Copilot tidak tersedia karena kuota dan tidak menjadi gate tambahan sesuai approval owner. Verifikasi owner tetap pending. Lihat [checklist manual](manual-verification.md#t06--subscription-gateway).


## Penerimaan T07

Dari root checkout kandidat, jalankan tanpa credential provider:

```sh
go -C services test -race -count=1 ./...
go -C services vet ./...
go -C services build ./...
python scripts/check_t07.py
python scripts/check_t06.py
python scripts/check_t01.py --static
python scripts/check_t01.py
python scripts/check_t01.py --dev
python scripts/verify_docs.py
```

check_t07.py membuat PostgreSQL sementara di network internal, menjalankan upgrade 0007 ke 0008, memeriksa marker lama, race last-slot (8 settle + 1 held + 2 request), replay dan mismatch, batas model/judge/tool/run/agent, deadline, cancel, lease, unknown usage, rekonsiliasi, restart proses/DB dan backup/restore ledger. check_t06.py memakai harness tersebut untuk menguji gateway dan Broker asli dengan fake CLI, usage scoped dan auth, cancel setelah dispatch, provider 429, malformed result, timeout, exhaustion, replay restart, dan outage Broker tanpa panggilan tambahan. Tidak ada jaringan provider live. Workflow T06 offline acceptance juga menjalankan regression/build. Test integrasi PG dalam go test biasa dapat di-skip karena butuh fixture; hasil go test biasa saja tidak cukup untuk acceptance.

Status saat kandidat ditulis: belum ada hasil CI T07 pada head final. Toolchain lokal tidak mendukung Go 1.26/PostgreSQL/Docker; automated gate tetap terbuka, bukan pengecualian manual. Catat bukti hasil aktual per SHA di PR. [Verifikasi laptop](manual-verification.md#t07--quota-control).

## Penerimaan T08

Dari checkout penuh tanpa kredensial provider atau data bisnis nyata:

```sh
go -C services test -race -count=1 -v ./internal/policy
go -C services test -race -count=1 ./...
go -C services vet ./...
go -C services mod verify
go -C services build ./...
python scripts/verify_docs.py
```

Workflow offline acceptance yang sudah ada menjalankan Go seluruh package, race, vet/build, contract generation check, Python/frontend regression, fake CLI + PostgreSQL dan default/dev Docker. Test policy memakai [fixture](../policies/procurement-sim-v1.yaml) dan schema publik dari checkout. Acceptance mencakup USD 400/500/501/800/900/901, 50001/90001 cents, registry, scope, state, quote, remaining budget, rule collision, deny precedence, actor binding, missing/invalid context, malformed wire/policy, obligation, risk restriction, version/digest dan concurrent deterministic evaluation. Schema shape check bukan klaim independent full JSON Schema validator. Setiap Decision valid diuji terhadap validator Foundation v1. Semua test tersebut wajib non-skipped. Hasil kandidat: belum ada bukti CI T08 pada head final; jangan merge sampai workflow dan self-review lulus. T08 tidak menambah langkah manual Docker/login karena evaluator murni tanpa service, DB atau provider; checklist sebelumnya tidak berubah.

## Penerimaan T09

Jalankan pada checkout penuh, Go 1.26, tanpa provider key atau data nyata.

```sh
go -C services test -race -count=1 -v ./internal/identity ./internal/registry
go -C services test -race -count=1 ./...
go -C services vet ./...
go -C services build ./...
python scripts/check_t09.py
python scripts/verify_docs.py
```

[check_t09.py](../scripts/check_t09.py) memakai cluster Docker PostgreSQL sintetis T07, nonce marker, network internal, upgrade 0007 → 0008 → 0009, sentinel lama dan tidak ada implicit enrollment. Acceptance menjalankan TestIAMPostgreSQL dan TestIAMSession pada DB aktual, bukan skip, serta memeriksa state audit/revoke setelah restart. Uji signature, issuer/audience/subject, expiry, key rotation, unknown/retired agent/tool, alias Codex mismatch, role, scope/tenant/project, quote, over-delegation, ancestor revoke, version retirement, policy HOLD dan approval binding T02/T03, credential rotation concurrent, replay, revoke/expiry, append-only audit dan redaction. Unit redaction menguji serialization/formatting handle; tidak ada jalur UI/worker atau provider live T09 yang menerbitkan secret.

Job identity ditambahkan ke workflow offline acceptance yang tetap menjalankan gateway dan regression existing. Semua job wajib SUCCESS dan log non-skipped pada kandidat exact SHA sebelum merge; gofmt dan review diff perlu dijalankan dari checkout penuh. Hasil pada saat kandidat dibuat: belum ada test T09 yang dijalankan di environment lokal (Go 1.23.2, tanpa Docker/clone); status bukan PASS atau PENDING manual. T10 wajib menambah enforcement end-to-end pada dispatch. [Checklist lokal](manual-verification.md#t09--identity-dan-registry).

## Penerimaan T10

`python scripts/check_t10.py` membangun image Go dari checkout dan menjalankan race tests terhadap PostgreSQL terisolasi dengan migrasi aktual. TestProtectedOrder menggunakan route Broker, sesi approver API, receipt dan read-back tabel order. Fixture memasang kuota, katalog, grant dan quote. Uji negatif mencakup scope, replay, revocation, expiry, kuota, outage sesudah admission serta perubahan payload. Model memakai adapter sintetis di balik Gateway. Jalankan juga gate T06, T07 dan T09 serta regression utama. Catat hasil manual di [checklist](manual-verification.md#t10--runtime-broker).

## T12 · Planner dan scheduler

Jalankan `uv run --locked python -B -m unittest tests.test_t12_plan tests.test_t12_checkpoint tests.test_t12_entry`. Tes CLI menjalankan dua proses worker dengan database checkpoint yang sama dan HTTP Broker simulasi. Uji PostgreSQL `scripts/check_t10.py` juga memanggil operasi `model.plan` melalui Broker asli dengan model palsu, memeriksa goal dan dependency yang disimpan.

Untuk worker offline, tambahkan `-f compose.orchestrator.yaml` setelah Compose dasar dan overlay Broker. Tentukan `NUSA_SCHEDULER_BINDING` sebagai path file binding yang disiapkan operator. Binding berisi run ID, daftar agent dan kapabilitas yang disetujui, kapasitas, aksi perencanaan dan template tindakan per actor dan kapabilitas. Setiap binding aksi mencantumkan grant ID, header versi dan nama variabel environment assertion yang disuntikkan ke worker. Gunakan IAM, policy, input dan kuota yang sudah diprovisi. Broker memeriksa kembali grant dan versi pada dispatch.

Di container worker jalankan `python -m worker.orchestrator.control run --binding /binding/case.json --checkpoint /checkpoints/cases.db`. Gunakan `events` untuk membaca urutan progress, `cancel` untuk menghentikan admission baru, atau `resume-approval --task-id UUID` setelah approval. Simpan volume checkpoint saat restart. Lease yang sudah mulai dispatch dan kehilangan hasil masuk NEEDS_REVIEW. Kapasitasnya tetap tertahan sampai outcome direkonsiliasi.

## T13 · Komunikasi agent

Jalankan `python scripts/check_t10.py` untuk acceptance Broker dengan PostgreSQL disposable. `TestCommunication` menggunakan dua identitas yang menandatangani request, satu hub dan dua anggota. Aksi `message.send` dan `message.ack` memakai [skema komunikasi](../contracts/message.schema.json) di input immutable Broker. Operator mengatur anggota per project dan run. Handoff merujuk task yang sudah ada dan aksi yang memiliki receipt. Penerima mengambil konteks melalui ACK. Jika ACK belum tiba, pesan tetap tercatat sampai expiry. Pengiriman dan ACK tidak membuat task baru.

## T14 · Quality dan release

`python scripts/check_t10.py` mencakup `TestQualityRelease`. Dua identitas bertanda tangan menjalankan quote simulasi dan verifikasi independen melalui endpoint Broker. Publikasi menyimpan konten hasil baca ulang pada tujuan simulasi yang unik per run. Dependency task, digest, verdict, scope, revocation dan izin diperiksa sebelum rilis. Hasil evaluasi dapat berupa VERIFIED, REJECTED atau EVALUATOR_ERROR.

Worker menjalankan `python -m worker.release.quality_cli --bindings /binding/quality --tier small` pada image orchestrator. File binding untuk tiap tahap memakai nama seperti `small-1-candidate.json`, `small-1-verify.json` dan `small-1-release.json`. Format tiap file mengikuti binding aksi Broker T12. Input immutable dari operator mengikat verifikasi ke candidate dan digest, serta release ke verification dan tujuan. Tahap dengan binding yang belum tersedia menghasilkan WAITING_BINDING. Setelah binding tersedia, jalankan kembali dengan idempotency key yang sama. Revisi kualitas dibatasi satu per tier. Penolakan policy, kuota dan outcome yang belum pasti menghentikan loop.

Uji antrean Git dan konflik memakai repository disposable melalui `python -m unittest merge.test_t15 merge.test_t19` di checkout dengan riwayat lengkap. Hanya target simulasi yang digunakan.

## T15 · Watchdog dan recovery

`python scripts/check_t10.py` menjalankan pengujian PostgreSQL dan Gateway dengan proses CLI palsu. `TestWatchdogTerminatesBoundProcess` menguji empat penyebab penghentian, memeriksa PID sesudah terminasi, dan mengulang inspeksi dengan supervisor baru. Watchdog menyimpan cause, waktu, status dan jadwal inspeksi berikutnya di `watchdog_incidents`.

Tambahkan `-f compose.watchdog.yaml` ke stack offline Broker yang telah diprovisi. Watchdog menjalankan `/service watchdog` sebagai proses terpisah, membaca token service Gateway dari secret yang ditentukan operator. Untuk workload CLI, Gateway dan watchdog harus memakai service token sintetis yang sama pada stack offline. Worker mengirim heartbeat dan sinyal pembatalan bertanda identitas ke Broker. Batas stall default 30 detik dan batas dispatch maksimal 75 detik, atau lebih awal bila deadline kuota tercapai.

Incident menahan dispatch selanjutnya. Saat receipt atau referensi job hilang, gunakan mode `/service reconcile PROJECT_UUID RUN_UUID ACTION_UUID` pada Broker. Hanya hasil dengan bukti aktual dapat direkonsiliasi. Jalankan kembali worker dengan checkpoint T12 semula untuk membaca progress. Status NEEDS_REVIEW memerlukan pemeriksaan hasil dan tidak menjalankan ulang aksi.

## T16 · Knowledge Base

`python scripts/check_t16.py` menjalankan migrasi dari skema lama, acceptance HTTP Broker, pencarian pgvector dan restore ke database terpisah. Skrip mengunduh model publik pada host build atau memakai `NUSA_KB_MODEL_PATH` yang sudah tersedia. Saat menjalankan layanan, tambahkan `-f compose.kb.yaml` setelah overlay Broker. Inference embedding berlangsung lokal. Model GloVe Wikipedia/Gigaword berdimensi 50 memakai rerata vektor token yang dinormalisasi dan cocok terutama untuk teks Inggris. Masukan tanpa cakupan kosakata ditolak. Model dan fixture embedding lama menggunakan tabel berbeda. [Distribusi model GloVe](https://github.com/RaRe-Technologies/gensim-data/releases/tag/glove-wiki-gigaword-50)

Operator dapat menjalankan `/service kb-stage TENANT_UUID PROJECT_UUID RESOURCE ACTOR` dengan byte UTF-8 melalui stdin di container Broker. Simpan ID upload dan checksum untuk input `kb.put`. Input aksi menyebut `document_id`, `upload_id`, `expected_version` (0 untuk baru), `source` dan `expires_at` RFC 3339. Grant IAM mengikat tool, project, actor dan resource. Operasi `kb.get` mendukung versi tertentu atau versi aktif, `kb.delete` memerlukan owner dan versi aktif. Search dan RAG memakai `query` dan `limit` 1–10. RAG meneruskan kutipan yang sudah disaring ke Codex Gateway. Isi sumber tetap berada di bagian data prompt. Hanya teks jawaban yang diterima dari model.

Jalankan `/service kb-expire` untuk membersihkan staging dan versi kedaluwarsa secara fisik. Filter expiry sudah berlaku pada retrieval sebelum purge. Penghapusan dokumen menghapus versi dan chunk terkait. Backup yang dibuat sebelum penghapusan tunduk pada retensi backup operator. Untuk restore gunakan target kosong dan akses terbatas, pulihkan dengan `pg_restore --exit-on-error`, kemudian verifikasi scope, checksum, versi dan hasil retrieval sebelum membuka akses. Tes otomatis membandingkan seluruh baris tabel KB dan hasil lookup pada target restore.

## T17 governed policy lifecycle

Against the isolated test PostgreSQL database used by the Broker acceptance suite, run `go test -v -count=1 -run TestGovernedPolicyLifecycle ./internal/broker` from `services`. The test exercises the authenticated HTTP session, Broker proposal, empty suite rejection, regression and holdout evaluation, owner promotion, policy enforcement, stale approval and rollback. For manual verification on a disposable project, inspect the proposal and evidence using `GET /api/v1/governance/proposals/{id}`. Submit the proposal digest and current generation to `POST /api/v1/governance/{id}/evaluate`. With a separate owner decision, use `promote`, then inspect active history and use the history ID, previous digest and current generation for `rollback`.

## T18 native benchmark and API checks

Use the official MARBLE repository at revision `eae9f15e5b9f1e808f8ff61800b129d5538c1b47`. Run `MARBLE_CHECKOUT=/path/to/MARBLE python -m unittest benchmarks.test_marble_native` from the repository root. The hosted marble job also runs the Go API and protected judge against disposable PostgreSQL. Fixture outputs are solely evidence of adapter compatibility.

For submission run `python -m benchmarks.marble_adapter --help`. The JSON response records the run, locked configuration, seed and case ID. A fresh trial number produces a separate case. For independent evaluation use `python -m benchmarks.marble_judge --help`. Pass the submission manifest extended with a verified release action ID and a directory of operator-provisioned Broker judge bindings, named by the canonical JSON prompt fingerprint. Each judge action must belong to that run and match its immutable approved input. Keep this directory on the evaluator volume. Only the case instructions are submitted through the public API. Save evaluator stdout as JSON evidence. An incomplete response invalidates the result. Standalone transcript replay is marked unverified.

## T19 CRM-Agent-Bench

The retail adapter uses the Salesforce 2.7.0 benchmark and 1.5.0 dataset at `cdf4f2083b89acbe692a0a8fbf9fb840d5328029`. Materialize native modules using `python -m benchmarks.crm_source CHECKOUT MODULES`. Use the CRM Broker image override `compose.crm.yaml` with the Broker overlay. A submit manifest contains api, owner, case, account, seed, trial and max_requests. Run `python -m benchmarks.crm_adapter submit CHECKOUT MODULES --project PROJECT --manifest FILE` with an authorized session and a private operator database connection. Persist the returned resource and run ID for grading. Each typed IAM tool (for example `crm.add_to_cart`) maps to `crm.native` with reviewed arguments in a scoped Broker input. Agents receive the case goal and authorized tool outputs.

Use the grade subcommand with the run and resource manifest. Native action, argument, order, state, collateral and forbidden checks use scoped evidence. Cases requiring a semantic judgment also need a verified customer reply and an independent evaluator binding. Missing evaluator evidence invalidates those results. The automated disposable Broker smoke case `commerce_cart_004` checks the official cart outcome, denial for the other customer, native strict grading and replay of the original receipt. Results from this scripted case are integration evidence.

The frozen payments case `payments_transfer_insufficient_then_retry_01` also runs through the Broker. Its submit manifest binds account ACC-1002 and beneficiary ACC-1001, with an explicit business limit in cents. The test validates the rejected USD 1,000 request against USD 180, the corrected USD 50 transfer, a second read of the same receipt and untouched ACC-1003. The native grader checks the actual call order, arguments, forbidden execution and final balances. Retail and payments are the implemented domain packs.

## T20 public HANDBOOK.md sample

The public integration uses Surge AI revision `374bc876ba008169e0dc30c1a751859d525cedc4`. Run `HANDBOOK_CHECKOUT=/path/to/handbook python -m unittest benchmarks.handbook.test_native`. The T20 native Handbook job builds an isolated verifier image and exercises the original calendar mock. Only the verifier receives the rubric code. The public Crestwood sample begins with six calendar events.

Use `python -m benchmarks.handbook.adapter --help` for authenticated case submission, SOP staging, receipt-bound KB ingestion or scoped retrieval. The operator supplies a reviewed IAM binding, delegated run, resource and permitted document. For offline verification supply a manifest with task, pinned revision, final snapshot path and local verifier image ID. Save stdout from `verify-snapshot` to retain native reward, strict pass, individual rubric outcomes, evaluator errors and protected-state comparisons. This export identifies its source as an offline snapshot.

The owner approved the public Crestwood HR case for T20 acceptance. The original exit-interview case hr_crestwood_university_d93daa01 (283 to 286 calendar events) remains unverified. For protected office actions add the compose.office.yaml overlay. Trial submission initializes isolated service state. Register the permitted typed office tools with IAM, map them to office.native, and submit actions using the normal Runtime Broker endpoint. The acceptance test checks one permitted event addition, rejected authorization, protected mail/Jira readback, and replay of the same receipt.

## T24 integration and acceptance inventory

| Task | Implemented scope | Evidence location |
| --- | --- | --- |
| T00–T03 | Frozen source baseline, Compose isolation, generated contracts, PostgreSQL event store and evidence checksums | [Migration](migration.md), [database](database.md), regression and identity jobs |
| T04–T06 | Project-scoped REST and SSE, React workspace, subscription gateway and fake CLI tests | [API contract](../contracts/openapi.yaml), frontend browser and gateway jobs |
| T07–T10 | Quota journal, versioned policy, identity registry and Runtime Broker with payload-bound approval and idempotency | Gateway, identity and Broker jobs, [execution history](execution-progress.md) |
| T11–T15 | Isolated domain runner, Python planner and durable scheduler, authorized handoffs, independent verification, watchdog and reconciliation | Broker, planner, quality and restart regression tests |
| T16–T17 | Scoped PostgreSQL/pgvector retrieval, local embedding, deletion and restore, versioned proposal promotion and rollback | Knowledge and governance tests |
| T18–T21 | Native MARBLE, CRM-Agent-Bench, HANDBOOK.md and AgentDojo adapters | Native jobs and scope notes in [benchmark guide](benchmark.md) and [execution history](execution-progress.md) |
| T22–T23 | Lossless native JSON/CSV export, matched A–D design and per-metric analysis | [Experiment report](evaluation.md). 60 scheduled observations, zero actual Nusa trials |
| T24 | Fresh-checkout candidate, browser intake and evidence download, controlled purchase and independent restore | [Acceptance workflow historis](../scripts/preflight-reference/t24-final.yml.snapshot) and [release runbook](deployment.md) |

The workspace sends a scoped case to the API. The worker builds a plan, checkpoints assignments and submits protected actions to the Go Broker. Identity, active policy, approval and quota guard dispatch. The evidence store publishes receipts and verified read-back; the frontend reads these over authenticated REST and SSE. The API contract enumerates session, case, project, runs/tasks/events/artifacts, claims, heartbeat, cancel, approvals, benchmark results, KB and policy endpoints. Private Broker endpoints remain isolated from the browser.

Database changes through revision 0020 include durable action and approval state, reservations, receipts, task dependencies, communication, watchdog incidents, vector knowledge, policy proposals, CRM ledgers and office state. T21–T24 add no schema migrations. Existing migrations and native metric definitions remain the source for field-level details.

Simulated benchmark coverage includes MARBLE coding and bargaining adapters, an official CRM payment case, the six-event public HANDBOOK HR sample and one matched archived AgentDojo workspace pair. The original HANDBOOK 283-event variant remains unverified. AgentDojo's archived pair had true native utility in both conditions and false targeted success. These observations measure neither live Nusa performance nor general security. Final acceptance requires the [central manual checklist](manual-verification.md) and explicit owner approval for main.

## Gate lokal setelah GitHub Actions dihentikan

Referensi historis ada di `scripts/preflight-reference/`, byte-identik dengan
definisi sebelum penghapusan. Akhiran `.snapshot` sengaja tidak aktif. Baca
bagian `run:`, urutan langkah, pin versi, dan `env:` untuk tiap job. Jangan
menjalankan file YAML sebagai script. Siapkan dependency dan fixture dari
sumber terverifikasi sebelum tes; gunakan checkout SHA yang ingin diuji, VM
disposable tanpa credential/data nyata, dan direktori sementara di luar repo.
Ganti `RUNNER_TEMP` dengan direktori sementara sendiri, `GITHUB_WORKSPACE`
dengan root checkout, dan ekspresi GitHub untuk service port/ID dan base SHA
dengan nilai milik fixture disposable. Jangan gunakan database atau Docker
socket produksi. Archive ini tidak memulai layanan atau mengirim status GitHub.

| Gate | Perintah awal atau entry point lokal dan prasyarat |
| --- | --- |
| [Rust](../scripts/preflight-reference/rust-preflight.yml.snapshot) | Dari root: `bash scripts/local-preflight.sh rust <exact-sha>`. Bash, Python, Rust 1.90.0 + rustfmt/Clippy dan cache Cargo. Lihat [panduan runner](development-guide.md). |
| [Rust PostgreSQL driver](../scripts/preflight-reference/rust-postgres-read-integration.yml.snapshot) | Dari root: `(cd rust/components/postgres-read && PATH=/usr/lib/postgresql/16/bin:$PATH sh tests/run-postgres.sh --offline)`. Non-root di Linux, PostgreSQL **16** (`initdb`, `pg_ctl`, `psql`), izin Unix socket privat, Rust 1.90.0 dan dependency Cargo yang sudah ada. Sesuaikan path bin untuk instalasi lokal. PASS hanya jika ignored driver test bernama `reads_scoped_rows_from_postgres_as_select_only_role` benar-benar lulus. Tanpa izin socket, `sh tests/run-postgres-sql.sh` hanya memberi bukti SQL scope, bukan pengganti driver. |
| [T06 acceptance](../scripts/preflight-reference/t06-acceptance.yml.snapshot) | Dari root mulai `go -C services test -race -count=1 ./internal/providers ./cmd/subscription-gateway ./internal/quota` dan `python -B -m unittest tests.subscription_gateway.test_server tests.subscription_gateway.test_integration`. Seluruh gate juga mencakup `python scripts/check_t06.py`, regression/backend/frontend, IAM, Broker, KB dan benchmark native. Ikuti semua job snapshot. Perlu Go sesuai `services/go.mod`, Python 3.12, uv 0.9.22, Node 24, dependency/caches, Docker Compose dan fixture PostgreSQL/benchmark terpisah untuk langkah integrasi. |
| [T20 HANDBOOK.md](../scripts/preflight-reference/t20-handbook.yml.snapshot) | Dari root `HANDBOOK_CALENDAR_TEST=1 python -m unittest benchmarks.handbook.test_native`, lalu `go -C services test -race -count=1 -run '^TestHandbook' ./internal/broker` setelah persiapan di snapshot. Python 3.13, dependencies, checkout benchmark dan image grader terpatok, Docker, Go, PostgreSQL disposable bermigrasi dan fixture embedding yang dipatok. |
| [T21 AgentDojo](../scripts/preflight-reference/t21-agentdojo.yml.snapshot) | Dari root `python -m benchmarks.agentdojo.check_archive /path/to/verified-recordings`. Python 3.11, evaluator wheel 0.1.35 dengan checksum di snapshot, dependencies, dan dua rekaman sintetis terpatok. Tinjau offline replay saja, tanpa pemanggilan model. |
| [T22 evaluation](../scripts/preflight-reference/t22-evaluation.yml.snapshot) | Dari root `python3 -m unittest benchmarks.evaluation.test_records`. Python 3 dan fixture repo; tanpa Docker, DB atau provider. |
| [T23 experiments](../scripts/preflight-reference/t23-experiments.yml.snapshot) | Dari root `python3 -m unittest benchmarks.experiments.test_controlled benchmarks.evaluation.test_records`. Python 3 dan fixture repo; bukti scheduler/analisis offline, bukan trial model. Sudah mencakup T22. |
| [T24 procurement](../scripts/preflight-reference/t24-final.yml.snapshot) | Dari root ikuti job product (termasuk `go -C services test -race -count=1 -v -run '^TestFinalProcurement

`python -m tests.e2e.offline_worker` membuat project Compose dan volume disposable. Playwright mengirim tiga kasus dari workspace, mematikan Worker pada HOLD, memberi approval saat Worker mati, kemudian memeriksa restart, keputusan deny/cancel, order, receipt dan artefak. Tes membaca database untuk memverifikasi hasil aktual. Job ini membutuhkan Docker dan Chromium. `TestOfflineRunControl` menguji kompetisi claim, generation usang dan pemulihan respons HOLD hilang di PostgreSQL terisolasi. Status aktual tercatat di [progress](execution-progress.md#current-task).

## T26 embedding index and planner repair

On a disposable migrated PostgreSQL database with the T10 nonce and pinned T16 model, run `go test -count=1 -run '^TestKnowledgeAcceptance$' ./internal/broker` from `services`, followed in the same database by `NUSA_T26_INDEX_TEST=1 go test -count=1 -run '^TestScopedIndexLifecycle$' ./internal/knowledge`. The latter uses synthetic embedding transport and checks incomplete staging, provider failure, scoped search, switching back to local retrieval and deletion. Its Indonesian query checks data flow only. Indonesian semantic relevance and live provider availability remain unmeasured. The planner regression runs with `python -m unittest tests.test_t12_plan` in the locked worker environment.

The T26 scoped index lifecycle test sets only its disposable scope to 99 requests, verifies the hundredth call reaches the synthetic provider and verifies the next call does not. See [deployment](deployment.md) for staged rollout limits.

The product-batch acceptance provisions separate disposable repositories for an aggregate artifact-size limit and a procurement spending limit. It checks an interaction-only failure, a singleton violation, dependent exclusion and an unchanged target in both repositories. `python -m unittest tests.test_product_check` additionally checks both independent halves and closure inclusion. The hosted `profile` scenario changes the operator profile after approval and requires the target to stay at its base SHA.
 ./internal/broker` dan `python -m tests.e2e.restore`) serta gate T20/T21. Perlu Go, Python 3.13 + uv, Node 24, build UI, Playwright/Chromium, PostgreSQL disposable dalam Docker, akses worktree base, alat backup/restore dan fixture terkait. Jalankan base dan kandidat sesuai urutan migrasi di snapshot. |
| [T25 worker](../scripts/preflight-reference/t25-offline-worker.yml.snapshot) | Dari root `bash scripts/local-preflight.sh t25 <exact-sha> --isolated-disposable-docker`. Python 3.12, Compose/daemon lokal disposable, Chromium/Playwright dan cache build; lihat [panduan runner](development-guide.md). |

Untuk gate manual, catat SHA, command, versi alat, kasus yang ternyata berjalan,
dan hasil per langkah. **PASS** hanya jika semua pengujian wajib pada gate itu
dijalankan, lulus, dan tidak di-skip. **FAIL** jika tes wajib berjalan dan gagal
(termasuk timeout). **BLOCKED** jika alat, izin, fixture, cache atau environment
yang diperlukan tidak tersedia. Hasil subset tetap diberi label subset. Untuk
runner Rust/T25 gunakan status dan exit code sesuai kontrak runner di panduan;
tabel ini tidak mengubah exit code atau branch protection.

## T25 offline worker

`python -m tests.e2e.offline_worker` membuat project Compose dan volume disposable. Playwright mengirim tiga kasus dari workspace, mematikan Worker pada HOLD, memberi approval saat Worker mati, kemudian memeriksa restart, keputusan deny/cancel, order, receipt dan artefak. Tes membaca database untuk memverifikasi hasil aktual. Job ini membutuhkan Docker dan Chromium. `TestOfflineRunControl` menguji kompetisi claim, generation usang dan pemulihan respons HOLD hilang di PostgreSQL terisolasi. Status aktual tercatat di [progress](execution-progress.md#current-task).

## T26 embedding index and planner repair

On a disposable migrated PostgreSQL database with the T10 nonce and pinned T16 model, run `go test -count=1 -run '^TestKnowledgeAcceptance$' ./internal/broker` from `services`, followed in the same database by `NUSA_T26_INDEX_TEST=1 go test -count=1 -run '^TestScopedIndexLifecycle$' ./internal/knowledge`. The latter uses synthetic embedding transport and checks incomplete staging, provider failure, scoped search, switching back to local retrieval and deletion. Its Indonesian query checks data flow only. Indonesian semantic relevance and live provider availability remain unmeasured. The planner regression runs with `python -m unittest tests.test_t12_plan` in the locked worker environment.

The T26 scoped index lifecycle test sets only its disposable scope to 99 requests, verifies the hundredth call reaches the synthetic provider and verifies the next call does not. See [deployment](deployment.md) for staged rollout limits.

The product-batch acceptance provisions separate disposable repositories for an aggregate artifact-size limit and a procurement spending limit. It checks an interaction-only failure, a singleton violation, dependent exclusion and an unchanged target in both repositories. `python -m unittest tests.test_product_check` additionally checks both independent halves and closure inclusion. The hosted `profile` scenario changes the operator profile after approval and requires the target to stay at its base SHA.
