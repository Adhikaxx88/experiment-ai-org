# T422 · Offline improvement promotion admission

Satu library Rust. Menilai kelayakan untuk **review**, bukan menyetujui,
merilis, atau mengaktifkan candidate.

## Boundary

- Governance T17 tetap memiliki evaluasi regression/holdout, approval,
  activation, dan rollback (`services/internal/governance/review.go`).
  Tidak ada perubahan pada lifecycle tersebut.
- PR #62/T418 membandingkan baseline/candidate per case. Library ini bukan
  replay engine dan tidak bergantung pada PR tersebut.
- Owner memberi pin scope tenant/project, artifact baseline/candidate,
  evaluator build, suite mandatory, dan policy. Baca threshold dan jumlah
  check dari policy tepercaya yang sesuai dengan digest; jangan terima satu
  pun dari optimizer. Hitung digest dari representasi canonical di boundary
  pemanggil. Evaluator dan trainer harus berupa principal berbeda.
- Trusted caller menghubungkan `EvidenceVerifier`, yang mengotentikasi
  issuer/role dan memverifikasi stamp untuk semua field, scope, expiry,
  revocation, suite, serta pasangan artifact. Kembalikan satu verdict per
  case dalam urutan suite yang dipin, tanpa duplikat. Library hanya memeriksa
  pin dan jumlah verdict; ia tidak menyediakan signature verifier, RBAC,
  storage, penanda waktu, ataupun isolasi proses. Tidak ada adapter production.
- Optimizer tidak mendapat holdout, ground truth, report, maupun alasan
  penolakan. Caller membatasi akses report dan keputusan ke reviewer.
  Library tidak membuka API atau menulis logs.

## Rules

1. Tolak konfigurasi tidak sah, bukti tidak terverifikasi, atau pin berbeda.
2. Salah SKU wajib selalu veto, meskipun kualitas agregat naik dan semua
   biaya di bawah batas. Kalau check hilang atau belum dinilai, tolak.
3. Wajib ada quality basis points baseline/candidate dan total cost (micro
   USD), tokens, dan latency (ms). Bandingkan minimum kenaikan kualitas
   dan batas maksimum metrik; jangan ganti nilai hilang dengan nol.
4. Lolos hanya `EligibleForReview`. Approval, keadaan terbaru, dan
   action receipts tetap milik lifecycle terpisah.

Subset konkret dari Part 14 pp. 256–257 dan Part 15 pp. 231–232:
implementasi veto, evaluator/threshold pin, dan bounds terhadap bukti
yang sudah diverifikasi. Split Train/Select/Vault/Canary, repeated
measurements, noise estimates, dan validasi statistik belum dibangun
atau dibuktikan. Aggregate dalam crate ini bukan bukti statistical uplift.
Jangan pake untuk activation tanpa guard tersebut dan signed verifier.

## Evidence

```sh
cargo fmt --all -- --check
cargo test --workspace --locked --offline
cargo clippy --workspace --all-targets --locked --offline -- -D warnings
```

Semua test synthetic/offline. Stub hanya di test; tidak memanggil model
atau memakai data pengguna. Rollback dengan revert PR; tidak ada migrasi,
data baru, provisioning, atau setting yang harus dipulihkan.
