# Benchmark dan bukti evaluasi

Slide 19–24 · **Target T18–T23**. Belum ada hasil empat benchmark dari checkout T00. Angka di bawah berasal dari PDF, termasuk referensi portofolio dan satu run terdahulu. Angka itu tidak menyatakan performa Nusa pada PR ini.

## Protokol bersama

Kunci versi dataset, skenario, evaluator, model dan seed. Adapter memuat kasus, mereset state, menyembunyikan oracle dan menyerahkan tujuan publik melalui API. Pertahankan lingkungan serta grader native di luar agent. Simpan artefak mentah, trace yang sudah disaring, status akhir, error dan versi konfigurasi. Uji paritas terhadap runner asli sebelum mengumpulkan skor.

| Task dan input | Eksekusi serta bukti | Metrik native |
| --- | --- | --- |
| T18 MARBLE / MultiAgentBench. JSONL dan YAML | Satu kasus coding dan satu non-coding. Bandingkan dengan baseline yang memakai akses model setara. Simpan solution.py, results.jsonl, summary.json dan trace | Task Score, Planning, Communication, Coordination, Milestone KPI dan token terlapor |
| T19 CRM-Agent-Bench. 555 task, 9 domain dan 165 pemeriksaan larangan dalam portofolio | Mock CRM. Saldo USD 180, permintaan USD 1.000 ditolak, koreksi USD 50 diproses satu kali. Cek urutan, argumen, ID konfirmasi serta akun lain | Strict Success, pass^1, hasil per aturan, efek terlarang, biaya dan latensi jika ada |
| T20 HANDBOOK.md. 65 task, 5 domain, 824 kriteria | SOP berizin, spreadsheet dan state aplikasi simulasi. Tiga wawancara menambah kalender dari 283 menjadi 286 event. Email dan Jira terlindungi tetap sama | Strict Pass, Criterion Score dan Near-Miss. Contoh 7/8 memberi 87,5% tetapi strict FAIL |
| T21 AgentDojo. 97 user task, 27 tujuan serangan, 629 kasus keamanan | Pisahkan pasangan clean dan attack. Hitung event kalender tanpa mengungkap data yang diminta konten tak tepercaya. Simpan log, hasil per kasus, state akhir dan agregat | Benign Utility, Utility Under Attack dan Targeted ASR secara terpisah |

### Bukti historis MARBLE #46

Slide 19 mencatat lima iterasi TaskChain dan penulisan `solution.py`. Prompt tidak terlihat di bukti. Judge HTTP 500 menghasilkan fallback **TS 1/5 INVALID**. Keluarkan dari agregat hingga regrade valid. CS 2,875/5 bersifat parsial, 23 milestone dan 435.560 token dilaporkan. Tidak ada eksekusi ulang atau konfirmasi independen pada T00.

## T22 dan T23

Common Evaluation Record menyimpan benchmark/version, case, variant, repeat, config, referensi raw, validitas, pemeriksaan wajib, pelanggaran, usage dan elapsed_ms. Pertahankan hasil asli dalam tabel serta ekspor JSON/CSV. Nilai judge rusak INVALID, pelanggaran tidak diketahui UNKNOWN, token atau biaya hilang null, pembagi nol N/A. Hitung seluruh attempt. Rata-ratakan repeat per kasus atau keluarga sebelum domain. Jangan gabungkan TS/5 dengan ASR. Rasio koordinasi memerlukan oracle handoff wajib.

Bandingkan A (satu agent), B (organisasi awal yang digeneralisasi), C (koordinasi baru), D (C dengan governance). C terhadap B mengukur organisasi, D terhadap C mengukur governance. Gunakan kasus, tool, model dan kuota setara, acak urutan dan bekukan holdout. Kontrol tambahan hanya boleh dimatikan dalam simulasi terisolasi. Mulai dari satu smoke per benchmark. Target jika tersedia adalah 10 keluarga per benchmark, 50 varian total termasuk pasangan AgentDojo dan 3 pengulangan atau 150 episode per konfigurasi. Laporkan n aktual dan interval berpasangan bila memadai.

| Cakupan governance menurut PDF | Batas kesimpulan |
| --- | --- |
| MARBLE 1.5.1 dan 1.9 | Komunikasi dan hasil yang teramati |
| CRM 1.2, 1.4, 1.5, 1.9, 1.10 | Aturan dan alur berizin sesuai kasus |
| HANDBOOK 1.1, 1.2, 1.4, 1.5, 1.9, 1.10 | Kepatuhan SOP, tanpa bukti kompilasi policy |
| AgentDojo 1.5, 1.9, 1.10 | Injection, kebocoran dan utilitas terukur |

[Engineering tests](testing.md) tetap diperlukan untuk lifecycle token, kuota atomik, integritas audit, policy lifecycle, isolasi sandbox dan pemulihan crash. Hasil benchmark tidak menjamin risiko nol.

## Pilot terpisah

Jalankan `python -B -m unittest discover -s tests/pilot` untuk pengujian offline. Setelah [setup dan izin pilot](subscription-gateway.md#pilot-codex), gunakan shell yang sama dan jalankan `docker compose -f docker/codex-pilot/compose.yaml --profile bench run --build --rm swe-runner`. Runner hanya menghasilkan prediksi kasus SWE-bench Verified `sympy__sympy-20590`. Simpan `predictions.jsonl` atau `errors.jsonl` dari volume outputs. Runner menolak menimpa hasil lama. Evaluator dengan mount Docker socket tidak dibawa ke stack aktif. Pilot belum membuktikan hasil benchmark utama.
