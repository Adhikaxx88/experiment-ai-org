# Subscription Gateway

Slide 07–08 · [Batas layanan](architecture.md) · [Kuota dan keamanan tindakan](ai-governance.md)

## Pilot Codex

**Aktual pada PR.** [Bridge Python](../benchmarks/pilot/bridge/server.py) berjalan opsional di loopback port 8788, terpisah dari Compose root. `GET /health` memeriksa proses saja. `POST /v1/responses` membutuhkan Bearer token internal, JSON berisi `input` dan opsional `workspace_id`. Respons sukses berisi `id`, `status` dan `output_text`. Satu slot per proses, sesi sementara, sandbox read-only dan child timeout 180 detik secara default. Error autentikasi service 401, sibuk 429, login tidak siap 503 dan timeout 504.

**Batas.** Pilot memakai output pesan terakhir dari CLI. Ia belum menyediakan API jobs Go, ledger target atau evaluasi end-to-end. Tidak ada fallback provider API key. Gunakan hanya setelah izin login, hak paket dan penggunaan data dikonfirmasi. Jangan menyalin sesi pribadi.

### Setup opt-in di Linux atau WSL

Dari root, dalam satu shell POSIX di host tepercaya. Perintah Docker dan login berikut belum dijalankan di lingkungan T00. Token service terpisah dari login ChatGPT. Direktori sementara privat berada di luar repo. File bind harus terbaca UID container. Simpan hanya selama diperlukan.

```sh
umask 077
pilot_dir="$(mktemp -d)"
export NUSA_CODEX_PILOT_TOKEN_PATH="$pilot_dir/token"
python -c 'import secrets; print(secrets.token_hex(32))' > "$NUSA_CODEX_PILOT_TOKEN_PATH"
chmod 0644 "$NUSA_CODEX_PILOT_TOKEN_PATH"
p=docker/codex-pilot/compose.yaml
docker compose -f "$p" config --quiet
docker compose -f "$p" build codex-endpoint
docker compose -f "$p" run --rm --no-deps codex-endpoint codex login -c 'cli_auth_credentials_store="file"' --device-auth
docker compose -f "$p" up -d --wait codex-endpoint
curl -fsS http://127.0.0.1:8788/health
```

Pemilik menyelesaikan login interaktif sendiri. Gunakan volume `codex_home` khusus pilot. Jangan bagikan kode login atau memasang profil pribadi. Jika opsi CLI tidak didukung, tahan smoke. Panggilan live dan [prediksi](benchmark.md#pilot-terpisah) memerlukan approval penggunaan model. Sesudah selesai, jalankan `docker compose -f "$p" stop`. Cabut sesi dan rotasi token saat akses berakhir.

## Target T06–T07

1. Broker mengautentikasi layanan ke gateway lokal. `POST /v1/jobs` membawa request_id, run_id, alias provider/model, prompt yang diizinkan, schema, timeout dan batas output. `GET /jobs/{id}` pada prefix versi membaca status. Operasi cancel menghentikan proses child.
2. Lock baris run dan reservasi berdasarkan request_id unik **sebelum** dispatch, termasuk judge dan retry. Jika 8 slot terpakai dan 1 sudah direservasi dari 10, hanya satu permintaan paralel dapat mengambil slot tersisa. Batas request internal terpisah dari batas belanja bisnis.
3. Periksa alias, lease, deadline, konkurensi dan batas output. Go memakai CommandContext, argumen tetap, stdin, cwd terbatas dan sesi resmi `codex exec --json`. Batasi satu job per akun. Tidak ada rotasi akun, ekstraksi OAuth, pembelian tambahan otomatis atau bypass kuota.
4. Kembalikan job_id, status, output, model/session yang aman, durasi, usage jika tersedia dan error. Validasi JSON. Login bermasalah memerlukan otorisasi ulang. Hormati 429. Error bridge 5xx dan keluaran rusak tidak menghasilkan skor sah.
5. Settle berdasarkan receipt. Timeout setelah dispatch tetap mengonsumsi slot sampai rekonsiliasi. Catat token yang tidak dilaporkan sebagai null dan biaya langganan per call sebagai N/A. Replay tidak boleh membuat dispatch baru.

CLI terautentikasi berada di gateway atau host berizin. Worker tidak memegang kredensial. Akses jaringan gateway dibatasi ke provider, tool dinonaktifkan atau harus lolos uji sandbox. Claude Code dan Antigravity bersifat opsional setelah validasi izin penggunaan, autentikasi, parser dan isolasi.
