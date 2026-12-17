# Pembaca status PostgreSQL Rust

Library ini menyiapkan migrasi Rust. Belum dipanggil API, Worker, atau Compose.
Tidak membuat koneksi sendiri, mengubah baris, atau menjalankan migration.

| Fungsi | Hasil |
| --- | --- |
| `project(client, scope)` | ID dan nama proyek yang terdaftar pada tenant tersebut. |
| `run(client, scope, run_id)` | ID proyek/run, status bertipe, dan versi state dari case terkait. |

Caller wajib mengotorisasi tenant dan project sebelum memanggil library. `ProjectScope` bukan bukti izin. Jangan isi dari input user langsung. Gunakan role DB terbatas SELECT. Query memfilter tenant/project dan run bersama, tanpa lookup lintas scope. Missing, scope salah, atau run legacy tanpa case semuanya `Ok(None)`. Query gagal dan row invalid punya error berbeda tanpa membocorkan pesan driver.

Acuan: [proyek 0003](../../../migration/versions/0003_create_projects_and_run_metadata.up.sql), [case dan status 0006](../../../migration/versions/0006_contract_state.up.sql), [tenant 0009](../../../migration/versions/0009_identity_access.up.sql), dan [reader Go](../../../services/internal/store/store.go). Status DB `succeeded` menjadi `RunStatus::Completed`, sama dengan Go. Tipe status direuse dari `nusa::contracts`. Driver sinkron `postgres`; pemanggil async harus meletakkannya di blocking executor. Driver tidak memakai credential/DSN dari library ini.

Dari folder ini:
- `cargo test --locked --all-targets`: unit test mapping status dan batas state version.
- `sh tests/run-postgres-sql.sh`: PostgreSQL disposable single-user; uji kedua SQL asli dengan role SELECT-only, tanpa membuka socket.
- `sh tests/run-postgres.sh`: test adapter Rust lengkap dengan PostgreSQL disposable dan Unix socket privat; tidak jalan di `cargo test` biasa. Pakai PostgreSQL binaries di PATH (tes SQL dibuktikan dengan 17.12). Tidak membaca `DATABASE_URL` atau memakai DB lokal yang sudah ada.

Tes PostgreSQL menggunakan subset schema yang dibaca library, bukan menjalankan migration chain. Koneksi lewat driver, deployment production, TLS, dan pooling tidak dibuktikan oleh tes SQL single-user.
