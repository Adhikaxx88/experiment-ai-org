# Subscription Gateway

Slide 07–08 · [Batas layanan](architecture.md) · [Kuota dan keamanan tindakan](ai-governance.md)

## Codex HTTP Bridge

**T06.** Service Go `subscription-gateway` memasang handler job pada port internal 1589. Default Compose tetap offline dan tidak memasang kredensial; mode live hanya opt-in setelah otorisasi.

**Adapter yang dipertahankan dari T00.** [Bridge Python](../gateway/codex_bridge/server.py) berjalan opsional di loopback port 8788, terpisah dari Compose root. `GET /health` memeriksa proses saja. `POST /v1/responses` membutuhkan Bearer token internal, JSON hanya dengan kolom `input` berupa teks yang tidak kosong. Respons sukses berisi `id`, `status` dan `output_text`. Satu slot per proses, sesi sementara, sandbox read-only dan child timeout 180 detik secara default. Batas body 65.536 byte. Error autentikasi service 401, field tambahan 400, sibuk 429 (`gateway_busy`), login tidak siap 503 dan timeout 504.

**Batas.** Bridge memakai output pesan terakhir dari CLI. Ia belum menyediakan API jobs Go, ledger target atau evaluasi end-to-end. Tidak ada fallback provider API key. Gunakan hanya setelah izin login, hak paket dan penggunaan data dikonfirmasi. Jangan menyalin sesi pribadi.

### Setup opt-in di Linux atau WSL

Dari root, dalam satu shell POSIX di host tepercaya. Validasi config lulus. Build image, startup Docker dan login CLI belum diuji di lingkungan T00. Token service terpisah dari login ChatGPT. Direktori sementara privat berada di luar repo. File bind harus terbaca UID container. Simpan hanya selama diperlukan.

```sh
umask 077
bridge_dir="$(mktemp -d)"
export NUSA_CODEX_BRIDGE_TOKEN_PATH="$bridge_dir/token"
python -c 'import secrets; print(secrets.token_hex(32))' > "$NUSA_CODEX_BRIDGE_TOKEN_PATH"
chmod 0644 "$NUSA_CODEX_BRIDGE_TOKEN_PATH"
p=docker/codex-bridge/compose.yaml
docker compose -f "$p" config --quiet
docker compose -f "$p" build codex-endpoint
docker compose -f "$p" run --rm --no-deps codex-endpoint codex login -c 'cli_auth_credentials_store="file"' --device-auth
docker compose -f "$p" up -d --wait codex-endpoint
curl -fsS http://127.0.0.1:8788/health
```

Pemilik menyelesaikan login interaktif sendiri. Gunakan volume `codex_home` khusus bridge. Jangan bagikan kode login atau memasang profil pribadi. Jika opsi CLI tidak didukung, tahan smoke. Volume ini terikat ke project Compose baru. Lakukan login khusus, tanpa memasang volume sesi lain. Panggilan live memerlukan approval penggunaan model. Sesudah selesai, jalankan `docker compose -f "$p" stop`. Cabut sesi dan rotasi token saat akses berakhir.

## Target T06–T07

1. Broker mengautentikasi layanan ke gateway lokal. `POST /v1/jobs` membawa request_id, run_id, alias provider/model, prompt yang diizinkan, schema, timeout dan batas output. `GET /jobs/{id}` pada prefix versi membaca status. Operasi cancel menghentikan proses child.
2. Lock baris run dan reservasi berdasarkan request_id unik **sebelum** dispatch, termasuk judge dan retry. Jika 8 slot terpakai dan 1 sudah direservasi dari 10, hanya satu permintaan paralel dapat mengambil slot tersisa. Batas request internal terpisah dari batas belanja bisnis.
3. Periksa alias, lease, deadline, konkurensi dan batas output. Go memakai CommandContext, argumen tetap, stdin, cwd terbatas dan sesi resmi `codex exec --json`. Batasi satu job per akun. Tidak ada rotasi akun, ekstraksi OAuth, pembelian tambahan otomatis atau bypass kuota.
4. Kembalikan job_id, status, output, model/session yang aman, durasi, usage jika tersedia dan error. Validasi JSON. Login bermasalah memerlukan otorisasi ulang. Hormati 429. Error bridge 5xx dan keluaran rusak tidak menghasilkan skor sah.
5. Settle berdasarkan receipt. Timeout setelah dispatch tetap mengonsumsi slot sampai rekonsiliasi. Catat token yang tidak dilaporkan sebagai null dan biaya langganan per call sebagai N/A. Replay tidak boleh membuat dispatch baru.

