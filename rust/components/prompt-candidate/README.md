# T420 · Prompt candidate offline

Kontrak Rust untuk membuat artefak perbandingan dari baseline prompt tepercaya.
Tidak menjalankan model, evaluator, optimisasi, atau deployment.

- Input: objek JSON dengan `baseline_sha256`, `candidate_version` (baseline + 1),
  dan `edits` (objek). Hanya `task_instructions` dan `output_guidance` yang
  bisa diubah. Keduanya teks tugas level user, bukan system prompt atau policy.
- Role, policy, tool permissions, evaluator, holdout, dan field lain ditolak
  jika dimasukkan sebagai field. Ini validasi struktur, bukan filter isi teks.
  Kandidat tetap data tidak tepercaya dan tidak boleh dirender sebagai system prompt.
- Batas: request 16 KiB, teks 4 KiB per field (byte UTF-8), provenance ID
  maksimal 64 byte ASCII dengan karakter terbatas. Baseline stale, edit yang
  tidak mengubah isi, duplicate key, field unknown, dan nilai null ditolak.
- Output: `offline_comparison_only`, referensi baseline dan kandidat
  (prompt ID, version, SHA-256), teks yang diusulkan dan provenance dari host.
  Digest mencakup ID, versi dan dua field teks, bukan keseluruhan active config.
  Format digest: prefix `nusa.prompt-candidate.v1` + NUL, versi u32 big-endian,
  lalu ID, task instructions, dan output guidance dengan panjang byte u32
  big-endian sebelum setiap field. Digest mengikat isi, bukan tanda tangan.
- Caller harus mengikat provenance ke identitas dan evidence yang benar.
  Tidak ada penyimpanan, lock alokasi versi, atau jaminan keunikan versi antar
  proposal. Dua kandidat dengan versi sama tetap berbeda berdasarkan digest.
- T17 tetap memiliki jalur [policy lifecycle](../../../services/internal/governance/lifecycle.go)
  sendiri. Crate ini tidak mengaksesnya. Policy, evaluator dan release aktif
  tidak berubah. Review/perbandingan/approval/promotion bukan bagian crate ini.

Uji dari folder ini dengan Rust 1.90: `cargo fmt --all -- --check`,
`cargo test --locked`, dan `cargo clippy --locked --all-targets -- -D warnings`.
