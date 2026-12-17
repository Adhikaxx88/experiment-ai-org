# Nusa: simulasi enam domain bisnis

Komponen Rust mandiri tanpa dependency eksternal. Jalankan dari direktori ini dengan Rust 1.90 dan komponen rustfmt serta clippy:

```sh
cargo fmt --check
cargo test --all-targets --locked --offline
cargo clippy --locked --offline --all-targets -- -D warnings
cargo run --example offline --release --locked --offline
```

Contoh memeriksa enam hasil sintetis dan menampilkan satu baris per domain.
Pilih task lewat `Task::ALL`; lihat pemetaan input konkret di `examples/offline.rs`.

| Domain | Fungsi | Aturan simulasi |
| --- | --- | --- |
| HR | documents::onboarding | Daftar orientasi, perangkat dan kebijakan yang belum lengkap. Bukan seleksi kandidat. |
| Legal | documents::clause | Cocokkan teks utuh dan nomor pasal unik pada sumber yang diberikan. Bukan opini hukum. |
| Marketing | documents::brief | Tandai audience, objective dan channel yang kosong. Tidak mengirim kampanye. |
| Accounting | commerce::invoice | Cocokkan total dalam sen dengan seluruh baris. Tolak daftar kosong, jumlah unit nol dan overflow. |
| Sales | commerce::quote | Diskon 0–10.000 basis point. Bulatkan total akhir ke sen terdekat, setengah ke atas. |
| CRM | commerce::Stage::preview | New → Qualified → Proposed → Closed. Target sama tidak mengubah state. Lompatan dan langkah mundur ditolak. |

Nilai uang memakai satu mata uang tanpa pajak. Contoh: 20 × 4.000 sen = 80.000 sen. Setelah diskon 500 basis point (5%), hasilnya 76.000 sen.

Semua pemeriksaan lokal, tanpa model, jaringan, DB, akun atau perubahan bisnis. Hasil bukan izin eksekusi. Komponen belum terhubung ke UI, scheduler, Broker atau sandbox. Tidak mengganti tool Go yang aktif.
