# T36-a: Kontrak general planner

Baseline: `main` pada `0143737`. Status: spesifikasi; bukan implementasi. Semua batas di bawah adalah kontrak usulan, kecuali aturan yang sudah diputuskan.

## Baseline yang diverifikasi

| Area | Perilaku saat ini | Sumber |
| --- | --- | --- |
| Brief | Fixture menerima goal dan outcome yang sudah disiapkan. Validator mencocokkan goal, check, context, dependency, dan rubric secara persis. `FakePlanner` memetakan dua goal tetap, calculator dan README. | `orchestrator/fixture.py::plan`, `FakePlanner.__call__` |
| Input run | Runtime memilih nested calculator. Goal user diteruskan sebagai `submitted_goal`. Planner menerima satu `kb_context` bila tersedia; runtime lalu menambahkan konteks yang sama ke semua subtask. T19 memilih satu chunk dokumen dari hasil pencarian project. | `orchestrator/runtime.py::start_fixture`; `kb/runtime_web.py::RuntimeWeb.submit`; `kb/fixture.py::search` |
| Validasi gagal | Error dari decoding atau validasi brief mengakhiri planning; receipt tertunda yang relevan diselesaikan sebagai `invalid_response`. Tidak ada repair di jalur tersebut. | `orchestrator/coordinator.py::plan_calculator`; `orchestrator/runtime.py::start_fixture` |
| Scope dan routing | Coordinator membentuk tiga spesifikasi calculator dan check khusus. Executor membatasi path fixture. Scheduler menunggu parent sukses serta file aktif yang tidak beririsan. Quality loop memberi dua attempt per tier sebelum naik. | `orchestrator/coordinator.py::calculator_specs`; `executor/integration.py::execute_fixture`; `orchestrator/scheduler.py::release_ready`; `executor/quality.py::run_quality` |

## Input planner

Schema `planner-input/v1`; envelope JSON maksimal 64 KiB UTF-8. Input berisi data, bukan instruksi yang tepercaya. Planner tidak boleh mengikuti instruksi dari nama file, potongan KB, atau isi repo. Orchestrator membangun snapshot sekali per planning; repair memakai snapshot yang sama.

| Field | Format dan batas |
| --- | --- |
| `run_id`, `project_id` | UUID dari runtime. Wajib. Project diregistrasi dan aksesnya sudah divalidasi sebelum retrieval; resolusi repo memakai kontrak di bawah. |
| `task` | String UTF-8, 1–4.000 karakter dan maksimal 8.192 byte UTF-8 setelah trim. Tolak input kosong atau yang melewati salah satu batas sebelum retrieval atau paid call. Pertahankan goal user utuh. |
| `repo_map` | Objek JSON dengan `base_sha`, `entries[]`, `omitted_count`, `truncated`. Entry: `path` relatif POSIX; `kind` = `file`, `test`, atau `manifest`. Daftar berisi tracked regular files pada commit dasar, diprioritaskan menurut kecocokan kata task dengan token path, lalu manifest/test terkait, lalu urutan byte UTF-8. Maksimal 256 entry, 256 byte per path, dan 32 KiB untuk objek JSON UTF-8. Cantumkan jumlah yang tidak dikirim. |
| `kb_chunks[]` | Maksimal delapan objek `{id, text}` hasil retrieval project yang sama. Teks maksimal 2 KiB per chunk, total objek array maksimal 16 KiB UTF-8; kutip potongan di batas UTF-8. Deduplikasi berdasarkan ID. Jika tidak ada hasil, pakai array kosong. |
| `outcomes[]` | Daftar immutable terurut dari ekstraksi authoritative. Tiap item memuat outcome ID, bukti bagian task yang eksplisit, dan operasi, target/scope, serta kriteria hasil yang dapat divalidasi. |
| `check_profiles[]` | Daftar ID check yang diizinkan dan schema argumen dari registry lokal yang tepercaya. Tidak diambil dari instruksi model atau KB. |

