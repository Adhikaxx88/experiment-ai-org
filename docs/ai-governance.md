# Kontrol AI dan tanggung jawab manusia

Slide 04, 08–12, 15–18 · **Target**. Aturan berikut menggambarkan rilis yang direncanakan. Broker Go pada T01 hanya menyediakan health dan readiness. Otorisasi dan dispatch belum aktif.

## Sebelum eksekusi

| Kontrol | Pemeriksaan | Bukti atau keputusan |
| --- | --- | --- |
| Registry dan identitas | Agent terdaftar, human owner, tenant, role, status, versi model, kemampuan serta schema tool. Periksa issuer, audience, subject, expiry dan pencabutan | Tolak identitas tidak dikenal, tool pensiun atau delegasi melebihi pemberi izin |
| RBAC dan ABAC | Role-Based Access Control menentukan operasi. Attribute-Based Access Control membatasi resource, nilai, tenant dan kelas data | Agent cek harga hanya boleh membaca. Perubahan registry memengaruhi aksi berikut |
| Policy-as-Code | Aturan YAML berversi memuat subject, action, resource, condition, decision dan obligations. Evaluasi deterministik Go memakai data tepercaya | Simpan alasan, versi, keputusan dan kewajiban. Default DENY, deny menang saat konflik atau konteks hilang |
| Risiko | Pemilik menetapkan otonomi untuk risiko rutin, eksploratif, berdampak dan strategis | OPA dapat dipertimbangkan kemudian. Sinyal model risiko seperti Jev atau Laya tidak memberi izin |
| Human oversight | Approver yang memenuhi syarat melihat tindakan persis, nilai, bukti dan masa berlaku. Terapkan pemisahan tugas | Ikat persetujuan ke hash argumen, actor, resource dan versi policy. HOLD harus bertahan setelah restart |
| Kredensial | Gunakan vault atau penyimpanan OS. Terbitkan izin sementara terbatas jika didukung. Jika tidak, hanya Broker memegang secret | Rotasi, kedaluwarsa dan revoke berlaku sebelum dispatch. Secret tidak masuk prompt atau trace |

## Contoh policy simulasi

Toko harus terdaftar. Batas bisnis terpisah dari [kuota model](subscription-gateway.md). Dengan seluruh syarat lain terpenuhi, USD 500 mendapat ALLOW, USD 501 sampai 900 mendapat REQUIRE_APPROVAL dan USD 901 ditolak. Pesanan USD 800 menunggu persetujuan. Perubahan harga membatalkan binding sebelumnya.

## Selama dan sesudah eksekusi

1. Broker menerima ActionRequest bertipe, memvalidasi state dan kunci idempotensi. DENY atau HOLD tidak menimbulkan efek. Tidak tersedia eksekusi URL atau shell bebas.
2. Periksa kembali identitas, approval, kuota dan state tepat sebelum dispatch. Hanya adapter terdaftar boleh memanggil model, tool, KB dan tujuan jaringan yang disetujui. Gangguan policy atau IAM menghentikan tindakan.
3. Batasi workspace, resource dan waktu. Watchdog independen menghentikan child macet. Satu approval sah menghasilkan satu aksi. Periksa [pemulihan](ai-organization.md#recovery-dan-kb) sebelum mengulang.
4. Catat intent dan keputusan sebelum dispatch. Simpan event_id, trace_id, sequence, timestamp, actor, run, task, action, status, versi, approval, receipt dan hasil aktual. Trace lokal atau OpenTelemetry mengikuti HTTP hingga gateway. LangSmith opsional dan mati secara default.
5. Terapkan scope dokumen, baris dan field, minimisasi, redaksi dan pemeriksaan data keluar pada prompt, pesan dan respons tool. Simpan artefak privat sesuai kebutuhan enkripsi dan retensi yang disetujui. Terapkan penghapusan sesuai kebijakan. Instruksi dalam KB diperlakukan sebagai data.

## Siklus perubahan

Agent boleh mengusulkan perubahan skill, prompt, routing, KB atau policy beserta alasan dan sumber. Uji schema, konflik, regresi, kasus baru dan keselamatan. Optimizer tidak dapat mengedit evaluator atau holdout. Pemilik meninjau setiap policy dan perubahan skill penting. Publikasikan versi secara atomik, audit promosi, pin versi run dan periksa policy terkini saat aksi sensitif. Pantau hasil, pelanggaran dan penggunaan. Rollback hanya ke versi aman yang disetujui. Jika tidak tersedia, hentikan dan minta keputusan pemilik.
