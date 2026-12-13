# T07 — Quota Control: desain dan analisis reuse (13 Desember 2026)
 
Status: DESIGN RECORDED; implementasi dan penerimaan belum lulus. Approval owner T03–T10 berlaku. Basis develop b08e0f7ff16b03ba0a95752b7a24c46a86ccd3a5; T02 PR #11 (104 tes dilaporkan lulus), T03 PR #12 (112 tes dilaporkan lulus), T06 PR #17 merged, head 3adaa70fd9414c428a9282a18858c96d62f1df63, tree 9c40b8209adcc25333baedc052d0505324750e88 identik dengan tree merge. CI 49059559217: gateway dan regression sukses. Live smoke T06 tetap tertunda; tidak ada panggilan provider dalam T07.
 
## Inspect / reuse
 
- T02 menyediakan public.cases dan public.runs, kunci project/run serta batas max_requests, dan identities. T03 serialisasi perubahan persisten melalui transaksi dan row lock.
- Ledger historis gateway_t09.reservations (0005) mengandung constraint harga USD, token bound dan native receipt; tidak boleh mengisi USD/token palsu atau mengubah migrasi historis. Reuse pola row lock, unique idempotency, held -> dispatching -> settled/released/indeterminate, audit immutable dan fail-closed recovery. Tambah subledger call-unit yang terpisah dari cost USD dalam namespace gateway_t09; bukan cost ledger baru dan tidak menyalakan LiteLLM.
- T06 menyediakan service bearer, fixed CLI adapter, journal sebelum eksekusi, satu active job, restart replay, structured judge gate dan usage nullable. Pertahankan semuanya. Semua job termasuk judge wajib melalui gate quota sebelum dispatch; tidak ada fallback.
 
## Design / kontrak yang perlu diselaraskan dengan Foundation
 
- PostgreSQL adalah source of truth call quota. Batas run/agent dan deadline dipasang oleh trusted control plane; total run tidak boleh melebihi case.limits.max_requests. Agent identity terikat project dan run; konfigurasi tidak berasal dari prompt. Missing policy menolak admission. Lock scope project/run yang sama dengan store, kemudian periksa policy dan hitung held/dispatching/settled/indeterminate (released tidak dihitung). Model dan judge satu bucket; tool bucket terpisah, total cap tetap berlaku. Batasi concurrency per run/agent; satu job per akun dari T06 tetap berlaku.
- Request identity mengikat project, run, actor, kind, request_id dan fingerprint canonical. Replay identik tidak boleh dispatch baru, konflik ditolak. Lease token random; held yang kedaluwarsa sebelum dispatch boleh release. Dispatch yang tidak pasti menjadi indeterminate, tetap mengonsumsi call; jika cleanup tidak terbukti, concurrency juga tetap terkunci. Settle/reconcile membutuhkan bukti trusted dan lease binding; unknown usage null; USD per subscription call N/A. Simpan metadata minimum saja tanpa prompt, token service, output, atau provider credential.
- Gateway tidak memperoleh DB credential atau akses direct DB. Trusted quota service di Broker (tanpa dispatch T10) menjalankan transaksi, dilindungi service auth; gateway meminta gate sebelum adapter. GET /v1/usage terotorisasi, scoped project/run, tidak menampilkan prompt/secret. Tool reservation hanya kontrak internal untuk T10, bukan eksekusi tool.
- Usulan migrasi additive 0008 dan readiness/fixture regression harus ditinjau bersama Foundation, pertahankan data, skema historis, boundary checks dan rollback via backup/revert. Tidak ada perubahan T08+, live provider, API key atau release main.
 
## Acceptance wajib
 
Atomic last-slot contention 8 settled + 1 held dari 10, hanya satu pemenang dari dua request paralel; race/unique replay, mismatch, project/agent/run/identity scope, model+judge+tool cap, deadline, lease claim, cancellation pre/post dispatch, crash/restart, stale token, unknown usage null, quota exhaustion, database failure fail closed, authenticated usage, fake CLI integration termasuk judge, no bypass pada entrypoint produksi, regression/build/static/Compose dan migration/restore. Pengujian PostgreSQL harus di cluster sintetis. Manual lokal/login live dicatat, bukan PASS. Jangan merge hingga seluruh automated gate dan review lulus. 
 
## Batas lingkungan saat inspect
 
GitHub connector dapat membaca commit dan file, tetapi clone langsung gagal DNS, Go lokal 1.23.2 (repo meminta 1.26), PostgreSQL/Docker CLI tidak tersedia. Gunakan GitHub Actions pada kandidat bila memungkinkan; jangan klaim tes yang belum berjalan. Catat perubahan kontrak, bukti aktual dan rollback di PR.
