# Rust · Discovery metadata MCP

Library offline terpisah dari `plugin-catalog`. Hanya menyimpan nama,
versi dan tag pencarian. Tidak ada client jaringan, instalasi, aktivasi,
izin, credential atau eksekusi. Bukan jumlah plugin siap pakai.

```rust
use nusa_plugin_discovery::{Index, Page, Release};

let mut index = Index::new("local.example")?;
index.replace("s1", 1, [Page {
    registry: "local.example".into(), snapshot: "s1".into(),
    cursor: None, next: None,
    entries: vec![Release {
        name: "io.example/leave".into(), version: "1.2.0".into(),
        tags: vec!["HR".into()],
    }],
}])?;
assert_eq!(index.search("SDM").count(), 1);
assert!(index.contains("io.example/leave", "1.2.0"));
# Ok::<(), nusa_plugin_discovery::Error>(())
```

- Satu index untuk satu ID registry kanonik dari host (label DNS lowercase).
  Nama server wajib `publisher.namespace/server`. Nama dan versi disimpan
  persis. Versi berupa string ASCII tanpa spasi, bukan rentang SemVer.
  Nama sama dengan dua versi dihitung satu server dan dua release.
- Host menyiapkan halaman bertipe Rust, ID snapshot yang konsisten dan
  jumlah release yang diharapkan secara independen. Ini subset lokal,
  bukan parser wire MCP atau verifikasi keaslian publisher.
  Cursor pertama kosong (`None`), tiap halaman mengikuti `next`, terakhir
  `next: None`. Setiap halaman berisi 1–500 release. Maksimal 20.000
  release per snapshot, 12 tag per release dan 48 byte per tag.
- Refresh memakai memori sementara untuk snapshot baru. Jika rantai putus,
  sumber berubah, release duplikat atau jumlah tidak cocok, snapshot lama
  tetap aktif di memori. Tidak persisten setelah restart.
- Pencarian lokal membandingkan nama lengkap, basename atau tag secara
  case-insensitive ASCII. Alias: HR (human resources, SDM), IT (information
  technology, teknologi informasi), QA (quality assurance). Hit memuat
  semua versi server, urutan leksikal. Batasi hasil dengan `.take(20)`.

Dari folder ini, Rust 1.90:

```sh
cargo fmt --check
cargo test --locked --offline
cargo clippy --locked --offline --all-targets -- -D warnings
cargo build --release --locked --offline
```
