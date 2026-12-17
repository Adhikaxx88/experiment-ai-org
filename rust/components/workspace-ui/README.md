# Pratinjau workspace Rust

**Fixture offline, hanya baca.** Ini contoh pengadaan simulasi, bukan pengganti workspace React. Tidak ada koneksi ke API, login, streaming, atau aksi approval.

Jalankan dari folder ini dengan Rust dan Cargo (diuji pada 1.90). Workspace lokal berdiri sendiri. Pengujian workspace induk tidak mencakup crate ini.

```sh
cargo fmt --all -- --check
cargo test --workspace --all-targets --locked --offline
cargo clippy --workspace --all-targets --locked --offline -- -D warnings
cargo run --example offline --locked --offline > target/preview.html
```

Jika folder target belum ada, jalankan perintah tes dulu. Untuk Windows PowerShell 5 gunakan `cargo run --example offline --locked --offline | Out-File -Encoding utf8 target/preview.html`.

Buka `target/preview.html` di browser. Periksa pada lebar 320 px dan desktop: 2 dari 4 tugas selesai, pesanan ditahan, 2 keputusan, 0 receipt. Status harus terbaca tanpa warna. Tidak ada tombol persetujuan.

- `examples/offline.rs`: sumber data statis dan tes keluaran.
- `src/lib.rs`: subset status run dan label tugas bertipe enum, jumlah bukti tanpa isi bukti. Bukan deserializer kontrak API. Label di-escape hanya untuk teks HTML.
- `src/workspace.css`: gaya lokal disisipkan saat kompilasi. CSP menolak script, koneksi dan form. Tidak ada resource eksternal.

Sebelum integrasi, perlukan otorisasi server dan proyeksi data per project. Jangan memasukkan payload, ID pengguna atau rahasia ke HTML.
