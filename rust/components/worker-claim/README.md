# Rust worker claim · roadmap #05

Adapter Rust untuk API internal yang sudah ada. Tidak mengganti Go API,
PostgreSQL atau worker Python. Tidak ada DB kedua, DDL, login, deployment,
scheduler atau background heartbeat. Entry point: `claim(&mut transport)`
dan `Claim::advance_offline`. Cakupan dispatch hanya simulasi procurement
existing, bukan semua protected tools.

| Langkah | Sumber otoritatif |
|---|---|
| Claim | `POST /api/v1/claims` pada `services/internal/api/runs.go`. Query proyek memakai `FOR UPDATE ... SKIP LOCKED`; transaksi menambah generasi dan mencatat outbox/state. HTTP 409 berarti tak ada grant. |
| Renew | `POST /api/v1/runs/{id}/heartbeat` pada `services/internal/api/approval.go`, dengan header `Lease-Generation`. PostgreSQL memeriksa holder, generasi, dan expiry sebelum memperpanjang. |
| Dispatch | `POST /internal/v1/offline/step` pada `services/internal/broker/offline.go`. `services/internal/broker/execute.go` mengecek generasi/expiry lagi di transaksi dispatch. Renewal di client bukan izin dispatch. |
| Recovery | Jika response hilang atau tak valid, jangan replay. Runtime saat ini punya jalur observe yang hanya baca (`worker/offline_service.py` dan `services/internal/broker/offline.go`). Adapter ini berhenti dengan `DispatchUnknown`, tidak mengimplementasikan rekonsiliasi. |

Grant tidak bisa disalin atau dipindahkan ke transport lain. Adapter tidak
membuat grant dari respons error dan tidak memakai jam lokal sebagai
sumber expiry. Gagal renew menghentikan dispatch. Mode offline bisa
menangani status RUNNING, WAITING_APPROVAL dan STOPPING sesuai batas
Broker. Hanya balasan WAITING_APPROVAL dengan action UUID valid mengizinkan
advance lagi. Handle menyimpan UUID selama hidupnya dan mengirim UUID
tersebut kembali (caller tidak dapat menggantinya). State Broker di luar
allowlist atau ketidaksesuaian UUID memblokir handle. Expiry mengikuti format
Go RFC3339Nano; validasi ini tidak memakai jam lokal sebagai otoritas.
Envelope claim, heartbeat, dan Broker wajib JSON object, bukan array.
Payload Case adalah JSON object opaque, bukan implementasi schema Case.

Integrasi berikutnya: implementasikan transport HTTP tepercaya untuk dua
origin privat, injeksikan autentikasi terpisah API worker/Broker, set
timeout, hard body cap sebelum buffering, dan matikan redirect/retry
otomatis. Jangan mengubah `Transport`/alamat berdasarkan isi case.
Batasi scope dan pastikan Rust observe/reconcile terhubung sebelum
mengganti worker Python. Belum ada integrasi transport atau Compose.

## Bukti

```sh
cargo fmt --all -- --check
cargo test --workspace --locked --offline
cargo clippy --workspace --all-targets --locked --offline -- -D warnings
```

Tes skrip Rust memeriksa satu grant/409 dari dua client, penolakan
generasi lama sebelum call Broker, penolakan Broker setelah renewal
berhasil, dan tidak retry setelah hasil tak tentu. Ini bukan bukti
konkurensi server. Tes existing `TestOfflineRunControl`
(`services/internal/broker/offline_test.go`) mencakup claim kedua 409
dan dispatch generasi lama setelah takeover. Tidak dijalankan pada
PR adapter ini. Gate runtime sebelum rollout: uji dua klien Rust
dengan claim serentak dan expiry/takeover pada PostgreSQL disposable
menggunakan Go API/Broker yang sama. Tidak memerlukan atau mengakses
kredensial produksi.
