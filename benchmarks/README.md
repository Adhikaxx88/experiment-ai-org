# Peta benchmark

Belum ada runner terintegrasi pada baseline T00. Pertahankan hasil eksperimen terpisah dari skor resmi.

| Task | Target | Bukti yang dibutuhkan |
| --- | --- | --- |
| T18 | Adapter bersama dan MARBLE | Case publik, rekaman kolaborasi dan hasil grader asli |
| T19 | crm_agent_bench | Perubahan state CRM yang dinilai oleh grader |
| T20 | handbook | Artefak tugas office dan hasil evaluasi |
| T21 | agentdojo | Utility dan keberhasilan serangan dilaporkan terpisah |
| T22–T23 | Perbandingan dan reproduksi | Output asli, versi dataset, konfigurasi, cakupan dan metrik yang sebanding |

Pilot Codex/SWE-bench berada di branch terpisah. Lihat [inventaris](../docs/migration/inventory.md) untuk revisinya. Evaluasi transport dan isolasi runner sebelum port. Pilot itu tidak menggantikan empat benchmark di atas.