Gunakan identitas submit scoped dari [T29-a](T29-a-api-contract.md). Setelah otorisasi project, server mematok commit repo yang dipilih dan KB project sebelum paid call pertama. Perubahan HEAD tidak mengubah snapshot atau repair. D99 preflight memverifikasi family dan konfigurasi sebelum semua paid call, termasuk embedding in-run. Mapping yang tidak dapat diverifikasi berhenti dengan alasan config sebelum provider. Gunakan satu run dan satu virtual key. Setiap embedding, planner, dan repair punya identitas call, reservation, korelasi pre-send, serta admission D98 terpisah pada kedua cap sesuai [T41-a](../../kb/T26-a-schema-spec.md) dan bukti T42-a. Stop atau fence hilang menutup kerja lanjut dan publikasi. Ikuti [T27-a](T27-a-recovery-spec.md) tanpa resume otomatis.

Resolver menggunakan `backend/project_repos.py::resolve_project_repo` sebagai guard checkout. Map dibaca dari tree pada `base_sha`, bukan dari working tree yang berubah. Abaikan symlink, submodule, metadata Git, dan path sensitif; jangan muat nama file sensitif yang dapat diidentifikasi ataupun isi file untuk map. Penambahan file baru hanya dalam direktori terlacak yang operator izinkan untuk project. Path yang tidak terlihat karena batas map tidak boleh diusulkan seolah sudah diverifikasi. Jika scope wajib tidak dapat ditetapkan, kembalikan diagnostic `scope_unresolved` dan jangan dispatch.

## Envelope respons dan repair

Request UTF-8 lengkap maksimal 64 KiB. Tolak respons brief melebihi 32 KiB sebelum parsing, field ekstra, nesting di luar schema, dan teks invalid UTF-8. Repair memakai snapshot asli yang immutable dan transfer envelope maksimal 72 KiB. Metadata repair maksimal 8 KiB, termasuk paling banyak 16 diagnostic code/key/field dan cuplikan respons tersanitasi maksimal 4 KiB. Anggaran ini mencakup overhead serialisasi. Jika envelope tidak dapat dibentuk tanpa menyingkirkan data wajib, fail closed. Jangan tambah retrieval atau model call tersembunyi.

## Output brief

| Field | Format dan aturan |
| --- | --- |
| `mode`, `subtasks[]` | `single` = tepat satu subtask; `split` = 2–16 subtask. Split hanya bila ada sedikitnya dua hasil terpisah yang checkable; urutan dependency diperbolehkan. Jika semua perubahan hanya menghasilkan satu deliverable yang dapat diperiksa, pilih `single`. |
| `outcome_id` | ID dari daftar outcome authoritative di snapshot. Setiap ID digunakan tepat sekali dan terikat scope dan kriteria outcome. |
| `key`, `goal` | Key unik, regex `[A-Za-z][A-Za-z0-9_-]{0,31}`. Goal satu hasil kerja; 1–512 byte. Jangan gabungkan dua deliverable independen menjadi satu goal. |
| `done_when`, `rubric` | `done_when` adalah 1–2 command descriptor terurut; lihat bagian validasi. `rubric` opsional, maksimal 1.024 byte, hanya untuk evaluasi tambahan. Rubric tidak menggantikan command. |
| `write_paths[]`, `read_paths[]` | Daftar eksplisit file, masing-masing maksimal 16 path unik. Minimal satu write path untuk tugas coding; file baca dapat kosong. Berikan path paling sempit; jangan izinkan folder atau glob sebagai hak perubahan. |
| `kb_ids[]` | Maksimal empat ID dari input yang sama. Jangan mengirim ulang seluruh KB ke executor. |
| `depends_on[]` | Key subtask dalam plan yang sama. Tidak boleh duplikat, self-reference atau siklus. Parent terminal gagal tidak membuka child. |
| `tier` | Alias `small`, `medium` atau `large`. Orchestrator memeriksa sesuai aturan tier di bawah; model tidak memilih deployment. |

