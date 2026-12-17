# Deployment dan pemulihan

Slide 00, 02, 26 · [Setup dari nol](../README.md) · [Arsitektur](architecture.md)

## Startup dan diagnosis

[Setup checkout](../README.md#mulai-dari-checkout-baru) · [Konfigurasi dan urutan startup](configuration.md#koneksi-dan-health-check) · [Bukti penerimaan](testing.md#penerimaan-t01)

### Mode default

Gunakan `python scripts/check_t01.py --start` setelah setup. Periksa `docker compose ps -a` dan `docker compose logs --tail 60 migrate api`. Untuk menghentikan layanan jalankan `docker compose stop`. Mode ini menggunakan konfigurasi berorientasi produksi. Persetujuan rilis tetap terpisah.

### Mode development

Hentikan mode default lebih dulu jika memakai port host yang sama. Jalankan dari root repo. Skrip memeriksa konfigurasi dan port sebelum menjalankan Compose dengan kedua file.

```sh
python scripts/check_t01.py --dev --start
docker compose -f compose.yaml -f compose.dev.yaml ps -a
docker compose -f compose.yaml -f compose.dev.yaml logs --tail 60 web api broker subscription-gateway sandbox-runner worker
```

Untuk menghentikan mode dev gunakan `docker compose -f compose.yaml -f compose.dev.yaml stop`. Gunakan kembali perintah start pada mode yang sama untuk mempertahankan data. Hindari `down -v` pada project yang datanya masih diperlukan. Periksa [perbedaan mode dan volume](configuration.md#mode-default-dan-development) sebelum berpindah.

### Diagnosis

- Jalankan `python scripts/check_t01.py --static` untuk memvalidasi kedua mode. Untuk cek konflik port sebelum startup gunakan `--preflight` dan tambahkan `--dev` bila perlu.
- Bila migrasi gagal, periksa password awal, owner extension, revisi Alembic dan volume yang dipilih. Hindari reset volume.
- Jika edit worker tidak terbaca setelah penyimpanan atomik, jalankan `docker compose -f compose.yaml -f compose.dev.yaml up -d --no-deps --force-recreate worker`. Untuk kegagalan kompilasi Go periksa log dan perbaiki source. Periksa [checklist](manual-verification.md) untuk membuktikan reload.

## Backup dan restore

1. Hentikan penulisan dengan membekukan dispatch dan catat run aktif. Simpan manifest commit, versi skema, snapshot, jumlah baris per scope, referensi repo dan checksum artefak. Jangan menyalin key, sesi, role rahasia atau volume autentikasi.
2. Pada mirror tepercaya yang riwayatnya telah diperiksa, buat `git bundle create nusa.bundle --branches --tags` di lokasi privat di luar checkout. Jalankan `git bundle verify nusa.bundle`. Clone dengan `git clone --mirror nusa.bundle restore.git`, jalankan `git --git-dir=restore.git fsck --full --strict` dan bandingkan semua nama ref serta SHA dengan sumber. Lakukan juga untuk tiap repo produk.
3. Operator DB mengekspor data aplikasi, KB, ledger dan bukti dari snapshot konsisten ke penyimpanan privat terenkripsi. Gunakan proyeksi yang telah ditinjau untuk data proxy. Pisahkan secret dari arsip. Sertakan artefak privat dan volume repo produk sesuai manifest. Jangan menyalin filesystem Postgres yang sedang ditulis sebagai pengganti dump konsisten.
4. Pulihkan ke volume baru di project terisolasi tanpa akses provider. Siapkan extension dan role yang sesuai, restore DB dan repo, verifikasi FK, indeks, nomor migrasi, checksum, scope, receipt dan hasil baca ulang. Tahan dispatch untuk efek yang belum pasti. Uji aplikasi sebelum mengalihkan trafik.
5. Jika verifikasi gagal, pertahankan sumber asli, batalkan pergantian dan laporkan selisih. [Status drill](migration.md) memisahkan bukti Git dan status pemulihan data. Untuk T00 owner mengonfirmasi seluruh data dummy sehingga restore operasional N/A.

## Rilis

T01 memakai image hasil build. Bukti uji lokal tersedia di [checklist manual](manual-verification.md). T24 memerlukan checkout bersih, CI, integrasi, restore, UI live dan empat smoke benchmark. Reviewer memeriksa bukti kandidat, lalu Adhika menyetujui PR dari `develop` ke `main`. Jika rilis gagal, hentikan dispatch, kembalikan versi aplikasi yang kompatibel, lakukan revert lewat PR dan gunakan snapshot tervalidasi bila perlu.

## T24 release candidate

1. Check out the proposed merge SHA in a fresh directory. Run `python scripts/verify_docs.py` and verify GitHub reports successful current-head regression, security, four benchmark smoke adapters, procurement and restore jobs. Record the tested revision in [manual verification](manual-verification.md).
2. Run `python scripts/check_t01.py` against a disposable Docker project. The [configuration guide](configuration.md) lists the stack profiles and private services. Follow [testing](testing.md) for the protected Broker, scheduler, sandbox, quota, RAG, watchdog and governance checks. Keep live inference disabled during offline acceptance.
3. Run the T24 procurement workflow. The built workspace submits the goal. A simulated planner response feeds the real planner and scheduler. The buyer obtains a bound decision through the Broker and waits. A human-role API session approves. A restarted scheduler resumes and the same workspace retrieves the verified read-back. Check quantity 20, black chairs, USD 800 and one purchase receipt.
4. Preserve the candidate revision, database dump and private evidence volume together. The disposable restore drill creates a fresh Git checkout and database, reads the persisted order and unique receipt and verifies the restored artifact against the database checksum. For rollback, stop dispatch, restore the earlier matching application revision, schema snapshot and artifact set to a separate environment, verify audit/receipt consistency, then switch traffic only after operator approval. Reconcile uncertain outcomes before any retry.
5. Record actual smoke and experiment coverage using [evaluation](evaluation.md). Finish the central manual checklist, validate security and restore evidence and obtain explicit final owner approval before publishing to main. Retain develop as the candidate while any required check is open.

## T25 offline worker

Gunakan project Compose baru dengan volume kosong. Dari root repo jalankan:

```sh
python scripts/init_env.py
python scripts/init_t25.py .env.t25
docker compose -p nusa-t25 --env-file .env --env-file .env.t25 -f compose.yaml -f compose.broker.yaml -f compose.offline-worker.yaml up --build --wait
```

Buka workspace pada port web lokal dari konfigurasi (default 3179). Gunakan grant `NUSA_DEMO_OWNER` dari file privat .env.t25. Untuk profil ini goal yang didukung persis `Purchase 20 black chairs for USD 800 total`, domain `business`, risk `consequential`, resource `store.approved.simulation`, input `quote` dan business limit `80000` sen. Isi success criteria dan submit. Dalam sesi browser terpisah gunakan grant `NUSA_DEMO_APPROVER` untuk meninjau payload dan memutuskan. Run menerima satu task buyer dengan tool order simulasi. File konfigurasi berisi kredensial disposable dan dibuat sekali.

Worker memakai API claim dan heartbeat untuk lease run; heartbeat action Broker merupakan jalur berbeda. Worker memulihkan task dan binding dari volume privat dan hasil resmi dari Broker. Hanya profil ini mengaktifkan katalog pembelian terbatas. Runner sandbox terpisah menyediakan health check; eksekusi WASI pada jalur sandbox berlangsung di Broker. Profil pengadaan tidak menjalankan WASI atau model live. Planner umum, quality/release, benchmark dan KB belum terhubung secara otomatis oleh perubahan ini. [Penerimaan dan batas bukti](testing.md#t25-offline-worker).

## T26 optional KB embeddings

The default KB uses the pinned local GloVe file. The optional [Compose overlay](../compose.kb-embeddings.yaml) gives only the embedding adapter the secret file. Configure a single authorized tenant, project and resource in `NUSA_KB_OPENROUTER_CONFIG` as JSON fields `tenant`, `project` and `resource`. The Broker communicates with the adapter using a private Unix socket. The adapter pins the HTTPS destination in code. The container network itself has no destination firewall. Enabling the overlay and sending KB text to the provider require separate authorization.

With the Broker's normal scoped configuration, run its `kb-index stage remote` command repeatedly until zero chunks remain, then `kb-index switch remote`. To restore local retrieval, stage and switch `local` with the pinned GloVe file available. Switching checks index completeness. A provider error leaves the active profile unchanged during staging.

## T26 disposable product promotion

Provision a private bare Git repository at `NUSA_PRODUCT_REPOSITORIES/<tenant UUID>/<project UUID>` with an existing `refs/heads/simulated-target`. After governed `quality.release` records a verified product artifact, run `python -m worker.release.product_batch TENANT PROJECT RUN`. An active project approver reads `GET /api/v1/runs/{id}/product-batch` and posts `{"decision":"APPROVED"}` or `{"decision":"DENIED"}` to the same endpoint with the returned ETag in `If-Match`. Approval expires in ten minutes. The bound payload includes the cohort, tenant, project, run, base, candidate and fixed target ref. Invoke the same command with `--promote` to check current authority and apply the Git transaction. A stale target or ambiguous outcome requires review. The worker records the move and its receipt marker atomically in Git and reconciles a lost database acknowledgement using the two refs. This operator command handles disposable product refs; it does not merge this repository's PR.

For a confirmed disposable promotion, run `python -m worker.release.product_backup capture ROOT BACKUP TENANT PROJECT RUN`. Supply a fresh backup directory on private storage. Restore the matching PostgreSQL snapshot first, then run `python -m worker.release.product_backup restore BACKUP NEW_DESTINATION`. The restored bare repository is `NEW_DESTINATION/product.git`. Recovery checks the bundle checksum, refs, Git object integrity and the promoted SHA/binding in PostgreSQL. A changed manifest or mismatched database prevents publication. The backup covers the selected tested and promoted refs and disposable target for the specified run.

The OpenRouter KB adapter precharges each chunk or query against the same 100-request UTC-day allowance for its tenant/project/resource. A staging transaction handles up to eight chunks. If a batch fails midway its inserted vectors roll back, while earlier request charges remain. For example, staging 104 chunks with a fresh daily allowance can commit 96 on day one. The next batch can use the four remaining requests before rolling back; resume after the UTC reset. A smaller remaining allowance or competing searches can reduce committed progress further. The request sets `zdr=true` and denies provider data collection. Account eligibility, endpoint retention and actual Indonesian retrieval quality require separate verification. The synthetic lifecycle transport returns the same vector for every input.

For a prebound worker case with dependent product releases, the control CLI accepts `--claim`. Mark only a bound `quality.release` with `complete_product_task: true` to acknowledge its receipt through the private control route. For each cross-actor parent provide `handoffs[child_key][parent_key]` with immutable `send` and `ack` action bindings and each actor's assertion environment reference. The scheduler checks the ACK sender, receiver, task, message, expiry and parent receipt before child dispatch. An unknown outcome holds the task for review. The current Broker admits one handoff per receiving task. An expired run lease requires reconciliation before further release completion.

### Combined artifact checks

The product worker reads the released blobs back from the candidate Git tree. The default `bytes-v1` profile limits the cohort to 1 MiB of JSON objects. An operator can provision `public.product_check_profiles` for one tenant/project with `rule`, `field` and `ceiling`. Use `bytes-v1` with an empty field for a byte allowance, or `sum-v1` with a named nonnegative integer field for a shared budget. Limits apply to the proposed batch. The interpreter bounds the cohort to 128 documents of 64 KiB each. It runs in a separate isolated Python process with a Linux seccomp allowlist, memory and CPU limits, and a wall-clock timeout. The host needs libseccomp.so.2. A checker startup or evaluation error stops preparation before a candidate is available for approval.

A failed check tests both halves with their prerequisites included and caches repeated closures. An independently failing member and its dependents are recorded as excluded. When the combined set fails without an independently failing member, the interaction stays unresolved. Every failed cohort is held in full. A successful batch binds the profile, checker digest, membership, base, tested commit and check evidence to its approval. Promotion rechecks the profile under lock. The supported checks evaluate released JSON data; arbitrary project build scripts are outside these profiles.

## OfflineActivation recovery and rollback

The offline purchase activation mode is off by default. A direct Go Broker
prepare call fences the current worker lease before persisting the canonical
task and binding together. Prepare does not run the action. The generic API
claim contract is unchanged. The Worker selector can expose an existing
binding only under its current lease; a successor cannot create the first
binding. This change does not turn on a new Worker dispatcher.

- Stage migration 0027 without enabling the mode. Drain legacy offline work
  before upgrading the single Broker writer, then validate the worker read
  routes. No historical task is backfilled from its case or apparent task ID.
- For rollback, stop offline dispatch first, then disable the activation flag
  on the same upgraded Broker. Keep PostgreSQL at 0027 and retain the activation
  table. Use another artifact only if it is verified against schema 0027 and
  enforces the same marker fences. A binary requiring readiness head 0026 is
  not a rollback target. The migration refuses schema downgrade even if no
  rows exist. Keep unresolved activated work on operator hold.
- For disaster recovery, restore a matched PostgreSQL and private evidence
  snapshot into a disposable instance and verify the recorded application
  revision and migration head 0027 first. Invalidate restored leases without
  recycling generations. Check each activated run against the bound task,
  original action and verified evidence. Keep ambiguous outcomes in operator
  review; never replay them. Only then reopen offline admission. Terminal runs
  stay on the existing owner or authorized auditor read path.
