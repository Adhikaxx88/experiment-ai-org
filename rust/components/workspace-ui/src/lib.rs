//! Read-only HTML preview. No live data adapters or actions.
#![forbid(unsafe_code)]

use std::fmt::Write;

#[derive(Clone, Copy)]
pub enum RunStatus {
    Running,
    WaitingApproval,
    Completed,
}

impl RunStatus {
    fn label(self) -> &'static str {
        match self {
            Self::Running => "Sedang berjalan",
            Self::WaitingApproval => "Menunggu persetujuan",
            Self::Completed => "Selesai",
        }
    }
}

#[derive(Clone, Copy, PartialEq)]
pub enum TaskStatus {
    Done,
    Active,
    Paused,
    Queued,
}

impl TaskStatus {
    fn label(self) -> &'static str {
        match self {
            Self::Done => "Selesai",
            Self::Active => "Aktif",
            Self::Paused => "Ditahan",
            Self::Queued => "Antre",
        }
    }
}

/// A curated catalog, not user text or a raw task payload.
#[derive(Clone, Copy)]
pub enum Step {
    Validate,
    Review,
    Purchase,
    Verify,
}

impl Step {
    fn label(self) -> &'static str {
        match self {
            Self::Validate => "Periksa data & anggaran",
            Self::Review => "Tinjau kebijakan",
            Self::Purchase => "Buat pesanan simulasi",
            Self::Verify => "Verifikasi hasil",
        }
    }
}

pub struct EvidenceCounts {
    pub decisions: u32,
    pub receipts: u32,
}

pub struct Preview<'a> {
    pub status: RunStatus,
    pub tasks: &'a [(Step, TaskStatus)],
    pub evidence: EvidenceCounts,
}

// Text nodes only. Never interpolate data into CSS, attributes, or URLs.
fn escaped(label: &str) -> String {
    let mut out = String::with_capacity(label.len());
    for ch in label.chars() {
        match ch {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&#39;"),
            _ => out.push(ch),
        }
    }
    out
}

pub fn render(view: &Preview<'_>) -> String {
    let mut html = String::from(
        r#"<!doctype html>
<html lang="id"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pengadaan simulasi | Nusa</title>
<style>"#,
    );
    html.push_str(include_str!("workspace.css"));
    html.push_str(
        r#"</style></head><body>
<header><strong>NUSA</strong><span>Pratinjau offline · Hanya baca</span></header>
<main><p class="category">Run 01 / Pengadaan</p>
<h1>Pemesanan kursi kantor</h1>"#,
    );
    writeln!(
        html,
        "<p class=\"status\">Status: {}</p>",
        escaped(view.status.label())
    )
    .unwrap();
    if matches!(view.status, RunStatus::WaitingApproval) {
        html.push_str("<aside aria-labelledby=\"approval\"><h2 id=\"approval\">Persetujuan tertunda</h2><p>Run dijeda sebelum pemesanan. Pratinjau ini tidak dapat menyetujui atau menolak permintaan.</p></aside>");
    }
    let done = view
        .tasks
        .iter()
        .filter(|(_, state)| *state == TaskStatus::Done)
        .count();
    write!(
        html,
        "<div class=\"panels\"><section><h2>Urutan tugas</h2><p>{done} dari {} selesai</p>",
        view.tasks.len()
    )
    .unwrap();
    if view.tasks.is_empty() {
        html.push_str("<p>Belum ada tugas.</p>");
    } else {
        html.push_str("<ol>");
        for &(step, state) in view.tasks {
            write!(
                html,
                "<li><span>{}</span> <strong>{}</strong></li>",
                escaped(step.label()),
                escaped(state.label())
            )
            .unwrap();
        }
        html.push_str("</ol>");
    }
    write!(html, "</section><section><h2>Bukti eksekusi</h2><p>Jumlah catatan simulasi</p><dl><dt>Keputusan</dt><dd>{}</dd><dt>Receipt</dt><dd>{}</dd></dl></section></div></main></body></html>",view.evidence.decisions,view.evidence.receipts).unwrap();
    html
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn escapes_text_including_markup_and_quotes() {
        assert_eq!(
            escaped(r#"</span><script>"a&b" '✓'</script>"#),
            "&lt;/span&gt;&lt;script&gt;&quot;a&amp;b&quot; &#39;✓&#39;&lt;/script&gt;"
        );
    }

    #[test]
    fn empty_run_has_no_false_approval() {
        for status in [RunStatus::Running, RunStatus::Completed] {
            let html = render(&Preview {
                status,
                tasks: &[],
                evidence: EvidenceCounts {
                    decisions: 0,
                    receipts: 0,
                },
            });
            assert!(html.contains("Belum ada tugas."));
            assert!(!html.contains("<aside"));
            assert!(html.contains(status.label()));
        }
    }
}
