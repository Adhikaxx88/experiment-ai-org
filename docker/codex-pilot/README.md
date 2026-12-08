# Pilot Codex subscription + SWE-bench

Pilot ini jalan terpisah dari stack Nusagent. Tidak mengubah `compose.yaml` utama, database,
virtual key, native receipt, atau budget guard. Tidak ada fallback ke LiteLLM atau API key
untuk inference pilot. LangSmith bukan provider model; tracing-nya tidak dipakai pilot
dan tidak diaktifkan di stack utama secara default.

```text
curl atau SWE runner → POST /v1/responses → Codex CLI → ChatGPT plan
                              ↓
                         teks atau patch
                              ↓
                   JSONL → official SWE evaluator
```

Endpoint ini wrapper pribadi, bukan implementasi lengkap OpenAI Responses API.
Untuk chat ringan, tiap request berdiri sendiri. Untuk benchmark, runner memberikan issue
dan referensi checkout pinned; Codex diberi konteks source yang dibatasi dan menghasilkan
patch. Runner tidak menjalankan kode repo atau patch. Evaluator menjalankan test resmi
di Docker. Ini **baseline Codex**, bukan skor pipeline multi-agent Nusagent.
Pilot tidak memberi embeddings, harga per request, reservation/settlement, atau
jaminan hard cap USD. Penggunaan tunduk pada limit plan. Jangan sambungkan ke production
Gateway sebagai pengganti langsung.

## 1. Endpoint lokal

Perlu Docker Compose v2 dan persetujuan pemilik terpisah untuk login serta provider call.
Pakai Docker host yang dipercaya. Port dipublikasikan hanya di loopback. Jangan expose
server ke internet, membuka tunnel, atau membagikan token. Auth Codex disimpan di volume
khusus pilot; jangan pakai folder Codex utama, baca isinya, atau commit file login.
Jangan masukkan fixture yang berisi data privat tanpa izin.

Contoh dari root repo, shell POSIX (Linux/WSL):

```sh
umask 077
pilot_secret_dir="$(mktemp -d)"
export NUSA_CODEX_PILOT_TOKEN_PATH="$pilot_secret_dir/token"
python3 -c 'import secrets; print(secrets.token_hex(32))' >"$NUSA_CODEX_PILOT_TOKEN_PATH"
# The host directory stays private; different container UIDs need to read the bind-mounted file.
chmod 0644 "$NUSA_CODEX_PILOT_TOKEN_PATH"
p=docker/codex-pilot/compose.yaml
docker compose -f "$p" build codex-endpoint
docker compose -f "$p" run --rm --no-deps codex-endpoint codex login -c 'cli_auth_credentials_store="file"' --device-auth
docker compose -f "$p" up -d codex-endpoint
curl -fsS http://127.0.0.1:8788/health
```

Device login dilakukan pemilik akun secara interaktif. Jangan kirim kode login ke orang lain.
Health hanya memeriksa proses, bukan status login atau ketersediaan kuota.
Setelah login dan izin provider call:

```sh
curl --fail-with-body -sS http://127.0.0.1:8788/v1/responses \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $(cat "$NUSA_CODEX_PILOT_TOKEN_PATH")" \
  --data '{"input":"Jawab hanya: OK"}'
```

Respons sukses: `{id,status,output_text}`. Server memilih model/konfigurasi; request
tidak dapat memberikan API key atau override model. Error tidak boleh dianggap
hasil benchmark. Untuk memeriksa isolasi, kirim fakta dummy di satu request lalu tanya
di request berikutnya; jangan gunakan rahasia nyata sebagai data uji.
Referensi: [Codex non-interactive workflows](https://developers.openai.com/codex/noninteractive)
dan [Codex authentication](https://developers.openai.com/codex/auth).

## 2. Siapkan prediction untuk satu soal benign

Smoke dari snapshot resmi menggunakan SWE-bench **Verified**, bukan seluruh suite.
Instance awal `sympy__sympy-20590` adalah bug Symbolic Math. Tidak mengirim gold patch,
test patch, atau label gold ke Codex. Runner mengambil issue dan checkout public yang
dipin, lalu menyimpan patch sebagai prediction untuk evaluator resmi.

```sh
docker compose -f "$p" --profile bench run --build --rm swe-runner
```

Simpan log setiap percobaan sebelum menjalankan ulang. Runner menolak menimpa berkas hasil;
gunakan direktori output baru atau volume hasil pilot yang baru setelah menyalin hasil lama.
Runner menulis hasil ke volume `nusa-codex-pilot_outputs`: `predictions.jsonl` untuk
patch, `errors.jsonl` untuk diagnosis ringkas. No-patch/invalid patch bukan keberhasilan.
Satu instance tidak cukup untuk mengukur kemampuan generalisasi. Tambah soal hanya
setelah review allowlist, konteks source, dan biaya/kuota. Gunakan satu worker dulu.

## 3. Nilai patch dengan evaluator resmi

**Gunakan daemon Docker disposable yang khusus untuk evaluasi kode publik.** Akses
socket memberi kontrol luas atas daemon. Jangan arahkan ke daemon produksi atau laptop
utama yang punya volume/credential penting. Evaluator tidak menerima mount auth Codex
atau token endpoint. Jangan jalankan evaluasi untuk repo sensitif. Siapkan socket daemon
isolasi yang bisa diakses oleh evaluator; Docker-in-Docker atau remote daemon memerlukan
setup tersendiri. Jangan menampilkan Docker TCP socket tanpa autentikasi.

```sh
export NUSA_SWE_DOCKER_SOCKET=/absolute/path/to/disposable-daemon.sock
docker compose -f docker/codex-pilot/evaluator.compose.yaml run --build --rm swe-evaluator \
  --dataset_name princeton-nlp/SWE-bench_Verified --split test \
  --predictions_path /outputs/predictions.jsonl --instance_ids sympy__sympy-20590 \
  --max_workers 1 --run_id codex-pilot-001
```

Pakai `run_id` baru untuk patch baru agar evaluator tidak memakai cache hasil lama.
Baca laporan resmi, termasuk apakah regression tests tetap lulus. Jika evaluator gagal
membangun image atau menerapkan patch, jangan melaporkannya sebagai solved.
Sumber: [official evaluation guide](https://www.swebench.com/SWE-bench/guides/evaluation/).

Setelah selesai, `docker compose -f "$p" stop` menyetop pilot tanpa menghapus volume.
Simpan output yang dibutuhkan sebelum membersihkan volume pilot. Jangan jalankan operasi
cleanup terhadap project `nusa` utama.

## Sebelum dipakai sebagai provider Nusagent

Wiring planner/executor/evaluator multi-agent dan lifecycle run tetap pekerjaan
terpisah. Jika Codex akan dipakai menggantikan LiteLLM, tentukan pengganti embeddings,
metrik biaya, limit dan accounting, serta perilaku timeout/rekonsiliasi sebelum rollout.
Jangan perlakukan metrik dari baseline ini sebagai pengujian jalur multi-agent atau
bukti bahwa hard cap production telah dipertahankan.
