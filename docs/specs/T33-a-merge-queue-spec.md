# T33-a: spesifikasi merge queue

Baseline: `main` di `0143737`. Bagian “Baseline” menjelaskan kode yang ada. Bagian berikutnya adalah kontrak usulan, bukan klaim implementasi. Dokumen ini tidak mengubah DDL atau menjalankan tes.

## Baseline

| Bukti | Batas |
| --- | --- |
| `merge/t15.py::Fixture.integrate`, `resolve_conflict`, `bisect_failure`, `promote`; `merge/test_t15.py` | Repo sementara. Resolver memakai konflik kalkulator. Bisection menguji prefix pada satu regresi, bukan dua half-batch generik. Target promosi disimulasikan. |
| `merge/t19.py::merge_artifacts`; `merge/test_t19.py` | Memeriksa daftar task, dependency, base dan tip artifact; menggabungkan di detached worktree; mengembalikan konflik atau hasil tes. Bisa memperbarui target simulasi bila diizinkan. `orchestrator/runtime.py::integrate_fixture` selalu memanggilnya dengan `owner_approved=False`. |
| `executor/worktrees.py::combine_parents` | Membuat base sementara untuk parent yang sudah lulus; melaporkan `ParentConflict`, bukan menyelesaikannya. Cleanup ada di `finally`. |
| `executor/quality.py::run_quality` | Urutan `patch_scope`, `build_lint`, `done_when`, `regression`, lalu evaluator bila ada rubric. Dua attempt per tier; `grader_error` punya retry evaluator tersendiri lalu `held_for_review`. |
| `backend/project_repos.py::resolve_project_repo`; `backend/models.py::Project` | Resolusi repo lokal dari UUID project, validasi root Git, dan pengecualian repo pengembangan. Registry menyimpan `repo_path` dan `default_branch`. |
| `migration/versions/0004_create_merge_batches.up.sql`; `backend/models.py::MergeBatch` dan `MergeBatchItem` | Ada tabel batch/item dan relasi parent batch. Adapter di atas tidak menggunakannya untuk antrean, approval, atau recovery. |

## State machine

| State | Perpindahan |
| --- | --- |
| Queued → Assembling | Queue worker mengklaim batch dan membekukan manifest root task. Item eligible hanya jika lulus review/quality dan seluruh dependency eligible. |
| Assembling → Resolving / Testing | Konflik Git yang nyata masuk resolver; tanpa konflik lanjut tes. Error Git lain gagal tertutup; jangan dianggap konflik. |
| Resolving → Assembling / Needs repair / Held / Stopped | Resolusi lulus kembali ke assembly. Large habis masuk repair. Grader tidak tersedia menahan batch. Budget/limit/user/config stop menghentikan dispatch baru. |
| Testing → Awaiting approval / Split / Held | Hanya hasil lulus atas semua subtask root masuk approval. Regresi yang reproduktif masuk split; error infrastruktur, tes kotor, atau flaky menahan batch. |
| Split → Needs repair / Held | Isolasi penyebab dan dependents, atau catat interaksi/tidak konklusif. Child batch diagnosis tidak bisa dipromosikan. |
| Awaiting approval → Approved / Denied / Stale | Adhika menyetujui manifest tepat; penolakan, perubahan tip atau manifest membatalkan promosi. |
| Approved → Promoting → Promoted / Stale / Held | Worker terpisah memeriksa gate dan melakukan pembaruan atomik ref. Setelah crash, rekonsiliasi intent dari bukti otoritatif kepemilikan dan efek ref. |

Nama di atas adalah state semantik; bukan nilai enum yang diasumsikan sudah ada. State batch tidak menggantikan status subtask atau keputusan reviewer.

## Assembly, resolver, dan tes

