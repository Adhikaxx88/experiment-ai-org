# Plugin Catalog · Rust

Library offline untuk menyaring metadata tool baca sebelum evaluasi IAM dan Broker.
Belum tersambung ke runtime. Tidak menginstal plugin atau memanggil server MCP.

Contoh manifest sintetis (schema 1):

```json
{
  "schema": 1,
  "id": "issue-viewer",
  "version": "1.0.0",
  "source": "mcp",
  "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "scopes": ["issues:read", "docs:read"],
  "actions": ["get_issue", "search_docs"]
}
```

- Objek JSON maksimal 8192 byte. ID 1–64 karakter ASCII, diawali huruf kecil,
  diikuti huruf kecil, angka atau tanda hubung. Source: `builtin` atau `mcp`.
- Versi tiga angka desimal u32 tanpa awalan nol; digest 64 digit hex lowercase.
  Parser memeriksa format, bukan keaslian atau isi artifact.
- Pasangan wajib: `get_issue` → `issues:read`, `search_docs` → `docs:read`,
  `get_build` → `builds:read`. Minimal satu. Urutan bebas. Duplikat,
  scope tambahan, operasi tulis dan field lain ditolak.
- Host memasok tenant, project dan subject yang terautentikasi (1–128 karakter
  ASCII alfanumerik, underscore atau tanda hubung), serta satu Grant aktif
  per action dari registry tepercaya. Jangan membuat Grant dari input plugin.
  Tanpa Grant, atau jika identitas, action atau manifest berbeda, hasilnya false.
- `eligible` hanya memeriksa kecocokan katalog. Host tetap harus memeriksa
  digest artifact, identitas server, resource project, masa berlaku, pencabutan,
  keputusan Broker dan kuota sebelum eksekusi. Itu bukan fungsi library ini.

Dari folder ini, gunakan Rust 1.90. Dengan dependency sudah di-cache:

```sh
cargo fmt --check
cargo test --locked --offline
cargo clippy --locked --offline --all-targets -- -D warnings
```
