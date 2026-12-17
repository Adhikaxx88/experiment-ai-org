# T419 • Verifier feedback boundary

Rust std-only, offline. T14 sudah menjalankan verifikasi dan quality loop:
`services/internal/broker/quality.go`, `worker/evaluators/governed.py` dan
`tests/test_t14_quality.py`. Komponen ini bukan pengganti scheduler atau
Broker. Fokusnya kontrak feedback bertipe yang boleh dikirim ke worker.

Host wajib memeriksa otorisasi, autentikasi receipt, dan status terbaru.
Evidence diikat ke project, run, task, attempt, artifact dan evaluator.
Host harus memberi ID nonzero yang unik untuk setiap dispatch lintas tier
dan menyimpannya secara durable; ordinal attempt dalam tier tidak cukup.
Library mencocokkan nilai, bukan memverifikasi signature. Policy denial,
kuota habis, dan side effect yang belum jelas mengalahkan verdict. Tidak
ada retry untuk ketiganya. Missing/mismatch, evaluasi error dan temuan
privat menuju review. Review di sini bukan persetujuan untuk retry.

Hanya penolakan yang aman dibagikan mengembalikan tags untuk retry: maksimal
empat tag enum, diurutkan dan dideduplikasi. Tidak ada input prose, nilai
ground truth, raw evaluator message atau credential. Host wajib menandai
temuan sensitif sebagai PrivateFinding, termasuk bila tag publik pun bisa
membocorkan jawaban. Jangan teruskan input evidence ke worker.

Nomor attempt 1 atau 2 di satu tier. Attempt kedua tidak mendapat retry
dari komponen. Caller harus menegakkan batas secara durable, mencegah
duplicate dispatch, dan menangani escalation terpisah. Tidak ada layanan,
aktivasi, provider atau data live. Tidak mengklaim parity dokumen Part 14/15.

    cargo fmt --all -- --check
    cargo test --workspace --locked --offline
    cargo clippy --workspace --locked --offline --all-targets -- -D warnings
