# Axum read API (fixture)

Router Rust untuk tes dalam proses. Tidak membuka port, mengakses PostgreSQL,
atau menggantikan API Go. Tidak ada credential, middleware autentikasi,
pemeriksaan policy aktif, operasi tulis, maupun eksekusi agent.

- `fixture_router(tenant_id, run)` memuat satu Run v1. Host tes menetapkan
  tenant karena Run v1 tidak memuat tenant. Lihat [reader](../../nusa/src/contracts.rs).
- `GET /health` hanya memeriksa router. Ini bukan readiness aplikasi.
- `GET /api/v1/runs/{id}` menampilkan run_id, project_id, status, dan
  state_version. Path mengikuti [OpenAPI](../../../contracts/openapi.yaml);
  respons ini hanya proyeksi, bukan pengganti kontrak detail lengkap.
- Grant harus dipasang host tepercaya pada extension **setiap request** setelah
  pemeriksaan hak baca run. Jangan pasang grant global atau membuatnya dari
  header. Grant di tes adalah simulasi, bukan bukti identitas.
- Tanpa grant, jika tenant/project/run berbeda, atau jika ID tidak cocok persis,
  hasilnya 404 yang sama. Query dan body yang tidak pasti kosong pada route
  detail menghasilkan 400 sebelum lookup. GET juga melayani HEAD tanpa isi.
  Respons detail memakai no-store. Batas ingress produksi tetap pekerjaan terpisah.

Jalankan dari folder ini dengan Rust 1.90:

```sh
cargo fmt --check
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
```

[Integration test](tests/router.rs) menggunakan Tower oneshot dengan data sintetis.
Setelah dependency tersedia, pengujian tidak memerlukan jaringan atau DB.
