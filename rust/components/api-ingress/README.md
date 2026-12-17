# Nusa · preflight JSON untuk API Rust

Library mandiri. Tidak membuka port dan belum dipanggil router. API aktif tetap
[Go T04](../../../services/internal/api/server.go) (`route`, `fail`).
Tidak menggantikan autentikasi, otorisasi, validasi path/query atau schema.

## Batas adapter

1. Server membatasi ukuran header, deadline dan concurrency. Transport harus
   memeriksa framing HTTP, menolak ambiguitas sebelum normalisasi, lalu memasok
   satu body terisolasi dengan EOF. Jangan meneruskan socket mentah. Decoder
   transfer yang sudah selesai harus menghapus Transfer-Encoding. Tolak
   konflik dengan Content-Length sebelum decoding. Jangan dekompresi otomatis.
2. Setelah pemeriksaan akses, panggil `preflight` untuk route dengan body JSON.
   Gunakan reader sinkron dengan timeout, bukan blocking read di event loop.
   Aplikasi menolak Content-Encoding dan sisa Transfer-Encoding. Content-Type
   wajib tunggal: application/json, opsional satu charset UTF-8. Ini lebih
   ketat daripada parser media Go. Content-Length opsional, tunggal, desimal.
3. Maksimum 256 KiB seperti T04. Baca paling banyak satu byte ekstra untuk
   mendeteksi kelebihan. Panjang berbeda, stream gagal, atau JSON tidak valid
   ditolak. Setelah gagal, transport perlu menutup atau membatalkan stream
   tanpa membaca sisa body tak terbatas. Batas byte bukan batas total RAM:
   serde_json membuat Value sementara dan menerapkan batas parser sendiri.
4. Validasi schema route dari `JsonBody::as_bytes()`. Bytes tidak diserialisasi
   ulang. JSON valid belum tentu input sah: tolak kunci duplikat, tipe salah
   dan field asing di decoder route. Jangan log bytes atau header.
5. Log hanya kategori `Rejection` dan trace internal. `response` menerima ID
   128-bit acak nonzero dari **server**, bukan header klien. Format hex kecil
   32 digit mengikuti [telemetry](../../../services/internal/telemetry/trace.go).
   Semua kategori memberi HTTP 400 dengan `error.code=INVALID` dan
   `error.trace_id`. Library tidak membuat ID, meneruskan traceparent, atau
   menulis log. Jangan log error asli dari transport.

## Verifikasi

Dari direktori ini, Rust 1.90. Lockfile mematok dependency.
`http` menyediakan tipe header dan response; `serde_json` memeriksa JSON.

```sh
cargo fmt --all -- --check
cargo test --workspace --locked
cargo clippy --workspace --all-targets --locked -- -D warnings
```

[Boundary tests](tests/boundary.rs) memakai reader lokal tanpa jaringan.
Belum ada uji proxy, transport nyata, load, atau integrasi layanan.
Sebelum routing aktif, cek batas framing dan deadline lewat adapter transport
serta pastikan log di semua lapisan tetap bebas data sensitif.