1. Kunci koordinasi per project dan target ref. Rekam base SHA target yang tervalidasi dan manifest lengkap: root run, revisi plan, dependency DAG, stable task ID, artifact ref/SHA, serta bukti lulus. Tolak cycle, dependency hilang, artifact lintas project, ref pindah atau commit di luar base/ancestry yang dipersyaratkan. Urut topologis; tie-break dengan posisi plan lalu task ID. Jangan gabung ke branch target saat assembly.
2. Merge SHA yang dipin ke integration ref unik per batch di worktree terisolasi. Simpan checkpoint setelah setiap merge. Catat pemilik kedua sisi konflik dan setiap `done_when` yang terdampak. Jika pemilik sisi gabungan ambigu, tahan; jangan menebak. Resolver menerima path yang konflik, base bila ada, kedua sisi termasuk add/delete, kedua SHA, kedua `done_when`, dan feedback terakhir. Tidak menerima credential atau akses repo lain.
3. Resolver mengusulkan patch di worktree sementara dari checkpoint yang sama pada setiap attempt. Quality loop memeriksa scope patch, build/lint, **kedua** `done_when`, regression, dan rubric bila ada. Pastikan tidak ada unmerged path atau marker konflik yang tertinggal. Commit hasil hanya jika lulus. Dua kegagalan kandidat pada tier yang sama berarti satu retry, lalu `small → medium → large`; dua gagal di large mengirim repair. Grader error memakai retry evaluator sendiri lalu held; budget stop bukan kegagalan kualitas. Referensi urutan: `executor/quality.py::run_quality`.
4. Jalankan preflight D99 sebelum paid call pertama run, termasuk jalur resolver. Verifikasi family deployment Executor atau resolver yang benar-benar akan dipakai dan family deployment evaluator yang dipilih dari katalog Gateway. Verifikasi kembali deployment aktual kedua sisi tepat sebelum setiap dispatch evaluator, termasuk retry evaluator. Tier dan alias tidak membuktikan family. Family sama, hilang, atau belum terverifikasi menghasilkan `stopped, config` yang terlihat beserta aturan yang dilanggar. Pertahankan Git dan KB. Kirim nol call yang ditolak oleh guard. Penolakan tidak membuat attempt gagal, retry kualitas, retry evaluator tambahan, atau eskalasi tier.
   - Gunakan satu virtual key run induk. Bedakan run ID, attempt ID, call ID, reservation UUID, dan native receipt ID. Setiap dispatch resolver atau evaluator, termasuk retry, perlu admission baru pada kedua cap D98. Sebelum send, commit reservation dan korelasi sesuai [T41-a](../../kb/T26-a-schema-spec.md). Kirim UUID itu sebagai `x-litellm-call-id` pada pin T42-a. Cari bukti di database proxy native melalui `public."LiteLLM_SpendLogs"` dengan `api_key = SHA256(run key)` dan `litellm_call_id = reservation UUID`. Cocokkan operasi, deployment, usage, dan spend. Simpan `request_id` native dari receipt otoritatif sebagai identitas terpisah.
   - Kaitkan receipt dengan call, attempt, role, batch, dan run asal. Settle sekali pada reservation asal, termasuk receipt terlambat setelah stopped atau interrupted. Settlement oleh reconciler yang sah tidak memberikan hak publikasi outcome, CAS, atau resume. Tolak publikasi stale. Restart tidak melanjutkan run terminal atau mengirim ulang call. Row absen mempertahankan hold, sedangkan receipt otoritatif nol dapat settle. Konflik identitas atau biaya masuk rekonsiliasi sesuai T41-a. Receipt pending sendiri tidak menambah aturan promosi.
5. Jalankan combined test atas SHA integrasi final yang identik dengan manifest lengkap; simpan versi konfigurasi tes dan evidence. Tes dijalankan offline pada checkout bersih. Cek HEAD dan status Git setelahnya. Hanya hasil lulus pada SHA tak berubah yang menjadi tested SHA.

## Bisection dan repair

