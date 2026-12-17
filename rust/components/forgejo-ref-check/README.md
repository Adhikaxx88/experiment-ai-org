# Forgejo ref check · 0.1.0

Pemeriksa offline untuk dua inventaris Git. GitHub adalah acuan. Yang diuji
hanya kesamaan nama lengkap branch/tag dan ID objek langsung pada dua snapshot.
CLI tidak menjalankan Git, mengubah repo, mengakses jaringan atau membaca
konfigurasi akun. Hanya berikan berkas inventaris lokal yang tepercaya.

## Cara pakai

Sediakan dua salinan lokal independen yang lengkap pada waktu pembandingan.
Pastikan semua branch sumber tersedia sebagai `refs/heads/*`, bukan sekadar
`refs/remotes/*` seperti pada clone kerja biasa. Ekspor ke berkas baru di
luar repo. Contoh Bash, dari direktori komponen ini:

```bash
(
  set -euC
  git -C "$GITHUB_COPY" show-ref --heads --tags > "$OUT/github.refs"
  git -C "$FORGEJO_COPY" show-ref --heads --tags > "$OUT/forgejo.refs"
  cargo run --locked --offline -- "$OUT/github.refs" "$OUT/forgejo.refs"
)
```

Gunakan path absolut untuk kedua salinan dan direktori privat OUT yang sudah
ada. Jangan lanjut jika ekspor gagal. Snapshot bisa memuat nama sensitif;
jangan commit atau unggah. CLI tidak membuktikan asal, kelengkapan, atau
kesegaran snapshot. Dua ekspor parsial yang sama juga akan cocok.

| Exit | Hasil |
|---|---|
| 0 | Semua pasangan nama dan ID sama. |
| 1 | Ada selisih. Periksa waktu sinkronisasi dan ulangi ekspor sebelum investigasi. |
| 2 | Argumen, berkas atau format salah. Bukan bukti kesamaan. |

Contoh: `matched=7 missing=2 extra=1 different=3` berarti 7 identik,
2 hanya di GitHub, 1 hanya di Forgejo dan 3 bernama sama dengan ID berbeda.
Urutan baris tidak berpengaruh. Nama ref dan ID tidak dicetak.

## Kontrak dan batas

- Satu ID objek lengkap, satu spasi ASCII, satu nama ref per baris. LF atau
  CRLF; newline akhir opsional. ID berupa 40 atau 64 digit heksadesimal kecil,
  bukan seluruhnya nol. Kedua inventaris wajib memakai lebar ID yang sama.
- Hanya `refs/heads/` dan `refs/tags/`, case-sensitive. Bagian setelah prefix
  dibatasi ke huruf ASCII, angka dan `._-/`. Tolak segmen kosong, awalan titik,
  akhiran segmen `.lock`, dua titik berurutan dan titik di akhir nama.
  Ini subset ketat, bukan validator semua nama Git.
- Tanpa `--dereference`. Untuk annotated tag, ID objek tag dibandingkan,
  bukan hanya commit targetnya. Baris peeled `^{}` dan symbolic HEAD ditolak.
- Maksimal 1.024 byte per nama lengkap, 50.000 ref dan 8 MiB per inventaris.
  Input kosong, duplikat, direktori dan symlink berkas ditolak. Gunakan direktori
  terkendali tanpa perubahan bersamaan. Jangan masukkan path dari pengguna luar.
- Tidak memeriksa isi/kelengkapan objek Git, default branch, Git LFS, submodule,
  issue, PR, izin, CI, release asset atau backup.

## Rancangan operasi terpisah

Menurut [dokumentasi Forgejo](https://forgejo.org/docs/latest/user/repo-mirror/),
buat **pull mirror baru** saat migrasi, bukan mengubah repo lokal yang sudah ada.
Gunakan akses baca terbatas dan mirror privat. GitHub tetap satu-satunya tujuan
perubahan. Sinkronisasi berkala bisa tertinggal. Jika perlu, pemilik dapat
memilih **Synchronize Now** di Forgejo. Jangan gunakan push mirror dua arah:
force push bisa menimpa perubahan. Komponen ini tidak membuat mirror atau
memperbaiki selisih secara otomatis.

## Verifikasi lokal

```bash
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --offline --locked -- -D warnings
cargo test --workspace --offline --locked
cargo build --release --offline --locked
```

Tes CLI memerlukan Git lokal dengan `git init -b`. Tes membuat repo sementara
tanpa remote, memeriksa tag berbeda pada commit yang sama, serta membandingkan
path dan isi berkas sebelum dan sesudah CLI. Tidak ada tes layanan Forgejo.

