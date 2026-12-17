//! A synthetic example, not a connection to the live workspace.
use nusa_workspace_ui::{render, EvidenceCounts, Preview, RunStatus, Step, TaskStatus};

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

fn main() {
    println!("{}", render(&sample()));
}

#[test]
fn preview_is_read_only_and_shows_counts() {
    let html = render(&sample());
    for required in [
        "Pratinjau offline",
        "Menunggu persetujuan",
        "Persetujuan tertunda",
        "2 dari 4 selesai",
        "Periksa data &amp; anggaran",
        "Ditahan",
        "Antre",
        "Keputusan</dt><dd>2",
        "Receipt</dt><dd>0",
        "default-src 'none'",
        "form-action 'none'",
    ] {
        assert!(html.contains(required), "missing: {required}");
    }
    for forbidden in [
        "<button", "<form", "<script", "<input", "<iframe", "href=", "src=", "url(",
    ] {
        assert!(
            !html.to_ascii_lowercase().contains(forbidden),
            "unexpected: {forbidden}"
        );
    }
}
