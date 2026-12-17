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
- GET /workspace.css: stylesheet dari workspace-ui dan aturan fokus lokal disertakan saat kompilasi. Tidak ada direktori statis terbuka.
- preview_router(false) menutup kedua route (404). Binary demo secara eksplisit membuka fixture saja. Flag ini bukan mekanisme autentikasi. Data nyata harus menunggu otorisasi server per project, proyeksi data minimal dan pengujian parity React.

## Pemeriksaan tampilan

Buka pada lebar 320 dan 1280 px dengan JavaScript mati. Pastikan judul pemesanan kursi, 2 dari 4 tugas selesai, persetujuan tertunda, pesanan ditahan, 2 keputusan dan 0 receipt terlihat. Tidak boleh ada tombol approval atau scroll horizontal.

1. Muat ulang halaman tanpa fragmen. Tekan Tab. Link pertama “Langsung ke detail run” harus terlihat dengan outline. Tekan Enter dan pastikan fokus pindah ke area utama.
2. Tekan Tab menuju “Urutan tugas” dan “Bukti eksekusi”. Enter memindahkan fokus ke heading yang dituju. Shift+Tab dapat kembali ke navigasi. Kedua bagian tetap ada tanpa JavaScript.
3. Pembaca layar harus dapat menemukan status sebagai teks, progress bernama “Penyelesaian tugas” dan dua region bernama. Status ini berasal dari satu snapshot, bukan live announcement. Jika tidak ada tugas, tampilkan teks saja, tanpa progress bar.

## Dependency langsung

[Leptos 0.8.23](https://github.com/leptos-rs/leptos) (MIT, Rust 1.88) untuk view SSR dan [Axum 0.8.9](https://github.com/tokio-rs/axum) (MIT, Rust 1.80) untuk routing. Tokio menjalankan server dengan satu thread. Tower menguji request tanpa socket. Lockfile mengunci resolusi workspace ini. Periksa advisory dan lisensi transitif sebelum distribusi.
