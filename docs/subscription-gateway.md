# Subscription Gateway

Slide 07–08 · [Batas layanan](architecture.md) · [Kuota dan keamanan tindakan](ai-governance.md)

## Codex HTTP Bridge

**T01.** Service Go `subscription-gateway` hanya menyediakan health dan readiness internal. Ia tidak menjalankan CLI atau memasang kredensial.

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

CLI terautentikasi berada di gateway atau host berizin. Worker tidak memegang kredensial. Akses jaringan gateway dibatasi ke provider, tool dinonaktifkan atau harus lolos uji sandbox. Claude Code dan Antigravity bersifat opsional setelah validasi izin penggunaan, autentikasi, parser dan isolasi.

## Kandidat T06 — BLOCKED untuk integrasi

Basis `develop@25b04b7ba7d607a623fdb8ee5404011e7268d494` (T05 PR #14 merged). Desain dan reuse disetujui owner sebelum coding. Implementasi kandidat di `services/internal/providers/` memakai satu job manager, satu adapter Codex, fixed argv dan JSONL parser; memakai kembali pola keamanan bridge Python T00 (login ChatGPT, isolated cwd, ephemeral, read-only, no tools, no config, no provider key). Bridge lama dipertahankan untuk regresi; tidak ada fallback ke bridge lama. Registry alias/model dikonfigurasi operator, belum membuktikan entitlement live. Job state dan idempotensi terbatas pada proses (maksimum 1024 job); tidak ada klaim durability setelah restart. Satu active job, slot baru dilepas sesudah eksekusi berakhir. Schema output hanya subset ketat, bukan JSON Schema umum. Output evaluator invalid menghasilkan failed tanpa result; integrasi benchmark belum diuji.

Bukti: enam file kode dan tes identik dengan modul lokal terisolasi (commit kode `f6e0d2694347a3c264e34d7c23c03bdfe98f1df3`). Linux, Go 1.23.2: `GOTOOLCHAIN=local go test -count=1 -race -v ./...` dan `go vet ./...` PASS; delapan tes utama, sebelas subtes. Fake CLI menguji HTTP auth, malformed input/output, replay, busy 429, login expired, provider 429, timeout, cancel, child berhenti, isolated cwd, output bound, schema validation. Ini bukan uji official CLI atau full repository. Belum tersambung ke entrypoint Go, Docker port 1589, config, broker dan benchmark. Full checkout tidak tersedia (DNS GitHub gagal), Go 1.26 dan Docker tidak tersedia. Jangan merge sebelum integrasi, regression, static validation, build dan gate repo lulus; live smoke hanya dengan izin terpisah. Compatibility `/v1/chat/completions` dan `/v1/responses` belum didukung Go; endpoint Python lama bukan bukti kompatibilitas kandidat.
