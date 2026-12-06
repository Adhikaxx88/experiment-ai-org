# T34-a: spesifikasi watchdog independen

Baseline: `main` pada `0143737`. Bagian “Kondisi pada baseline” mencatat perilaku yang dibaca dari source. Bagian lain adalah kontrak implementasi, bukan fitur yang sudah berjalan. Pengujian hanya untuk local fake provider.

## Kondisi pada baseline

| Area | Perilaku saat ini | Bukti |
| --- | --- | --- |
| Watchdog | Menyimpan clock, progress unik, serta streak. Threshold diperiksa hanya saat `poll()` dipanggil. | `control/t16.py::Watchdog`; `control/test_t16.py` menggerakkan clock dan memanggil poll secara eksplisit. |
| Wiring | Watchdog disimpan di thread-local per attempt. Runtime memanggilnya dari hook dan mengubah `WatchdogExpired` menjadi `ProposalError` di batas attempt. | `orchestrator/runtime.py::RunBoundary.attempt`, `poll`, `_executor_with_hooks`; `orchestrator/test_runtime.py`. |
| Eksekusi | Hook memeriksa sebelum call/tool. Receipt, commit dan check yang berhasil menjadi event progress. Hook tidak dapat memutus synchronous call yang belum kembali. | `executor/integration.py::execute_fixture` (helper `call`, `propose`, `checked`); `gateway/transport.py::RunTransport.__call__`; `gateway/budget.py::GatewayBudget._post`. |
| Quality loop | Dua attempt per tier. `ProposalError` masuk jalur gagal; budget stop tidak. `grader_error` memiliki retry evaluator tersendiri. | `executor/quality.py::run_quality`; `executor/integration.py::evaluate`; `executor/test_quality.py`. |
| Limit dan stop | Default model 40, tool 100. Batas dicek sebelum dispatch. Stop sekarang kooperatif; pekerjaan yang sudah admitted dapat drain. | `orchestrator/runtime_settings.py::CallLimits`; `control/t16.py::RunControl.dispatch`; `orchestrator/runtime.py::RunBoundary.admit`; `orchestrator/test_runtime.py` dan `orchestrator/test_runtime_dispatch.py`. |
| Runner | Jalur kalkulator yang terpisah memanggil `agent.invoke` sinkron; timeout per request bukan supervisor attempt. | `executor/runner.py::run_subtask`. |

## Desain monitor

| Opsi | Keuntungan | Batas |
| --- | --- | --- |
| Thread terpisah | Perubahan kecil untuk loop pemeriksa. | Tidak bisa mematikan thread Python yang sedang blocking dengan aman. |
| Async task | Cancellation terstruktur untuk I/O async. | Call sinkron yang dibaca pada baseline memerlukan adaptor. Cancellation lokal bukan bukti upstream berhenti. |
| Supervisor terpisah dari worker process | Timer tetap berjalan ketika worker blocking. Supervisor bisa menghentikan process group milik attempt. | Perlu IPC, fencing, ownership worktree, dan cleanup lintas platform. |

Rekomendasi: supervisor menjalankan checker independen; tiap attempt yang dapat blocking berjalan dalam worker process terisolasi, dengan proses tool turunannya dalam process group/job yang sama. Checker hanya memakai code, bukan model. Gunakan registry supervisor per `(run_id, subtask_id, attempt_id, generation)`. Daftarkan attempt sebelum dispatch pertama. Jangan menyimpan watchdog di thread-local saja. Checker tidak menunggu worker, Git operation yang blocking, atau provider. Isolasi sampling yang berpotensi blocking; deadline sampel tidak menggeser tick.

## Pengukuran dan threshold

