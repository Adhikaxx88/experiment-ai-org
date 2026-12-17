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

const CSS: &str = concat!(
    include_str!("../../workspace-ui/src/workspace.css"),
    "\n",
    include_str!("accessibility.css"),
);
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
    let meter = (!data.tasks.is_empty()).then(|| {
        view! { <progress aria-label="Penyelesaian tugas" value=done max=data.tasks.len()></progress> }
    });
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
                <a class="skip-link" href="#run-detail">"Langsung ke detail run"</a>
                <header><strong>"NUSA"</strong><span>"Pratinjau offline · Hanya baca"</span></header>
                <main id="run-detail" tabindex="-1">
                    <p class="category">"Run 01 / Pengadaan"</p>
                    <h1>{title}</h1>
                    <p class="status"><strong>"Status run: "</strong>{status}</p>
                    <nav class="run-nav" aria-label="Bagian detail run">
                        <a href="#run-tasks">"Urutan tugas"</a>
                        <a href="#run-evidence">"Bukti eksekusi"</a>
                    </nav>
                    {pending}
                    <div class="panels">
                        <section aria-labelledby="run-tasks">
                            <h2 id="run-tasks" tabindex="-1">"Urutan tugas"</h2>
                            <p>{progress}</p>
                            {meter}
                            {if data.tasks.is_empty() {
                                view! { <p>"Belum ada tugas."</p> }.into_any()
                            } else {
                                view! { <ol>{rows}</ol> }.into_any()
                            }}
                        </section>
                        <section aria-labelledby="run-evidence">
                            <h2 id="run-evidence" tabindex="-1">"Bukti eksekusi"</h2><p>"Jumlah catatan simulasi"</p>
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

#[cfg(test)]
mod tests {
    use super::*;
    use axum::{
        body::{to_bytes, Body},
        http::{Method, Request},
        response::Response,
    };
    use tower::ServiceExt;

    async fn request(enabled: bool, method: Method, uri: &str) -> Response {
        preview_router(enabled)
            .oneshot(
                Request::builder()
                    .method(method)
                    .uri(uri)
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap()
    }

    async fn body_text(response: Response) -> String {
        String::from_utf8(
            to_bytes(response.into_body(), 16384)
                .await
                .unwrap()
                .to_vec(),
        )
        .unwrap()
    }

    #[tokio::test]
    async fn serves_semantic_read_only_fixture() {
        let res = request(true, Method::GET, "/workspace?title=Injected").await;
        assert_eq!(res.status(), StatusCode::OK);
        assert_eq!(
            res.headers()[header::CONTENT_TYPE],
            "text/html; charset=utf-8"
        );
        assert_eq!(res.headers()[header::CONTENT_SECURITY_POLICY], CSP);
        assert_eq!(res.headers()[header::CACHE_CONTROL], "no-store");
        assert_eq!(res.headers()[header::X_CONTENT_TYPE_OPTIONS], "nosniff");
        let html = body_text(res).await;
        for label in [
            "<!doctype html>",
            "<html lang=\"id\">",
            r#"<main id="run-detail" tabindex="-1">"#,
            "<h1>Pemesanan kursi kantor</h1>",
            "Menunggu persetujuan",
            "Persetujuan tertunda",
            "2 dari 4 selesai",
            "Periksa data &amp; anggaran",
            "Ditahan",
            "Antre",
            "Keputusan</dt><dd>2",
            "Receipt</dt><dd>0",
        ] {
            assert!(html.contains(label), "missing: {label}; {html}");
        }
        assert_eq!(html.matches("<li>").count(), 4);
        for forbidden in [
            "Injected", "<script", "<button", "<form", "<input", "<iframe", "http://", "https://",
        ] {
            assert!(!html.contains(forbidden), "forbidden: {forbidden}");
        }
        let css = request(true, Method::GET, "/workspace.css").await;
        assert_eq!(
            css.headers()[header::CONTENT_TYPE],
            "text/css; charset=utf-8"
        );
        assert_eq!(body_text(css).await, CSS);
    }

    #[tokio::test]
    async fn disabled_router_exposes_nothing() {
        for uri in ["/workspace?enabled=true", "/workspace.css"] {
            let res = request(false, Method::GET, uri).await;
            assert_eq!(res.status(), StatusCode::NOT_FOUND);
            assert!(body_text(res).await.is_empty());
        }
    }

    #[tokio::test]
    async fn no_approval_or_mutation() {
        assert_eq!(
            request(true, Method::POST, "/workspace/approve")
                .await
                .status(),
            StatusCode::NOT_FOUND
        );
        for method in [Method::POST, Method::PUT, Method::PATCH, Method::DELETE] {
            assert_eq!(
                request(true, method, "/workspace").await.status(),
                StatusCode::METHOD_NOT_ALLOWED
            );
        }
    }

    #[test]
    fn links_target_focusable_sections_and_progress_has_a_text_alternative() {
        let html = render("Contoh".into(), sample());
        for (id, label) in [
            ("run-detail", "Langsung ke detail run"),
            ("run-tasks", "Urutan tugas"),
            ("run-evidence", "Bukti eksekusi"),
        ] {
            assert!(html.contains(&format!("href=\"#{id}\">{label}")));
            assert_eq!(
                html.matches(&format!("id=\"{id}\" tabindex=\"-1\""))
                    .count(),
                1
            );
        }
        for id in ["run-tasks", "run-evidence"] {
            assert!(html.contains(&format!("<section aria-labelledby=\"{id}\">")));
        }
        assert!(html.contains(r#"<progress aria-label="Penyelesaian tugas" value="2" max="4">"#));
        assert!(html.contains("2 dari 4 selesai"));
        assert!(html.contains("Status run: "));
        assert!(!html.contains("aria-live"));
        assert!(CSS.contains(".skip-link:focus"));
        assert!(CSS.contains("a:focus-visible"));
    }

    #[test]
    fn empty_run_does_not_render_invalid_progress_or_empty_list() {
        let html = render(
            "Kosong".into(),
            Preview {
                tasks: &[],
                ..sample()
            },
        );
        assert!(html.contains("Belum ada tugas."));
        assert!(!html.contains("<progress"));
        assert!(!html.contains("<ol>"));
    }

    #[test]
    fn title_is_text_not_html() {
        let html = render("</h1><script>bad()</script>&".into(), sample());
        assert!(!html.contains("<script"));
        assert!(html.contains("&lt;script"));
        assert!(html.contains("&amp;</h1>"));
    }

    #[test]
    fn running_does_not_imply_pending_approval() {
        let html = render(
            "Contoh".into(),
            Preview {
                status: RunStatus::Running,
                ..sample()
            },
        );
        assert!(html.contains("Sedang berjalan"));
        assert!(!html.contains("<aside"));
    }
}