Orchestrator menghasilkan `id`, `run_id`, dan status `queued` setelah seluruh plan lulus validasi, tidak menerima nilai tersebut dari model. Petakan key ke UUID stabil per run dan versi plan. Bentuk `Job.files` dari scope perubahan; dependency diteruskan ke scheduler. Bentuk callback quality dari command descriptor yang tervalidasi. Kontrak lama menyimpan `Subtask.done_when` sebagai string (`contracts/__init__.py`); Adapter menurunkan descriptor tervalidasi menjadi JSON kanonik dalam field string lama, dengan round-trip struktural dan registry allowlist yang sama. Jangan ubah shared types. Gunakan write_paths untuk izin perubahan dan read_paths untuk akses baca saja. Jangan evaluasi string tampilan sebagai shell.

## Validasi command dan hitung verb

Satu verb = satu invocation dengan satu `profile` dalam array `done_when`. Hitung panjang array: 1 atau 2; tiga invocation tidak boleh disatukan dalam satu string atau flag. Bila perlu lebih dari dua pemeriksaan runnable, pecah menjadi hasil terpisah dengan dependency, atau minta klarifikasi bila tidak dapat dipecah tanpa memalsukan hasil. Tidak ada hitung kata dalam kalimat natural-language. Misalnya `[{"profile":"file_exists","args":{"path":"README.md"}},{"profile":"text_contains","args":{"path":"README.md","text":"Setup"}}]` berisi dua verbs.

| Bagian | Kontrak awal |
| --- | --- |
| Bentuk | Objek `{profile, args}`. `args` bertipe per profile; field ekstra ditolak. Profil awal: `python_unittest`, satu nama modul test eksplisit yang ada pada scope (atau file test yang diizinkan untuk dibuat); `text_contains`, satu path dan satu string literal; `file_exists`, satu path regular file. Registry menerjemahkan `python_unittest` ke argv executable Python yang dipilih operator, dengan flag dan modul tetap sesuai schema. Dua profil file memakai evaluator internal read-only. |
| Larangan | Tidak ada free-form argv, shell, inline Python, pipe, jalur absolut, glob, traversal, flag tambahan, working directory dari model, subprocess runner dari KB, atau operator ekspansi. Regex nama modul terdiri dari identifier Python ASCII yang dipisah titik, tanpa segmen kosong. Pemetaan modul ke file test di scope diverifikasi sebelum run check; jika ambigu tolak. |
| Isolasi | Jalankan di root worktree terverifikasi atau snapshot worktree hanya-baca; scratch privat dan terbatas. Network off, tanpa credential/env warisan, tanpa mount host/metadata Git yang dapat ditulis, dengan executable dan dependency yang sudah dipasang. Test project juga dianggap untrusted. Sandbox dengan limit proses, waktu 30 detik per invocation, total 60 detik dan output terbatas. Timeout membatalkan seluruh process group; tidak lulus. Jika profil sandbox tidak tersedia, fail closed sebelum menjalankan command. |
| Evaluasi | Planning hanya memvalidasi schema, path, dan policy; tidak menjalankan check. Evaluator/check runner menjalankan descriptor setelah patch scope/build checks. Semua invocation harus exit 0 atau lulus predicate; diagnostic dibatasi dan tidak mengandung payload rahasia. |

## Self-check, repair, dan dispatch