| Sinyal | Pengukuran | Bukan progress |
| --- | --- | --- |
| Perubahan file worktree | Fingerprint perubahan aktual file yang diizinkan: status/path relatif terurut dan hash isi untuk perubahan staged, unstaged, dan file baru. Batas ukuran/path dan waktu baca; jangan catat isi. | mtime, log, file sementara, perubahan di luar scope, kembali ke fingerprint yang sudah dilihat pada attempt. |
| Git commit | Bandingkan commit SHA dan tree pada ref/worktree yang dipatok untuk attempt. Cocokkan ownership dan generation. | Membuat ulang commit dengan tree sama, mengamati ref luar attempt, atau replay event. |
| Output tool inkremental | Terima milestone baru dari hook tool tepercaya dan generation aktif, dengan identitas langkah dan perubahan hasil yang dapat diverifikasi. | Heartbeat, chunk berulang, string bebas, dan generation lama. |
| Receipt | Hitung ID provider unik yang direkam oleh accounting untuk attempt dan call generation yang sama. ID dan korelasi saja; tidak ada credential atau isi respons dalam log watchdog. | Counter global, penulisan ulang receipt lama, atau receipt dari attempt lain. |
| Named checkpoint | Event terstruktur dari runner: nama tahap, scope attempt, dan transisi state yang diizinkan. Contoh: proposal diterima, patch scope lolos, build/lint lolos, done_when lolos, regression lolos, evaluator selesai. | Heartbeat, pengulangan tahap tanpa transisi baru, string bebas dari model/tool. |

Ambil baseline sebelum kerja. Watchdog membaca monotonic clock yang dapat diinjeksi dan memiliki jadwal fixed-rate: pertama pada `t0 + 15s`, lalu satu pemeriksaan per interval nyata. Akses baca gagal/timed out tidak memberi progress; catat diagnostic, jangan menganggap perubahan terjadi. Pada setiap progress baru, update `last_progress` dan reset streak; interval berisi progress tidak menjadi bad check. Tanpa progress, tambah streak satu. Setelah memproses progress yang timestamp-nya tidak melewati deadline, gagalkan attempt di tick pertama jika `now - last_progress >= 180s` **atau** `bad_checks >= 10`. Dengan pemeriksaan teratur, 10 tick tanpa perubahan mencapai 150 detik, sebelum 180 detik. Deadline 180 tetap berlaku saat sampling terlambat; jangan menambah streak lewat tick fiktif. Jika kedua threshold terjadi pada tick yang sama, simpan `no_progress` sebagai alasan utama. Hanya satu keputusan interrupt per generation.

## Interrupt, quality loop, dan stop

| Kejadian | Perilaku wajib |
| --- | --- |
| Watchdog expiration | Atomic seal untuk generation: tutup admission attempt, tandai `watchdog_expired` dengan alasannya, minta cancel, dan tolak event/output yang terlambat untuk hasil attempt. Jangan ubah ini menjadi budget stop atau evaluator `grader_error`. |
| Model call blocking | Jika transport mendukungnya, minta cancellation dan tutup response/socket lokal. Terapkan deadline transport. Jika worker belum berhenti setelah grace period, terminate lalu kill worker group dan reap. Melepas client tidak membuktikan provider batal atau tidak menagih. |
| Tool call blocking | Jalankan tool yang bisa blocking dalam group/job terisolasi. Kirim cooperative cancel jika ada, lalu terminate/kill group setelah grace period. Verifikasi worker dan turunannya sudah berhenti sebelum reusing worktree. Jangan kill proses yang bukan milik attempt. |
| Handoff ke retry | Supervisor menghasilkan satu kegagalan attempt bertipe watchdog. Quality loop menerima failure di luar parser evaluator (misalnya exception yang diterjemahkan menjadi `ProposalError` di boundary, bukan di evaluator). Total dua attempt per tier: awal dan satu retry; kegagalan kedua → tier berikutnya. Jika large habis, laporkan kegagalan lewat jalur exhaustion yang sama. Hanya pemilik live dengan fence sah boleh menjalankan ladder. Reap atau karantina generation lama secara aman sebelum claim yang baru. Gunakan generation, clock dan hold baru di bawah fence dan kedua cap. |
| Stop budget, limit, user, config | Tutup admission dan pertahankan alasan stop yang durable. Jangan kategorikan sebagai failure retry atau eskalasi tier. Receipt yang sudah admitted boleh settle sekali. |
| Manual stop | Bisa dipicu saat planning, tool, evaluator, atau drain. Kunci keputusan run: tutup admission segera, batalkan worker yang masih aktif dengan prosedur di atas, jangan retry/escalate. Kembalikan `stopped, user` dan pertahankan branch serta KB. |
| Model/tool cap | Hitung call yang admitted secara atomik di level run, termasuk retry dan evaluator; dedup dengan identitas call. Tolak call ke-41 atau ke-101 pada default sebelum dispatch; jalur run `stopped, limit`, tanpa retry/escalate. Laporkan jenis dan batas yang ditolak ke user. |
| Race | Serialize stop dan failure dengan lock/state run. Stop run yang sudah durably dilatch menutup semua admission walaupun callback watchdog datang sesudahnya. Recheck latch sebelum retry. Jangan mengganti stop reason terminal yang sudah diputuskan. |