CLI terautentikasi berada di gateway atau host berizin. Worker tidak memegang kredensial. Akses jaringan gateway dibatasi ke provider, tool dinonaktifkan atau harus lolos uji sandbox. T06 dibatasi pada Codex CLI saja; tidak ada adapter Claude Code, Antigravity, atau fallback LiteLLM/API key.

## Integrasi T06 — PENDING MANUAL VERIFICATION

Core awal PR #15 berbasis `develop@25b04b7` (T05 PR #14 merged); follow-up menambahkan entrypoint Go, image dan konfigurasi, reservation journal, client internal serta validasi evaluator. [Kontrak API](api-contracts.md#draft-kontrak-internal-t06) menjelaskan status job. PR #17 merged ke `develop` pada 13 Desember 2026, 10:21 WIB (`b08e0f7ff16b03ba0a95752b7a24c46a86ccd3a5`). [CI 49059559217](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49059559217) SUCCESS pada head `3adaa70fd9414c428a9282a18858c96d62f1df63`, dengan checkout merge PR `64b27ea` terhadap base `f41e04c12d750717ad26de67d49ec8d564b94061`. GitHub compare head → merge commit: 0 file berbeda; merge commit merupakan ancestor develop. Fake CLI acceptance dan full regression telah lulus; live smoke belum dijalankan. Bukti ini berlaku untuk snapshot T06 yang diuji, bukan pengesahan otomatis perubahan task berikutnya.

- [Image](../docker/subscription-gateway.Dockerfile) mematok official `@openai/codex@0.172.0`, UID 65532, default read-only root; default network provider internal. `/ready` menunjukkan `execution: disabled` atau `configured`; keduanya hanya readiness infrastruktur, bukan bukti login/inference.
- Live menggunakan [overlay terpisah](../compose.codex.yaml), hanya setelah izin penggunaan langganan, data dan egress. Gateway sendiri mendapat profil auth khusus dan journal privat. Service bearer token berbeda dari credential ChatGPT, hanya gateway dan Broker tepercaya. Broker produk belum melakukan dispatch; client Go siap untuk integrasi T07/T10 tanpa route worker baru.
- Durable reservation journal menyimpan SHA-256 request dan metadata job sebelum eksekusi; maksimum 1024 reservation. Hanya satu proses dengan volume tersebut. Setelah restart, replay mengembalikan job ID semula dengan `job_result_unavailable_after_restart` tanpa panggilan baru. Result lama sengaja tidak dipersist di gateway; jangan jadikan skor atau retry otomatis. T07 menyelesaikan rekonsiliasi. Jangan hapus journal secara otomatis.
- JSON Schema hanya subset ketat. `EvaluatorJSON` menolak job tidak completed, hasil rusak atau binding output tidak cocok. Native grader belum ada (T18–T23); error wajib INVALID, bukan fallback score. `/v1/chat/completions` dan `/v1/responses` tidak diimplementasikan pada service Go; benchmark memakai kontrak jobs dulu. Bridge Python T00 tetap hanya fixture/opsional, bukan fallback.

### Setup live T06 (izin terpisah)

Gunakan satu host Linux/WSL yang sudah dikonfigurasi secara independen untuk egress hanya ke endpoint resmi Codex yang diizinkan. Docker network eksternal sendiri tidak membuat allowlist; jangan aktifkan overlay pada network tanpa firewall/proxy yang telah diverifikasi. Jangan menyalin profil personal, menjalankan dua gateway pada satu akun, atau memakai overlay dev bersamaan.

Siapkan `NUSA_CODEX_EGRESS_NETWORK` (nama network yang sudah dibatasi), `NUSA_CODEX_MODELS` (JSON alias ke model yang diizinkan), dan `NUSA_GATEWAY_TOKEN_PATH` (file token acak 32–256 karakter ASCII di luar repo, readable UID 65532, direktori induk privat). Inisialisasi root seperti [konfigurasi](configuration.md). Setelah izin live diberikan, jalankan:

```sh
docker compose -f compose.yaml -f compose.codex.yaml config --quiet
docker compose -f compose.yaml -f compose.codex.yaml build subscription-gateway
docker compose -f compose.yaml -f compose.codex.yaml stop subscription-gateway
docker compose -f compose.yaml -f compose.codex.yaml run --rm --no-deps --entrypoint codex subscription-gateway login -c 'forced_login_method="chatgpt"' -c 'cli_auth_credentials_store="file"' --device-auth
docker compose -f compose.yaml -f compose.codex.yaml up -d --wait subscription-gateway
```

Login dilakukan owner sendiri. Jangan kirim auth.json atau output login ke chat, worker, repo, atau log. Jangan menjalankan inference tanpa izin terpisah. [Checklist T06](manual-verification.md#t06--subscription-gateway) dan [tes otomatis](testing.md#penerimaan-t06) memisahkan smoke fake CLI dan live. Full regression, Docker build dan isolasi jaringan default lulus di CI T06. Egress live, login/inference dan verifikasi pada laptop owner tetap pending; tidak ada izin atau bukti panggilan live.


## T07 · Quota Control (kandidat)

Gateway aktif memerlukan `NUSA_QUOTA_URL` ke Broker tepercaya. Broker mengakses PostgreSQL menggunakan role aplikasi; gateway dan worker tidak memiliki akses DB langsung. Setiap request job aktif memerlukan `project_id`, `run_id`, `agent_id`; `purpose` opsional `model` atau `judge`. Caller harus menggunakan request ID unik. Konfigurasi limit run dan agent adalah operasi control-plane tepercaya melalui Go ledger, bukan field yang dapat dinaikkan oleh request worker. Run harus running, identitas aktif, limit tersedia; bila tidak, dispatch ditolak.

Flow: reserve atomik → journal T06 → claim dispatch → CLI → settle atau indeterminate. Slot held yang belum didispatch dapat dilepas; setelah dispatch timeout tetap dihitung. Lease dispatch kedaluwarsa tidak membuktikan child berhenti. Evidence tepercaya diperlukan untuk rekonsiliasi. Ketidakpastian settle menutup gateway bagi job baru. Judge mengurangi limit model dan total; tool mengurangi limit tool dan total pada kontrak ledger internal (eksekusi tool adalah scope T10). GET /v1/usage memerlukan bearer service dan scope project/run, dengan agent opsional. Usage tak dilaporkan tetap null. Harga langganan per call N/A; bukan estimasi sisa kuota resmi Codex.

Migration 0008 menambah tabel call-unit di namespace gateway_t09 tanpa menulis nilai USD buatan ke ledger legacy. Default stack tetap offline; overlay Codex memerlukan izin live terpisah dan tidak boleh digunakan sebagai acceptance. Bukti otomatis kandidat belum tersedia pada saat penulisan; lihat [tes T07](testing.md#penerimaan-t07). Tidak ada fallback provider.

### Operator provisioning dan restart

Operator yang memiliki akses ke container Broker memasang limit dengan `docker compose exec -T broker /service configure-run < run-quota.json`, lalu `docker compose exec -T broker /service configure-agent < agent-quota.json`. Kedua dokumen membawa `scope` berisi `project_id` dan `run_id`. Konfigurasi agent juga memerlukan `agent_id`. Objek `limits` berisi `max_total`, `max_model`, `max_tool`, `max_concurrent` dan `deadline` RFC3339. Retry dengan nilai identik sah. Ledger menolak perubahan nilai dan batas agent yang melebihi batas run.

Gateway menyimpan claim pada journal privat sebelum dispatch. Setelah adapter selesai membersihkan proses, Gateway menulis receipt ke journal sebelum settlement. Startup mengirim ulang receipt tertunda ke ledger, lalu menghapus salinan receipt setelah acknowledgement. Jika receipt hilang, hasil tetap tidak pasti. Request lama tetap terikat ke job asal dan tidak menjalankan CLI lagi.