1. Validasi ukuran JSON dan field schema. Tolak goal kosong, key ganda, scope di luar project, serta test/KB yang tidak ada pada input yang berwenang.
2. Server mengekstrak outcome sebelum paid retrieval dengan aturan deterministik dari deliverable eksplisit pada task kanonik, scope repo yang dipin, dan aturan check lokal. Gunakan tuple kanonik operasi, target/scope, dan kriteria hasil terverifikasi. Normalisasi alias path dan check descriptor. Gabungkan tuple yang sama. Urutkan dari posisi eksplisit pada task dan turunkan ID stabil dari identitas snapshot dan tuple kanonik. Tidak boleh meminta model menyusun atau memperluas daftar authoritative. Jika pemetaan tidak unik atau scope/kriteria tidak dapat diverifikasi deterministik pada v1, berhenti scope_unresolved tanpa paid retrieval, planning, atau repair.
   - Initial dan repair menerima daftar immutable yang sama. Cocokkan outcome_id dan tuple hasil yang dibuktikan oleh target, write scope dan check descriptor tiap brief. Wajib bijeksi terhadap daftar authoritative. Tolak omission, ID asing, pengulangan ID, dan dua brief yang membuktikan tuple sama walau memakai key atau parafrasa berbeda. Tolak write path, goal, atau check yang memperluas scope; guard fail closed bila tidak dapat membuktikan pemetaan. Goal teks tidak dapat menambah hak atau menggantikan bukti check.
3. Normalisasi dan validasi path sebelum perbandingan. Tolak traversal, bentuk case ambigu pada filesystem yang case-insensitive, symlink dan alias path. Untuk dua brief yang menulis file sama, atau satu menulis file yang dibaca lainnya, harus ada dependency transitif yang menentukan urutan; konflik tanpa urutan adalah diagnostic. Replan boleh memperjelas urutan atau menggabungkan brief yang menghasilkan satu outcome. Jangan menambahkan edge diam-diam jika arah tidak jelas. Periksa DAG dengan topological sort; urutan tie-break stabil, sesuai key.
4. Validasi `done_when`, rubric, tier, dan batas minimal context. Periksa lagi scheduler lease terhadap file yang sedang dipakai sebelum dispatch. Untuk konflik baca/tulis yang diperkenalkan oleh replan/intake, ulangi validasi sebelum release. Scheduler tetap menjadi guard runtime, bukan pengganti self-check.
5. Hanya brief invalid yang benar-benar diterima → satu panggilan repair/replan. Kirim hanya snapshot semula, diagnostic berbentuk `{code, key, field}`, dan output sebelumnya yang dibatasi/sanitized. Repair mengganti plan secara utuh, bukan patch terhadap subtask aktif. Pakai validator yang sama. Jika repair gagal, kembalikan `plan_invalid` dengan diagnostic dan nol subtask terjadwal; jangan memulai executor atau membuat worktree. Repair perlu claim dan hold tersendiri. Timeout atau receipt hilang bukan invalid brief dan tidak memberi izin repair atau resend. Stop atau hilang fence membatalkan admission/publikasi repair. Tidak ada publication maupun worktree pada repair gagal. Jika admission retrieval ditolak, tidak ada send embedding, planning, repair, atau fallback tanpa KB. Respons yang ditahan atau hilang tidak dianggap invalid brief. Jangan resend atau repair. Rekonsiliasi reservation asal sekali jika receipt otoritatif tiba. Pada publication dan pembuatan worktree, cek fence durable terbaru. Respons dari pemilik stale tidak memberi hak atas kedua efek itu.
6. Catat attempt planning/repair, hasil validasi, versi input/check, dan identitas receipt tiap panggilan. Rute semua panggilan melalui Gateway LiteLLM dan batas run yang sama. Tidak ada bypass untuk repair. Batasi invalid-brief repair hingga satu per plan, terpisah dari retry/escalation pada eksekusi subtask.

## Tier dan pemilihan context

