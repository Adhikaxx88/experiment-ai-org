# Keputusan reuse dan port

Nomor task mengikuti Visual Master Plan Migration First. Tidak ada task yang di-skip. Tes fixture lama hanya membuktikan perilaku yang dicakup tes.

| Source sekarang | Target | Keputusan | Syarat verifikasi |
| --- | --- | --- | --- |
| compose.yaml, docker/ | compose.yaml, docker/ | T01 pertahankan fondasi | Build bersih, health check dan restart volume terisolasi |
| contracts/, migration/ | Lokasi tetap | T02 pertahankan riwayat 0001–0005 | Upgrade DB kosong dan salinan lama, periksa integritas tanpa duplikasi |
| backend/agent.py, backend/routes/ | services/cmd/api, services/internal/api | T04 port REST ke Go, simpan fixture | Auth, kontrak case, SSE dan error sesuai kontrak |
| frontend/ | frontend/ | T05 pakai shell, ganti Preview | Run dan approval memakai API, reload memulihkan status |
| gateway/, control/ | services/internal/providers, quota, control | T06–T10 dan T15 ganti transport dan port kontrol | Fake provider, reservasi paralel, deny, timeout dan recovery |
| executor/ | worker/executor | T11 dan T14 pakai kandidat worktree dan quality checks | 12 tes lama lulus. Uji sandbox dan verifikasi independen |
| orchestrator/ | worker/orchestrator | T12–T13 pisahkan fixture dari runtime | 4 tes fixture lulus. Uji DAG non-kalkulator dan restart |
| merge/ | worker/release | T14 evaluasi ulang antrean | Pulihkan pin lama, uji konflik dan serialisasi batch |
| kb/ | worker/kb | T16 port penyimpanan dan retrieval | 5 tes lama lulus. Uji isolasi scope, retensi dan restore |
| SPIKES.md, probe, pilot | docs/archive/, tests/, benchmarks/ | T00 arsip dan indeks, T18–T24 integrasi | Periksa tautan, pertahankan entry point, jalankan grader asli |

Satu implementasi aktif per modul. Saat memindahkan kode, pertahankan import lama melalui adaptor tipis sampai semua caller dan probe lulus. Jangan menjalankan dua writer pada data yang sama.
