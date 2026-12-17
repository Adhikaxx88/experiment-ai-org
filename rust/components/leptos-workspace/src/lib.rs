//! Synthetic, read-only Leptos preview. Never mount as a real data endpoint.
#![forbid(unsafe_code)]

use axum::{
    http::{header, StatusCode},
    response::Html,
    routing::get,
    Router,
};
use leptos::prelude::*;
use nusa_workspace_ui::{EvidenceCounts, Preview, RunStatus, Step, TaskStatus};

const CSS: &str = include_str!("../../workspace-ui/src/workspace.css");
const CSP: &str = "default-src 'none'; style-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";

fn sample() -> Preview<'static> {
    Preview {
        status: RunStatus::WaitingApproval,
        tasks: &[
            (Step::Validate, TaskStatus::Done),
            (Step::Review, TaskStatus::Done),
            (Step::Purchase, TaskStatus::Paused),
            (Step::Verify, TaskStatus::Queued),
        ],
        evidence: EvidenceCounts {
            decisions: 2,
            receipts: 0,
        },
    }
}

fn render(title: String, data: Preview<'_>) -> String {
    let status = match data.status {
        RunStatus::Running => "Sedang berjalan",
        RunStatus::WaitingApproval => "Menunggu persetujuan",
        RunStatus::Completed => "Selesai",
    };
    let done = data
        .tasks
        .iter()
        .filter(|(_, state)| *state == TaskStatus::Done)
        .count();
    let progress = format!("{done} dari {} selesai", data.tasks.len());
    let rows = data
        .tasks
        .iter()
        .map(|(step, state)| {
            let label = match step {
                Step::Validate => "Periksa data & anggaran",
                Step::Review => "Tinjau kebijakan",
                Step::Purchase => "Buat pesanan simulasi",
                Step::Verify => "Verifikasi hasil",
            };
            let state = match state {
                TaskStatus::Done => "Selesai",
                TaskStatus::Active => "Aktif",
                TaskStatus::Paused => "Ditahan",
                TaskStatus::Queued => "Antre",
            };
            view! { <li><span>{label}</span>" "<strong>{state}</strong></li> }
        })
        .collect_view();
    let pending = matches!(data.status, RunStatus::WaitingApproval).then(|| {
        view! {
            <aside aria-labelledby="approval">
                <h2 id="approval">"Persetujuan tertunda"</h2>
                <p>"Pesanan belum dibuat. Pratinjau ini tidak menerima keputusan."</p>
            </aside>
        }
    });
    let html = view! {
        <html lang="id">
            <head>
                <meta charset="utf-8"/>
                <meta name="viewport" content="width=device-width, initial-scale=1"/>
                <title>"Pengadaan simulasi | Nusa"</title>
                <link rel="stylesheet" href="/workspace.css"/>
            </head>
            <body>
                <header><strong>"NUSA"</strong><span>"Pratinjau offline · Hanya baca"</span></header>
                <main>
                    <p class="category">"Run 01 / Pengadaan"</p>
                    <h1>{title}</h1>
                    <p class="status">{format!("Status: {status}")}</p>
                    {pending}
                    <div class="panels">
                        <section><h2>"Urutan tugas"</h2><p>{progress}</p><ol>{rows}</ol></section>
                        <section>
                            <h2>"Bukti eksekusi"</h2><p>"Jumlah catatan simulasi"</p>
                            <dl>
                                <dt>"Keputusan"</dt><dd>{data.evidence.decisions}</dd>
                                <dt>"Receipt"</dt><dd>{data.evidence.receipts}</dd>
                            </dl>
                        </section>
                    </div>
                </main>
            </body>
        </html>
    }.to_html();
    format!("<!doctype html>{html}")
}

/// This is an opt-in for the public fixture, NOT authorization for any live data.
pub fn preview_router(enabled: bool) -> Router {
    if !enabled {
        return Router::new().fallback(|| async { StatusCode::NOT_FOUND });
    }
    Router::new()
        .route(
            "/workspace",
            get(|| async {
                (
                    [
                        (header::CONTENT_SECURITY_POLICY, CSP),
                        (header::X_CONTENT_TYPE_OPTIONS, "nosniff"),
                        (header::CACHE_CONTROL, "no-store"),
                    ],
                    Html(render("Pemesanan kursi kantor".into(), sample())),
                )
            }),
        )
        .route(
            "/workspace.css",
            get(|| async {
                (
                    [
                        (header::CONTENT_TYPE, "text/css; charset=utf-8"),
                        (header::X_CONTENT_TYPE_OPTIONS, "nosniff"),
                    ],
                    CSS,
                )
            }),
        )
}
