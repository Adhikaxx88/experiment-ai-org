# Nusa · Preflight profil VM

CLI Rust offline. Membaca rencana konfigurasi dari stdin, bukan state cloud atau hasil render Compose. **Exit 0 hanya berarti format cocok.** Tidak ada provisioning, upload, akses registry, pembacaan secret, migrasi, atau perubahan runtime. Bukan izin deploy.

## Uji lokal dari folder ini

Gunakan Rust 1.90.0 seperti job [Rust preflight historis](../../../scripts/preflight-reference/rust-preflight.yml.snapshot).

```sh
cargo test --locked --offline
cargo run --locked --offline --quiet < profiles/aws.example
```

PowerShell:

```powershell
Get-Content -Raw profiles/gcp.example | cargo run --locked --offline --quiet
$LASTEXITCODE
(Get-Content -Raw profiles/gcp.example).Replace('127.0.0.1:1379','0.0.0.0:1379') | cargo run --locked --offline --quiet
$LASTEXITCODE
```

Hasil pertama: `profile syntax valid; 8 image pins; deployment not verified`, exit 0. Hasil kedua: `invalid profile: api_bind`, exit 1. CLI tidak mencetak nilai input.

## Pilih satu target

Daftar izin v1 sengaja sempit. Bukan deteksi region, ketersediaan account atau rekomendasi harga. Awali dengan AWS Jakarta bila akses tersedia. Satu host privat mempermudah pembandingan dengan Compose dan diagnosis. Host tunggal bukan HA. Jangan pindahkan data lintas negara tanpa pemeriksaan lokasi data.

| Contoh | Kandidat VM | Region yang diterima |
| --- | --- | --- |
| [aws.example](profiles/aws.example) | [AWS EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/concepts.html) | [ap-southeast-3, Jakarta](https://docs.aws.amazon.com/global-infrastructure/latest/regions/aws-regions.html) |
| [gcp.example](profiles/gcp.example) | [Google Compute Engine](https://cloud.google.com/compute/docs/instances) | [asia-southeast2, Jakarta](https://cloud.google.com/compute/docs/regions-zones) |
| [oci.example](profiles/oci.example) | [Oracle Cloud Compute](https://docs.oracle.com/en-us/iaas/Content/Compute/Concepts/computeoverview.htm) | [ap-singapore-1, Singapura](https://docs.oracle.com/en-us/iaas/Content/General/Concepts/regions.htm) |

## Kontrak private-vm-v1

Salin contoh di luar repo. File UTF-8 maksimal 8192 byte, satu `key=value` per baris. Baris kosong dan baris berawalan # diabaikan. Jangan simpan secret, bahkan di komentar. Jangan gunakan sebagai env file atau shell script. Semua field wajib, tanpa duplikat atau tambahan.

- `provider` dan `region` harus berpasangan sesuai tabel. Field lain tetap seperti contoh kecuali registry dan image.
- [Compose](../../../compose.yaml) dan [port](../../../docs/configuration.md): hanya web dan API lewat loopback (3179 dan 1379 pada profil ini). PostgreSQL, worker, broker, subscription-gateway, sandbox-runner dan job migrate tanpa port host. `dispatch=offline` adalah syarat rancangan, bukan sakelar runtime.
- DB aplikasi `nusa`. Dua alias logis tetap untuk admin dan aplikasi. Jangan masukkan password atau DSN. Alias bukan URI vendor dan belum ada resolver. Compose masih meminta variabel password yang terpisah.
- Ubah `registry` ke hostname DNS huruf kecil tanpa port. Delapan field `image.<role>` harus berbentuk `<registry>/nusa/<role>@sha256:<64 hex kecil>`. Digest nol ditolak. Contoh memakai domain .invalid dan digest sintetis. Validasi format tidak menjamin keaslian image maupun kepercayaan terhadap host.

## Sebelum deploy sungguhan

1. Bangun dan tanda tangani image, termasuk mirror PostgreSQL dengan pgvector. Cocokkan SBOM, provenance, digest dan arsitektur CPU. Compose saat ini masih memakai build lokal dan tag database. Belum ada renderer profil ini.
2. Siapkan jaringan privat, ingress TLS melalui proxy di host yang sama, egress terbatas, identitas minimum dan injeksi secret saat runtime. Periksa hasil render aktual terhadap profil. Jangan gunakan overlay dev.
3. Uji migrasi sekali di staging yang terisolasi. Enkripsi storage database dan evidence. Ikuti [backup dan restore](../../../docs/deployment.md) dan uji pemulihan sebelum cutover.
4. Uji readiness, pemisahan tenant, replay approval, restart saat dispatch dan rollback tanpa efek ganda. Hentikan promosi bila gagal. Sebelum menambah replika, buktikan koordinasi lease, storage bersama dan batas resource di bawah beban. Ukur RAM, panjang antrean dan latensi p95.

Belum ada bukti eksekusi cloud, HA, autoscaling, pemulihan lintas zona atau keamanan produksi dari pemeriksa ini.
