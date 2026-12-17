# T418 • Offline paired replay

Membandingkan outcome baseline dan candidate untuk case yang sama sebelum
evaluasi perubahan. Komponen Rust 1.90.0, std-only. Bukan implementasi lengkap
Self-Improving Part 14/15; sumber asli belum terverifikasi.

T17 sudah memeriksa expected policy verdict dengan suite regression dan holdout
di `services/internal/governance/review.go`. T418 tidak mengganti T17. Komponen
ini membandingkan dua kumpulan outcome yang sudah dinilai secara independen,
termasuk delta per case dan usage yang benar-benar tersedia.

Evaluator owner menyediakan manifest tepercaya, dengan ID case unik di seluruh
suite, snapshot digest yang mengikat case/seed/criteria/answer version, serta
digest evaluator (artefak + konfigurasi) dan dua artefak yang dibandingkan.
Pisahkan dataset development dan holdout di upstream; ID berbeda bukan bukti
konten tidak tumpang tindih. Kedua partisi wajib ada. Outcome harus memiliki
identitas case, snapshot, evaluator dan artefak yang tepat. Host bertanggung
jawab atas identitas proyek dan provenance, integritas digest/record, dan
mengambil outcome dari evaluator independen, bukan dari agent/candidate.

Tidak ada input teks, expected answer, tool payload, eksekusi model, atau
pelatihan. Manifest dan report per case milik evaluator. Jangan kirim report
holdout ke candidate, optimizer atau prompt. Library tidak memvalidasi signature
atau membuktikan evaluator independen tanpa host tepercaya.

Skor adalah basis points dari evaluator yang sama, dengan metrik yang sama.
Unknown, skor kosong/tidak valid, atau safety violation menolak hasil. Tidak
ada agregasi lintas metrik, asumsi biaya pada usage yang tidak dilaporkan atau
otorisasi promosi. Quality delta negatif dilaporkan, bukan diubah menjadi nol.
Maksimum 4.096 case dan baris per kumpulan outcome. Draft ini offline dan belum
terhubung ke Broker atau runtime.

    cargo fmt --all -- --check
    cargo test --workspace --locked --offline
    cargo clippy --workspace --locked --offline --all-targets -- -D warnings
