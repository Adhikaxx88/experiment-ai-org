# Nusa Rust: pembaca kontrak v1

Modul [contracts](src/contracts.rs) membaca satu objek JSON per panggilan.
Gunakan `nusa::contracts::Case::read(bytes)` atau `nusa::contracts::Run::read(bytes)`.
Hasilnya record bertipe atau `InvalidRecord` tanpa isi input.
Batas transport lokal 16 MiB per record mengikuti `MAX_BYTES` di [lib.rs](src/lib.rs).

- Acuan: [schema v1](../../contracts/v1/contracts.schema.json), khusus Case, Run dan tipe turunannya.
- Pembaca menolak field asing, field ganda, versi selain 1.0, ID dan nilai di luar batas. Angka seperti `1.0` dan `10e-1` diterima sebagai integer tanpa pembulatan float. Batas literal numerik mengikuti [decoder Go](../../services/internal/contracts/validate.go).
- Validasi hanya saat membaca. Ini bukan pengecekan relasi Case–Run, otorisasi, atau transisi status. Tidak ada perubahan API, penyimpanan, CLI planner atau worker.
- Task, ActionRequest dan Decision belum dicakup. Tidak ada data produksi atau panggilan provider.

Dari root repo, jalankan `cargo test --manifest-path rust/Cargo.toml --locked --test contracts`.
[Tes](tests/contracts.rs) memakai [record](../../tests/t02/records.json) dan [mutasi invalid](../../tests/t02/invalid.json) T02 langsung. Jalankan dari checkout yang memuat folder `contracts/` dan `tests/t02/`, bukan salinan folder Rust saja.
