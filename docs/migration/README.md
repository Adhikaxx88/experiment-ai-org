# T00 · Konsolidasi repository

**Status parsial.** Slide 00 dan 00.1 menetapkan inventaris, pemulihan dan regression sebagai syarat masuk T01. Perubahan diajukan dari feature/T00-consolidation ke develop. Main tetap menjadi jalur rilis yang memerlukan persetujuan Adhika.

| Area | Sebelum | Sesudah di feature branch |
| --- | --- | --- |
| Branch | 21 branch, tanpa develop | Dua branch baru dari b5757ea. [Inventaris](inventory.md) merekam tip, selisih commit dan file untuk 21 branch awal. |
| Navigasi | Roadmap 14 langkah di docs dan eksperimen di root | [Roadmap aktif](../roadmap.md) menyatukan jadwal, kriteria selesai dan pembagian tugas. [Roadmap lama](../archive/roadmap-14-step.md) masuk arsip. [SPIKES.md](../archive/SPIKES.md) masuk arsip tanpa perubahan isi. |
| Tes | 16 modul unit test dan 17 file probe tersebar | [Satu perintah](../../tests/README.md) untuk 8 suite offline. Lokasi modul tetap kompatibel. |
| Benchmark | Pilot SWE-bench di branch terpisah | [Peta T18–T23](../../benchmarks/README.md) memisahkan pilot dan target evaluasi. |
| Runtime dan data | Python, Compose, UI Preview, schema 0001–0005 | Tidak diubah. [Matriks](reuse-matrix.md) menentukan pengujian sebelum port atau skip. |
| Pemulihan | Belum ada bukti untuk snapshot ini | [Verifikasi](verification.md) mencakup restore source dan 21 tes. Backup operasional masih terbuka. |

## Keputusan sebelum integrasi

1. Owner dan reviewer menilai perbedaan branch, terutama 52 file pm/docs, stack lama build/foundation dan tes build/reviewer. Simpan seluruh branch sampai ada keputusan eksplisit.
2. Verifikasi backup lengkap dan jalankan regression serta build dari checkout bersih pada host dengan dependensi proyek.
3. Review PR ke develop. Lanjut T01 setelah gate lulus. Gunakan feature/Txx-* dan satu PR per task. Rilis dari develop ke main membutuhkan approval terpisah.

Rollback sebelum merge cukup dengan menutup PR. Sesudah merge, revert perubahan T00 lewat PR ke develop. Tidak ada perubahan schema atau volume untuk dikembalikan.
