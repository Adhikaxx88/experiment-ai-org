# Context pack • Rust 0.1.0

Komponen offline tanpa dependency atau I/O. Belum dipanggil oleh API,
Broker, Worker, pencarian, atau model. Tidak mengganti implementasi Go.

## Kontrak

1. Host tepercaya memeriksa identitas, policy, masa berlaku, checksum dan
   izin baca untuk satu principal per permintaan. Berikan hanya snapshot
   yang diizinkan ke `authorized`. Jangan menerima daftar ini dari model
   atau request klien. Gunakan versi immutable dan anchor stabil (misalnya
   nomor halaman dan ID chunk). ID ASCII 1–128 byte: huruf, angka, . _ : -.
2. Host menetapkan goal, aturan dan ringkasan dependency yang sudah
   disetujui. Cek izin ringkasan juga. Jangan salin output mentah ke aturan.
   Ranker hanya mengurutkan citation. Ia tidak bisa menyisipkan body.
3. `pack` mencocokkan tenant, project, jenis, sumber, versi dan anchor
   persis pada kedua sisi. Hanya Document dan Web. Bukti tanpa izin,
   ID cacat, isi kosong, duplikat citation atau melebihi sisa anggaran
   dilewati. Snapshot berbeda untuk citation yang sama menghentikan pack;
   dua snapshot satu citation di atas 1 MiB juga ditolak tanpa perbandingan.
4. Pertahankan `untrusted_evidence` sebagai data, bukan policy atau perintah.
   Bila bukti wajib kosong, jangan menjawab sebagai fakta. Periksa ulang izin
   sebelum dispatch. Jangan pakai cache lintas principal. Tidak ada deteksi
   rahasia dalam teks atau jaminan anti-prompt-injection; host wajib menyaring
   konten, menjaga label, dan menolak data yang belum diverifikasi.

## Batas

Maksimum 512 entri per daftar dan 1 MiB anggaran per pack. Setiap string
memakai panjang UTF-8 + 4 byte. Hitung tenant, project, goal, tiap aturan
dan ringkasan. Setiap bukti menambah 1 byte jenis, tenant, project, source,
version, anchor dan teks. Tidak ada pemotongan. Jika bagian wajib tidak muat,
fungsi mengembalikan error tanpa pack. Ini bukan ukuran JSON atau token
provider. Hitung ulang setelah rendering memakai tokenizer model dan sisakan
kapasitas jawaban sebelum dispatch. Host membatasi ukuran input saat membaca.

## Uji lokal

Dari rust/components/context-pack dengan Rust 1.90.0:

```sh
cargo fmt --all -- --check
cargo test --workspace --locked --offline
cargo clippy --workspace --all-targets --locked --offline -- -D warnings
cargo build --release --locked --offline
```

Lihat tests/contract.rs untuk contoh data sintetis. Tidak perlu kredensial.
