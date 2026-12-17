# Lifecycle plugin Rust

Komponen mandiri. Belum dipakai layanan Nusa. Tidak menjalankan proses, mengakses jaringan, atau membaca kredensial.

## Kontrak host

- Host tepercaya membuat satu `Pool` dari allow-list proyek. Jangan isi dengan hasil pencarian registry. Pakai satu pemilik atau serialisasi transisi di bawah lock. Jam adalah durasi monotonik, misalnya `|| start.elapsed()`.
- `acquire` memakai `Manifest::eligible` dari [plugin-catalog](../plugin-catalog/). Kunci mencakup tenant, proyek, subject, manifest lengkap dan action. Satu grant aktif yang cocok sudah cukup. Tolak konfigurasi ambigu di host.
- Host tetap wajib memverifikasi artefak, identitas dan keputusan Broker sebelum start maupun setiap pemakaian. Lease bukan izin tool. Tidak ada validasi integritas binary, IAM, quota, audit atau sandbox di sini.
- `Start` meminta satu startup. `JoinStarting` menunggu startup yang sama. Hanya supervisor yang mengonfirmasi `started`. Cek `ready` lagi sebelum dispatch, termasuk untuk `Reuse`. Jika startup gagal, konfirmasikan `exited` setelah memastikan proses tidak ada.
- Kembalikan setiap lease ke pool asal via `release`, termasuk saat batal. Lease hilang tidak dibebaskan otomatis; host wajib menangani pembatalan dan timeout. Deadline startup dan pemulihan setelah crash bukan bagian dari komponen ini.
- Host memanggil `reap(budget)` berkala. TTL dihitung sejak release terakhir. Sweep memindai paling banyak jumlah slot terkonfigurasi dan mengeluarkan maksimal `budget` permintaan stop. TTL berlaku saat sweep, bukan timer di setiap plugin.
- `revoke` mencabut semua grant yang identik dan meminta penghentian, termasuk saat startup. Supervisor membatalkan pemakaian aktif. Ambil ulang sinyal lewat `pending_stops`. Slot tetap terhitung sampai supervisor mengonfirmasi `exited`. Token lama tidak bisa mengubah generasi baru. Ganti konfigurasi dengan pool baru hanya setelah pool lama kosong.

## Uji dari direktori ini

Rust 1.90. Cache dependency Cargo diperlukan untuk mode offline.

```sh
cargo fmt --all -- --check
cargo test --workspace --offline --locked
cargo clippy --workspace --locked --offline --all-targets -- -D warnings
cargo build --offline --locked --release
```

Tes mensimulasikan ACK supervisor dan jam. Uji 1.000 permintaan tanpa izin menggunakan manifest yang sama, bukan 1.000 plugin yang sudah lolos kompatibilitas.