- Ulang kegagalan root dengan konfigurasi yang sama. Dari urutan topologis yang dipin, bagi set tersangka menjadi dua bagian tidak kosong. Buat **dua** child batch; bangun ulang masing-masing dari base awal dan tambahkan dependency closure yang diperlukan. Gunakan konfigurasi tes yang sama dan catat item aktif versus dependency konteks. Jangan ambil prefix dari integration commit lama.
- Tes kedua half, lalu rekursif pada keduanya jika gagal secara independen. Jika dependency konteks sendiri gagal, atribusikan atau investigasi konteks dahulu, bukan item anak. Pada singleton, ulang paket dengan konteks yang sama dan cek kontrol berupa konteks saja; tuduh item hanya jika penambahannya mereproduksi regresi. Cache hasil diagnosis berdasarkan base, manifest efektif, serta versi tes; jangan tes ulang himpunan identik tanpa alasan.
- Bila kedua half lulus tetapi gabungan gagal, tandai interaksi. Bila hasil flaky, dependency closure tidak memungkinkan pembeda, atau kegagalan bukan regresi yang sama, tahan sebagai tidak konklusif. Jika half perlu konteks lain yang juga gagal, uji konteks sendiri. Jika closure seluruh kegagalan tidak punya pembeda, laporkan tidak konklusif.
- Drop berarti keluarkan item rusak dan semua dependent transitif dari kandidat, bukan hapus ref. Kirim repair idempoten: `project_id, root_run_id, batch_id, cause, broken_task_ids, blocked_task_ids`, edge dependency, base/candidate SHA, tanda tangan kegagalan, evidence ref, dan retained artifact refs. Dedup dengan identitas batch serta signature penyebab. Simpan artifact lulus seperti A untuk batch berikutnya. Batch lengkap baru tetap wajib lulus; batch parsial tidak boleh promosi.

## Approval, durability, dan cleanup

- Verifikasi parent, artefak, dan fence durable pada selection, claim, revalidation, dan CAS aktual. Parent interrupted atau stopped dan artefak D108 yang ditolak atau belum eligible tidak bisa masuk. Pertahankan artefak pending dan passed pada volume project sampai cleanup disetujui. Ikuti [T27-a](T27-a-recovery-spec.md).
- Serialkan efek Git CAS dengan takeover pada guard project dan target yang sama. Periksa fence pada titik efek, bukan hanya saat intent. CAS fast-forward mengikat expected old SHA dan tested SHA. Tolak target symbolic atau yang dipakai worktree. Run stopped atau interrupted tidak bisa dispatch atau promosi. Biaya yang telah admitted dapat direkonsiliasi terpisah tepat sekali.
- D106 memerlukan approval immutable dan durable sebelum CAS dari identitas lokal terautentikasi yang sudah terdaftar dan berwenang menyampaikan approval Adhika. Simpan identitas, waktu, tested SHA, manifest dan konfigurasi tes, project, target ref, base SHA, serta bukti tes. UI dan CLI hanya menyampaikan keputusan. Binding berubah memerlukan approval baru.
- D100 mewajibkan seluruh batch root lulus combined test pada SHA lengkap itu. Diagnosis tidak bisa promosi. Jika B gagal dan C bergantung pada B, kirim B/C sebagai satu repair dan biarkan A pada ref retained.
- Setelah crash, acknowledgment idempoten memerlukan bukti otoritatif yang mengikat intent, fence, aktor, dan efek ref old/new. SHA target yang cocok tidak membuktikan kepemilikan efek. Ref lama tidak mengizinkan replay CAS dari intent ambigu. Jika aktor lain memindahkan ref atau bukti tidak cukup, tahan. Upaya baru memerlukan bukti bahwa efek sebelumnya tidak terjadi, validasi penuh, dan claim baru.
- Foundation memiliki DDL. Simpan manifest, approval, intent, fence, hasil tes, bukti efek Git, outcome, dan repair key di state durable. Cleanup hanya untuk scope yang tercatat dan disetujui.

## Acceptance matrix · local fake provider

