# Plugin compatibility · offline

Probe satu action pada satu versi MCP dengan transport sintetis. Discovery
hanya menemukan metadata. PASS bukan sertifikat server, izin aktivasi,
atau izin eksekusi. Tidak ada koneksi, instalasi, akses credential, atau
perubahan pada runtime. Semua data contoh sintetis.

## Kontrak lokal

1. Host tes menyediakan Principal dan Grant per action dari manifest yang
   sudah direview. Jangan membangun grant dari input plugin. Parser dan
   pemeriksaan hak akses memakai [plugin-catalog](../plugin-catalog/README.md).
   Digest dicocokkan, bukan diverifikasi terhadap binary.
2. Berikan candidate JSON, action, request JSON, timeout (1–30000 ms)
   dan Script ke fungsi probe. Ini bentuk data lokal, bukan protokol
   JSON-RPC MCP. Request dan reply wajib objek maksimal 8192 byte per
   objek. Field tambahan dan duplikat ditolak.
3. Script memasok reply dan durasi simulasi. Saat durasi mencapai atau
   melebihi timeout, reply tidak dinilai. Tidak ada retry atau timer OS.
4. Simpan hasil Audit sebagai JSON jika perlu. Field yang diizinkan:
   verdict, reason, action, reviewed (id/version/sha256 dari grant atau
   null), timeout_ms, dispatches. Tanpa identitas caller, request, reply
   atau teks error mentah. Gunakan ID review nonrahasia.

| Action | Request | Reply |
| --- | --- | --- |
| get_issue | id | id yang sama, title |
| get_build | id | id yang sama, status: pending/running/passed/failed |
| search_docs | query | hits: array 0–20 string |

ID adalah bilangan bulat positif u64. Title, query dan setiap hit berupa
string nonblank, maksimal 256 byte tanpa karakter kontrol.

| Verdict | Arti | Dispatch sintetis |
| --- | --- | --- |
| INVALID | Manifest, grant, timeout atau request tidak valid | 0 |
| FAIL | Timeout atau reply tidak sesuai kontrak | 1 |
| PASS | Satu reply sesuai kontrak sebelum deadline | 1 |

Tidak ada agregasi lintas action atau penyimpanan Evidence Store.
Penilaian server nyata tetap memerlukan pengujian terisolasi, verifikasi
artifact, IAM, policy dan Broker. Modul ini tidak mengaktifkan plugin.

## Verifikasi

Dari direktori ini dengan Rust 1.90.0 dan dependency tersedia di cache:

```sh
cargo fmt --check
cargo test --locked --offline
cargo clippy --locked --offline --all-targets -- -D warnings
cargo build --release --locked --offline
cargo run --example matrix --locked --offline
```

Matrix memproses 1000 versi sintetis satu per satu. Setiap versi menerima
satu reply valid, satu timeout, dan satu kasus tanpa grant. Hasil yang
diharapkan: 1000 PASS, 1000 FAIL, 1000 INVALID serta 2000 dispatch
sintetis. Ini bukan jumlah plugin eksternal yang sudah kompatibel.