Checkpoint yang tidak sempat lewat tidak diperlukan untuk melakukan interrupt. Simpan artefak yang sudah committed; lindungi worktree berisi perubahan parsial sampai inventory selesai. Jangan publish candidate yang gagal atau menerima status passed hanya karena callback lama kembali. Hentikan process group, baru periksa worktree; jangan pakai force-clean untuk menutupi kerusakan. Jika ownership/cancellation tidak dapat dibuktikan, karantina worktree tersebut, blokir penggunaan ulang, dan laporkan.

### D99 guard konfigurasi

Sebelum paid call pertama, verifikasi D99 dari katalog Gateway yang berlaku, termasuk bila call pertama berupa embedding. Sebelum setiap dispatch evaluator, termasuk retry grader dan evaluator pada attempt watchdog baru, cocokkan family deployment Executor atau resolver aktual dengan family deployment evaluator aktual. Gunakan metadata family terverifikasi dari katalog terkini dan scope deployment yang benar. Alias berbeda tidak membuat family berbeda. Family sama, hilang, atau belum terverifikasi menghasilkan stopped/config yang terlihat. Pertahankan artefak dan KB. Tolak send yang terdampak tanpa menambah failed attempt, retry, atau eskalasi. Hasil attempt yang sudah tercatat tetap utuh.

### Budget reservation dan korelasi

- Gunakan [T41-a](../../kb/T26-a-schema-spec.md) dan bukti lokal T42-a pada LiteLLM v1.110.2. Commit identitas call/reservation sebelum send. Untuk generation dan embeddings gunakan UUID pre-send di header x-litellm-call-id dan lookup native dari proxy DB dengan hash run key dan litellm_call_id. Simpan native request_id sebagai identitas receipt terpisah. Baseline fixture hanya membaca ID respons dan tidak membuktikan jalur normal.
- Validasi fence, batas model/tool, dan kedua cap D98 sebelum setiap claim/send. Jika ada retry kualitas yang sah, claim dan hold baru hanya sesudah reap atau karantina aman. Gunakan run key yang sama. Receipt otoritatif settle sekali pada call awal, walau hasil attempt ditolak atau run terminal. Closure attempt tidak membuat biaya nol. Simpan jalur audit generation, call ID, reservation UUID dan key hash hingga request_id receipt otoritatif dan baris ledger kanonik gateway_t09.attempts yang sama. Late receipt dapat settle, tetapi late event tidak dapat menandai attempt stale lulus atau menerbitkan Git/KB.
- Hold yang ambigu tetap dihitung pada kedua cap dan dibawa ke window berikut. Release hanya dengan bukti otoritatif. Default alert satu jam dapat diatur dan tidak melepas exposure. Hanya operator lokal yang ditunjuk dapat membukukan write-off penuh dengan audit. Tampilkan alert dan pembukuan dalam hasil run. Release dan write-off mempunyai bukti audit immutable yang terikat pada reservation, scope, window asal dan nilai hold penuh. Tolak keputusan operator yang tidak ditunjuk tanpa mutasi. Late receipt mengganti charge efektif sekali dalam window write-off asal dan seumur run sesuai T41-a tanpa biaya kedua atau kredit di window berikut. Tampilkan alert dan status pembukuan lewat [hasil terminal T29-a](T29-a-api-contract.md) tanpa memulai ulang progress.

