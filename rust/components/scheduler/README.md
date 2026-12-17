# Nusa scheduler core

Komponen Rust mandiri, tanpa dependency eksternal. Belum menggantikan Worker Python.

1. Ambil pasangan key dan depends_on dari plan yang sudah diperiksa. Graph::new memeriksa bagian DAG seperti worker/orchestrator/task_plan.py: 1–128 task, maksimal 64 parent, key valid dan unik, tanpa parent asing, duplikat, atau siklus.
2. Scheduler::new menerima kapasitas 1–128. claim_ready memilih task yang semua parent-nya berhasil, sesuai urutan key seperti worker/orchestrator/checkpoint.py. Task yang sudah berjalan memegang slot hingga complete.
3. Laporkan hasil terminal sekali saja. Kegagalan menghentikan seluruh turunan, bukan cabang independen. is_finished berarti seluruh task terminal, bukan semua berhasil. Batch kosong bisa berarti menunggu hasil.

Pemanggil tetap bertanggung jawab atas izin, konflik file, kuota, lease, recovery, retry, dan dispatch. Jangan anggap outcome yang belum pasti sebagai kegagalan terminal. Objek scheduler hanya hidup di memori dan dimutasi oleh satu pemilik.

Jalankan dari direktori ini dengan Rust 1.90:

```sh
cargo fmt --check
cargo test --locked --offline
cargo clippy --locked --offline --all-targets -- -D warnings
```