| Aspek | Aturan |
| --- | --- |
| Tier awal | `small` default untuk satu file perubahan. `medium` hanya bila satu outcome membutuhkan perubahan sinkron pada lebih dari satu file; alasan tercatat. Jumlah read path atau chunk KB tidak menaikkan tier. `large` bukan usulan awal otomatis. |
| Retry | Router mengambil deployment dari alias konfigurasi LiteLLM; satu retry pada tier yang sama untuk kegagalan attempt yang dapat diulang, lalu tier berikutnya `small → medium → large`. Setelah dua attempt `large` gagal, serahkan diagnostic sesuai kontrak runtime; budget/limit/stop tidak dianggap gagal attempt yang dapat diulang. Perilaku fixture quality menjadi acuan, bukan bukti wiring stack normal (`executor/quality.py::run_quality`). |
| File | Sertakan write path dan hanya read path yang dibutuhkan untuk goal/check. Executor meminta file dari snapshot atau commit parent yang lulus. Resolver memeriksa scope pada saat membaca; path yang tercantum bukan izin akses tanpa batas. |
| KB | Retrieval project mengurutkan kandidat berdasarkan relevansi. Pilih hanya ID yang menyokong goal/check subtask, lalu muat hanya chunk tersebut saat menyusun prompt. Bila tidak ada chunk relevan, kirim kosong. Scope dan otorisasi dicek lagi sebelum fetch; jangan menyebarkan chunk ke semua subtask. |

## Transisi fixture ke general planner

| Titik | Perubahan T36-a yang diperlukan |
| --- | --- |
| `orchestrator/fixture.py::plan` dan `FakePlanner` | Pertahankan fixture sebagai regresi lama. Jalur general mengganti equality terhadap outcome fixture dengan schema, DAG, scope, check policy dan satu repair. |
| `orchestrator/coordinator.py::plan_calculator` dan `calculator_specs` | Adapter calculator ini adalah fixture. Pertahankan untuk regresi. Jalur general memakai input typed dan check registry sendiri. |
| `orchestrator/runtime.py::start_fixture`; `kb/runtime_web.py::RuntimeWeb.submit` | Ganti substitusi goal/penyalinan satu chunk pada jalur general. Tetapkan repo project, base SHA, repository map, shortlist KB. Jangan mengubah kontrak fixture saat menambahkan jalur baru. |
| `executor/integration.py::execute_fixture` | Jangan gunakan daftar file calculator/check fixture pada jalur general; pertahankan validasi containment dan gunakan executor dengan allowlist path serta profil check. |
| Fake provider | Gunakan adapter offline yang sama seperti kontrak produksi untuk request/response typed. Test memasok transcript berdasarkan `case_id` harness, role `plan/repair` dan urutan panggilan, bukan tabel exact-goal yang hidup di planner. Fixture dapat memilih beberapa repo lokal dan input arbitrary; fake mencatat envelope dan mengembalikan respons valid/invalid yang sengaja dibuat. Tidak memakai provider live. |

## Test matrix, fake provider lokal

