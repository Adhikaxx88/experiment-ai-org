# Document intake (Rust, Unix)

Library untuk staging byte sementara, belum terhubung ke service. Tidak ada dependency eksternal.
Dari direktori ini: `cargo fmt --check`, `cargo test --locked --offline`, lalu `cargo clippy --locked --offline --all-targets -- -D warnings`.

## Kontrak

1. Pemanggil mengautentikasi dan memeriksa izin tenant/project, menyediakan direktori lokal milik service (0700) dengan parent tepercaya dan stabil, serta ID internal u128 baru. Nama asli hanya metadata tampilan di luar library. Jangan gunakan nama dari pengguna sebagai path atau ID.
2. Panggil `stage(root, id, source, limit)` pada stream satu attachment. Batas 8 byte sampai 16 MiB. Pembacaan paling banyak limit + 1 byte, buffer 8 KiB. Pemanggil wajib menetapkan deadline, batas concurrency dan kuota total.
3. Delapan byte awal dipakai untuk deteksi signature PDF/PNG/JPEG. Ini bukan parser atau jaminan file aman. File rusak dengan prefix valid bisa lolos. Jangan render atau eksekusi langsung.
4. File dibuat eksklusif (0600 atau lebih ketat), dibuka ulang read-only dan di-unlink sebelum byte pertama ditulis. Saat gagal, descriptor tertutup. Jika proses mati sebelum unlink atau unlink gagal, file kosong bisa tertinggal. Platform non-Unix menolak staging.
5. Hasil berisi signature, jumlah byte dan file read-only dari posisi nol. Tutup semua descriptor untuk melepas ruang. Tidak ada konsumsi ID permanen, deduplikasi, digest, OCR, scan malware atau penyimpanan KB. Batas ini tidak menggantikan checksum dan otorisasi di `services/internal/knowledge/store.go`.