## Konfigurasi dan restart

Nama key berikut merupakan kontrak usulan, bukan setting yang sudah tersedia.

| Key | Default / aturan |
| --- | --- |
| `watchdog.check_interval_seconds` | 15; aturan deck pada operasi normal. |
| `watchdog.no_progress_seconds` | 180; aturan deck pada operasi normal. |
| `watchdog.max_bad_checks` | 10; aturan deck pada operasi normal. |
| `watchdog.cancel_grace_seconds` | 5 sebagai default usulan; positif dan terbatas. |
| `runtime.model_call_limit` / `runtime.tool_call_limit` | 40 / 100; nonnegative integer; 0 menolak call pertama. |
| `runtime.worker_cancel_mode` | Default usulan `process_group`. Mode yang tidak dapat menginterupsi blocking call jangan dilabeli memenuhi acceptance. |

Snapshot konfigurasi saat run dibuat. Tolak konfigurasi invalid sebelum kerja. Inject clock dan scheduler timer pada test, bukan mengganti aturan produksi. Catat run/attempt/call identity, generation, last-progress milestone (UTC untuk audit), state cancel, stop reason, percobaan, snapshot limit/counter, resource ownership, dan referensi reservation/receipt secara durable. Nilai monotonic dari proses lama tidak dipakai ulang.

Kehilangan proses atau otoritas memfence generation lama. Ikuti [T27-a](T27-a-recovery-spec.md). Finalisasi terminal interrupted dengan stop_reason null dan pertahankan artefak di volume project sampai cleanup disetujui. Nol send, attempt, atau merge baru dan tanpa resume otomatis. Stale generation tidak dapat menerbitkan hasil Git/KB. Reconciler dengan otoritas baru dapat settle receipt yang sudah admitted tepat sekali tanpa mengubah outcome terminal. Restart tidak mengulangi send atau menganggap hold yang ambigu bebas.

## Test matrix (future, local fake provider)

