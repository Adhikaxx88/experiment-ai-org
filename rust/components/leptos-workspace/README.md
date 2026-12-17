# Workspace Leptos SSR

Pratinjau pengadaan simulasi, hanya baca. Tidak menggantikan React, API, atau konfigurasi Compose. Tidak ada login, data nyata, pemanggilan model, keputusan approval, JavaScript, atau proses plugin.

Dari folder ini dengan Rust 1.90.0:

```sh
cargo fmt --all -- --check
cargo test --workspace --locked
cargo clippy --workspace --locked --all-targets -- -D warnings
cargo run --locked
```

Cargo perlu mengunduh dependency pada build pertama. Buka URL lokal yang dicetak terminal. Listener hanya memakai 127.0.0.1 dan port sementara. Hentikan dengan Ctrl+C. Jangan mengeksposnya melalui proxy publik.

- GET /workspace: Axum mengirim HTML yang dirender Leptos di server. Status dan jumlah bukti memakai tipe dari crate saudara nusa-workspace-ui. Label dipetakan lokal karena metode label sumber bersifat privat.
- GET /workspace.css: stylesheet dari workspace-ui disertakan saat kompilasi. Tidak ada direktori statis terbuka.
- preview_router(false) menutup kedua route (404). Binary demo secara eksplisit membuka fixture saja. Flag ini bukan mekanisme autentikasi. Data nyata harus menunggu otorisasi server per project, proyeksi data minimal dan pengujian parity React.

## Pemeriksaan tampilan

Buka pada lebar 320 dan 1280 px dengan JavaScript mati. Pastikan judul pemesanan kursi, 2 dari 4 tugas selesai, persetujuan tertunda, pesanan ditahan, 2 keputusan dan 0 receipt terlihat. Tidak boleh ada tombol approval atau scroll horizontal.

## Dependency langsung

[Leptos 0.8.23](https://github.com/leptos-rs/leptos) (MIT, Rust 1.88) untuk view SSR dan [Axum 0.8.9](https://github.com/tokio-rs/axum) (MIT, Rust 1.80) untuk routing. Tokio menjalankan server dengan satu thread. Tower menguji request tanpa socket. Lockfile mengunci resolusi workspace ini. Periksa advisory dan lisensi transitif sebelum distribusi.