| Kasus | Bukti yang harus terlihat |
| --- | --- |
| Konflik; dua gagal | Payload memuat kedua sisi/check; dua kegagalan small, lalu medium; kandidat lulus menggabungkan keduanya. |
| Dua hold bersaing | Uji run cap dan aggregate cap secara terpisah. Mulai USD 1.94 pada cap USD 2.00 yang diuji, cap lain cukup. Tahan call pertama USD 0.05 dan minta hold kedua USD 0.05. Counter provider bertambah satu untuk call pertama dan nol untuk call kedua. Penolakan tidak membuat receipt atau retry untuk call kedua. |
| D99 preflight resolver | Alias Executor/resolver dan evaluator berbeda tetapi family deployment sama. Ulang dengan family hilang dan belum terverifikasi pada masing-masing sisi. Setiap kasus ditolak sebelum paid call pertama dengan counter resolver 0 dan evaluator 0, stopped/config terlihat, Git/KB retained, tanpa attempt gagal baru, retry atau eskalasi. |
| D99 family berbeda dan retry | Family terverifikasi berbeda memberi satu dispatch resolver dan satu evaluator. Pada varian retry, evaluator pertama benar-benar dikirim dan gagal dengan grader error. Sebelum retry, ganti deployment sehingga family sama, hilang, atau belum terverifikasi. Counter resolver tetap 1 dan evaluator tetap 1. Retry evaluator yang ditolak menambah nol send, nol attempt gagal baru, nol retry lanjutan, dan nol eskalasi. Dengan family retry berbeda yang terverifikasi, counter evaluator menjadi tepat 2. |
| Receipt terlambat dan restart | Untuk resolver dan evaluator secara terpisah, tahan satu call yang sudah admitted, lalu berhenti atau interupsi sebelum respons. Counter untuk call itu tetap 1 setelah restart. Late receipt yang cocok, termasuk replay identik, memberi satu settlement kanonik dan nol send baru. Nol claim, worktree, publikasi, atau CAS baru. Stale outcome ditolak dan terminal tidak berubah. |
| Approval durable sebelum CAS | Gunakan identitas lokal yang sudah terdaftar, terautentikasi dan membawa approval Adhika. Verifikasi aktor dan waktu approval telah committed sebelum CAS ke tested SHA yang persis sama. Approval absen, aktor salah, atau tested SHA berubah memberi nol CAS. |
| Large gagal / budget stop | Large habis menghasilkan satu repair dan tidak promosi; refusal budget tidak retry/escalate, call baru nol, artifact/KB tetap. |
| Combined test gagal | Tested SHA kosong, target tetap. Dua half diuji dari SHA dasar, termasuk regresi di half kanan dan kasus dua cacat independen. |
| Drop dan reuse | Dependent transitif dikeluarkan; A tetap punya branch dan dipakai ulang; A sendiri tidak pernah promosi. Uji juga half lulus tapi gabungan gagal. |
| Stale tip / approval ditolak | Geser artifact atau target setelah tes; CAS/approval lama ditolak. Penolakan owner tidak mengubah target. Approval sah hanya untuk batch lengkap. |
| Takeover sebelum CAS | A stalled sebelum CAS, B mengambil fence dan menginterupsi parent, lalu A lanjut. Tolak setiap klaim atau efek ref stale. |
| Recovery efek ref | Setelah CAS sah dan crash, bukti efek mengizinkan satu acknowledgment tanpa CAS ulang. Ref yang digeser oleh aktor lain, termasuk ke SHA sama, tidak mengizinkan atribusi. |
| DAG dan closure | Urutan stabil, half dengan konteks gagal diuji dengan konteks saja, dan closure penuh tanpa pembeda menjadi tidak konklusif. |
| Restart mid-merge | Putus setelah merge checkpoint dan setelah perubahan ref sebelum commit DB; worker kedua tidak menulis paralel; hasil, repair, dan ledger tidak dobel; cleanup hanya milik batch. |

## Open questions

Tentukan mekanisme durable untuk bukti efek Git dan fence pada CAS. D106 telah menetapkan approval serta batas UI dan CLI.

## Unverified

**BLOCKED untuk aktivasi:** autentikasi approval, model resolver generik, durability produksi, korelasi receipt hilang, dan promosi produk pasca-crash belum dibuktikan pada baseline. Matriks di atas usulan; tidak dijalankan.