| Kasus | Bukti yang harus dilihat |
| --- | --- |
| 3 menit tanpa progress | Jam injeksi melompat melewati batas dengan kurang dari 10 sampel nyata. Satu expiration `no_progress`. |
| 10 bad checks | Tick 1–9 tidak gagal. Tick 10 di 150 detik gagal `bad_checks`. Panggilan poll tambahan tidak menambah streak. |
| Progress/reset | Diff baru, commit tree baru, receipt unik, atau checkpoint baru mereset timer/streak. Event duplikat, heartbeat dan mtime saja tidak. |
| Model hung | Fake menerima request lalu sengaja menahan respons. Checker tetap jalan tanpa checkpoint worker; supervisor cancel/kill dan reap; status exposure tetap pending sampai bukti settle/release. Receipt terlambat settle sekali, tidak diterima sebagai hasil attempt lama. |
| Tool hung | Tool dan child yang ditahan berhenti setelah grace. Tidak ada retry berbarengan pada worktree yang sama. |
| Evaluator hung | Interrupt menghasilkan attempt failure, bukan `grader_error`; quality mengulang satu kali di tier yang sama, lalu naik tier bila kembali gagal. |
| Manual stop saat hung | Tampilan/hasil `stopped, user`; nol retry/escalation; branch dan KB tetap; accounting tetap direkonsiliasi. |
| Limit model | Dengan konfigurasi D99 valid dan cap lain mencukupi, 40 call model diterima. Call ke-41 memberi counter provider tambahan 0 dan stopped/limit. |
| Limit tool | Jalankan 100 callback tool sungguhan yang admitted. Callback ke-101 tidak masuk tool (counter tetap 100), meski model cap belum habis. Hasil stopped/limit. |
| D99 preflight | Pada fixture evaluator dengan alias berbeda tetapi family sama, family hilang, atau family belum terverifikasi pada masing-masing sisi, counter seluruh model 0, termasuk embedding. Status stopped/config, Git/KB retained, failed attempt tambahan/retry/eskalasi 0. |
| D99 evaluator dan retry | Family berbeda terverifikasi memberi satu proposal dan satu evaluator yang benar-benar dikirim. Setelah satu evaluator admitted gagal pada varian grader atau watchdog, uji ulang katalog sebelum evaluator berikutnya. Jika capability berubah menjadi family sama, hilang, atau belum terverifikasi, counter evaluator tetap 1 dan evaluator yang ditolak menambah 0 send, 0 failed attempt dan 0 eskalasi. Hitung per role, terpisah dari proposal pada attempt watchdog yang sah. Jika family berikutnya berbeda dan valid, counter evaluator menjadi 2. |
| Audit dan terminal result | Coba release tanpa bukti immutable dan write-off oleh operator tanpa izin, keduanya menolak tanpa perubahan exposure. Operator yang ditunjuk membukukan hold penuh sekali; alert dan pembukuan muncul pada result tanpa progress restart. Saat rollover, receipt otoritatif mengganti charge itu sekali dalam window write-off asal dan seumur run. Replay tidak menambah ledger. |
| Stale receipt dan output | Cocokkan generation, reservation dan native receipt ke satu ledger kanonik. Setelah takeover, late event tidak menandai attempt lama lulus dan tidak menulis Git/KB. Receipt otoritatif tetap settle sekali. |
| Hook terblokir | Tahan hook terpisah dari tool/provider. Checker tetap memenuhi deadline. Output bertambah dari hook tepercaya memberi progress, tetapi heartbeat, pengulangan, dan generation lama tidak. |
| Kedua cap dan stop race | Uji run cap dan aggregate cap secara terpisah. Stop budget/limit/user/config menang sebelum retry, tanpa send baru. |
| Restart setelah send | Untuk generation dan embedding, tahan respons lalu restart. Terminal interrupted menolak semua publikasi Git/KB stale. Late receipt settle tepat sekali. Row absen mempertahankan hold meski rollover dan lewat ambang alert. |
| Restart dan crash gap | Simulasikan mati setelah send tetapi sebelum respons, serta setelah cancel tetapi sebelum ledger update. Startup fence attempt lama, tidak resend, tidak menggandakan charge, dan melaporkan exposure yang tidak terbukti. |

## Open questions

| Pertanyaan | Opsi A | Opsi B | Rekomendasi |
| --- | --- | --- | --- |
| Jalur eksekusi pertama untuk cancellation yang dapat dibuktikan? | Supervisor dengan process group/job untuk worker attempt dan tool. | Migrasi transport dan tool ke async cancellation; isolate operasi sinkron yang tersisa. | A. Baseline yang ditinjau sinkron. Verifikasi process tree Linux Compose dan cleanup sebelum menyebut jalur ini siap. |

## Unverified

- T42-a membuktikan lookup lokal pada proxy pin. Wiring produksi dan integrasi watchdog dengan reconciliation belum diuji di sini.
- Efek upstream cancellation, fitur process-group/job per platform, dan restart dengan worker orphan belum dijalankan; desain memerlukan acceptance di atas (`gateway/budget.py::_post`; `executor/runner.py::run_subtask`).
- Konfigurasi runtime produksi dan durable cross-restart watchdog tidak ditemukan di jalur yang ditinjau. Default fixture bukan bukti wiring normal (`orchestrator/runtime_settings.py`; `orchestrator/runtime.py::start_fixture`).
