# Approval intent: cek lokal sebelum dispatch

Komponen Rust terisolasi ini membandingkan satu pembelian USD dengan snapshot
yang disetujui. Ia tidak menerbitkan approval, memverifikasi tanda tangan,
memberi izin, memanggil tool, atau mengonsumsi approval. Broker Go tetap aktif.

## Desain dan reuse

- Acuan: `services/internal/broker/DESIGN.md`, `service.go` dan `service_test.go`
  (20 kursi hitam, USD 800). Pakai kembali prinsip payload terikat dan status
  persetujuan, bukan implementasi IAM, DB atau protokol Go. Ini bukan tes paritas.
- Input hanya dari Broker tepercaya. Approval berasal dari record persisten
  terautentikasi. Fakta saat ini berasal dari registry, identity, policy,
  permintaan tervalidasi dan quote operator. Jangan gunakan record dari worker
  atau membangun kedua sisi dari request yang sama.
- Bandingkan byte payload kanonis lengkap, termasuk urutan referensi, tanpa
  normalisasi atau algoritme hash baru. Semua ID harus sudah kanonis. Revisi
  wajib berubah untuk setiap perubahan policy, registry atau isi persetujuan.
  Waktu berasal dari jam DB; interval berlaku [approved_at, expires_at).
- Hasil cocok hanya syarat perlu. Broker tetap harus mengunci record, memeriksa
  IAM, policy dan kuota terkini, lalu menandai konsumsi sekali dalam transaksi
  yang sama. Hasil tak pasti perlu rekonsiliasi receipt, bukan retry otomatis.
  Pemanggilan fungsi berulang tidak mencegah race antarproses.
- Sebelum integrasi: uji PostgreSQL untuk revoke bersamaan, dua dispatch
  bersaing dan crash sesudah penanda start. Belum ada perubahan runtime.

## Tes dari direktori ini

```sh
cargo fmt --all -- --check
cargo test --workspace --locked --offline
cargo clippy --workspace --all-targets --locked --offline -- -D warnings
cargo build --release --locked --offline
```
