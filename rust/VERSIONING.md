# Versi CLI Nusa

Sumber versi aplikasi Rust adalah `[package].version` di [nusa/Cargo.toml](nusa/Cargo.toml).
Cargo menyematkannya saat build. Dari direktori `rust/`, jalankan:

```sh
cargo run --quiet --locked -p nusa -- --version
```

Output awal: `nusa 0.1.0` (exit 0). Tidak perlu file plan.
Argumen tambahan sesudah `--version` menghasilkan exit 2.

## Kapan versi naik?

- Patch, misalnya `0.1.0` → `0.1.1`: perbaikan yang menjaga kompatibilitas CLI.
- Minor, misalnya `0.1.0` → `0.2.0`: fitur baru atau perubahan perilaku selama fase 0.x.
  Untuk perubahan yang tidak kompatibel, jelaskan langkah migrasi dan rollback.

Saat menyiapkan rilis, ubah versi di manifest, jalankan `cargo check -p nusa`
dan tinjau perubahan `Cargo.lock`. Jangan ikut memperbarui dependency tanpa alasan.
Jalankan `cargo test --locked --workspace` dan cek output versi lagi.
Catat versi, perubahan, commit SHA dan hasil tes di PR. Satu PR tidak otomatis berarti satu rilis.

Versi yang sama bisa dibangun dari commit berbeda. Catat SHA sumber dan checksum
binary secara terpisah untuk melacak build. Versi CLI tidak menentukan versi kontrak
API (`v1`), nomor migration database, atau versi komponen lain.