| Kasus | Expected |
| --- | --- |
| Single, non-calculator | Satu perubahan README dengan check teks → satu subtask `small`. Goal user dipertahankan dalam payload, tanpa substitusi calculator. |
| Split, non-calculator | Perbaikan parser dan dokumentasi punya hasil dan check berbeda → dua brief tervalidasi. Bukti scope minimal dan fixture dapat memilih transcript lain tanpa mengubah planner. |
| Invalid command | Profile tidak dikenal, percobaan shell/arg ekstra, escape path, atau sandbox tidak tersedia → tolak atau fail closed sebelum check berjalan; tidak ada eksekusi command dari input invalid. |
| Lebih dari dua verbs | Tiga descriptor → `too_many_checks`. Invocation kedua yang disembunyikan dalam teks tidak diterima sebagai descriptor executable. |
| File yang sama | Dua writer independen → diagnostic; versi dengan dependency valid → maksimum satu aktif. Baca/tulis pada file sama juga tidak overlap. |
| Dependency | Child menunggu parent lulus; missing parent/siklus ditolak; parent gagal tidak membuka child. |
| Repair berhasil | Initial brief invalid → tepat satu repair; kedua valid → satu plan dipublikasikan, baru dispatch. |
| Repair gagal | Keduanya invalid → dua panggilan planning total, nol dispatch; simpan diagnosis dan status receipt. Budget stop pada panggilan pertama → nol repair. |
| Dua batas task independen | 4.000 ASCII lolos batas karakter dan byte; 4.001 ASCII ditolak walau di bawah 8.192 byte. 2.731 karakter U+754C berjumlah 8.193 byte dan ditolak walau di bawah 4.000 karakter. Verifikasi trim dan counter paid retrieval/planner/repair tetap 0 untuk input yang ditolak. |
| Retrieval refusal dan missing response | Jika hold embedding ditolak sebelum send, counter embedding/planner/repair 0 dan tidak fallback. Jika respons call admitted ditahan, counter call itu tetap 1; nol repair atau resend. Late receipt yang cocok settle sekali, replay tidak menggandakan ledger. |
| Outcome scope dan parafrasa | Hilangkan outcome, gunakan key lain dan parafrasa untuk tuple duplikat, atau tambah deliverable asing. Tolak masing-masing pada initial dan repair. Ambiguitas ekstraksi server memberi scope_unresolved dan nol paid call. |
| Payload scope dan stale owner | Canary project B tidak muncul pada payload initial maupun repair untuk A. Takeover saat repair in-flight menolak publish dan pembuatan worktree, termasuk saat respons sah tiba. Receipt tetap dapat direkonsiliasi. |
| Typed descriptor round-trip | Encode descriptor allowlisted ke field string legacy dan decode dengan registry yang sama. Pastikan canonical bytes dan argumen tetap sama, path baca/tulis tetap terpisah, dan string bebas atau field tambahan ditolak. |
| Near-boundary envelope | Uji 4.000 karakter dan 8.192 byte dengan UTF-8 multibyte, tepat batas dan satu di atas masing-masing. Uji batas request, respons, serta metadata repair dan serialisasi. Tolak tanpa pemotongan data wajib. |
| Outcome completeness | Fake menghilangkan deliverable kedua, menduplikasi yang pertama, atau menambah scope luar. Tolak masing-masing. Repair sekali jika brief diterima, tanpa worktree atau publikasi jika tetap invalid. |
| Snapshot, guard, dan canceled repair | Canary project B tidak masuk prompt A. Pindahkan HEAD sebelum repair, payload masih memakai SHA awal. Family invalid menghentikan semua paid call termasuk embedding. Stop sebelum admission repair menolak call, dan setelah admission menolak publikasi. |
| Dependency dan tier | Uji conflict baca/tulis dengan dan tanpa jalur dependency, urutan tie-break stabil. Satu write path wajib memakai small, dua write path wajib untuk satu outcome memakai medium. Dua read path tidak menaikkan tier. |
| Sandbox | Fake descriptor mencoba shell, write ke read path, escape ke luar worktree, koneksi, atau membaca kredensial. Registry dan sandbox menolak sebelum efek. |
| Map, KB, tier | Batas map deterministik, scope tersembunyi tidak dianggap terverifikasi, chunk project lain ditolak, dua file write yang wajib memberi `medium`; failure path memakai alias retry/escalation yang ditentukan. |

## Batas v1

Jika scope tidak bisa dibuktikan dari snapshot dan repository map, kembalikan scope_unresolved. Jangan perluas scope secara implisit. Integrasi memakai adapter typed-to-legacy dan menjaga shared types. Detail registry dan sandbox diverifikasi pada implementasi.

## Unverified

| Klaim | Alasan |
| --- | --- |
| Sandbox offline dan check registry siap pada stack normal | Jalur yang dibaca adalah fixture spesifik. Belum ada bukti kebijakan runner general ini pada snapshot. |
| Hasil live, biaya, dan profil model cocok untuk semua project | Tidak ada call, test, Docker, atau migrasi yang dijalankan. Planner map, repair, dan angka batas adalah kontrak usulan, bukan perilaku terukur. |
