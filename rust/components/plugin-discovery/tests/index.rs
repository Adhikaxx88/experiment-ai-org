use nusa_plugin_discovery::{Error, Index, Page, Release};

fn row(name: &str, version: &str) -> Release {
    Release {
        name: name.into(),
        version: version.into(),
        tags: vec!["Human Resources".into()],
    }
}

fn page(cursor: Option<&str>, next: Option<&str>, entries: Vec<Release>) -> Page {
    Page {
        registry: "local.example".into(),
        snapshot: "a".into(),
        cursor: cursor.map(String::from),
        next: next.map(String::from),
        entries,
    }
}

#[test]
fn identity_alias_and_version() {
    let mut index = Index::new("local.example").unwrap();
    let mut qa = row("io.github.team/issues", "1");
    qa.tags = vec!["QA".into(), "IT".into()];
    index
        .replace(
            "a",
            3,
            [page(
                None,
                None,
                vec![
                    qa,
                    row("io.github.team/issues", "1.0"),
                    row("org.other/issues", "1"),
                ],
            )],
        )
        .unwrap();
    assert_eq!(index.server_count(), 2);
    assert_eq!(index.release_count(), 3);
    assert!(index.contains("io.github.team/issues", "1"));
    assert!(!index.contains("io.github.team/issues", "1.0.0"));
    assert!(!index.contains("org.other/issues", "1.0"));
    for term in ["HR", "sdm", "human resources", "issues"] {
        assert_eq!(index.search(term).count(), 2);
    }
    for term in ["IT", "quality assurance", "QA", "io.github.team/issues"] {
        let mut hits = index.search(term);
        let hit = hits.next().unwrap();
        assert_eq!(hit.registry, "local.example");
        assert_eq!(hit.name, "io.github.team/issues");
        assert_eq!(hit.versions().collect::<Vec<_>>(), ["1", "1.0"]);
        assert!(hits.next().is_none());
    }
}

#[test]
fn no_install_or_activation_on_discovery() {
    let mut index = Index::new("local.example").unwrap();
    let mut entry = row("io.github.example/run", "1");
    entry.tags = vec!["install".into(), "activate".into()];
    index
        .replace("a", 1, [page(None, None, vec![entry])])
        .unwrap();
    for term in ["activate", "install"] {
        let hit = index.search(term).next().unwrap();
        assert_eq!(hit.name, "io.github.example/run");
    }
    assert_eq!(index.search("it").count(), 0);
    assert_eq!(index.snapshot(), Some("a"));
}

#[test]
fn thousand_distinct_servers_in_ten_pages() {
    let mut index = Index::new("local.example").unwrap();
    let pages = (0..10).map(|i| {
        page(
            (i > 0).then_some(i.to_string()).as_deref(),
            (i < 9).then_some((i + 1).to_string()).as_deref(),
            (0..100)
                .map(|j| row(&format!("io.example{}/shared", 100 * i + j), "v1"))
                .collect(),
        )
    });
    index.replace("a", 1000, pages).unwrap();
    assert_eq!(index.server_count(), 1000);
    assert_eq!(index.search("shared").count(), 1000);
    assert_eq!(index.search("hr").skip(980).take(50).count(), 20);
}

#[test]
fn malformed_or_incomplete_refresh_preserves_last_snapshot() {
    let mut index = Index::new("local.example").unwrap();
    let mut seed = page(None, None, vec![row("org.safe/support", "old")]);
    seed.snapshot = "original".into();
    index.replace("original", 1, [seed]).unwrap();
    let start = || page(None, Some("cursor"), vec![row("org.new/app", "2")]);
    let end = || page(Some("cursor"), None, vec![row("org.new/app", "3")]);
    let mut wrong = end();
    wrong.registry = "other".into();
    let mut mixed = end();
    mixed.snapshot = "b".into();
    let mut cyclic = end();
    cyclic.next = Some("cursor".into());
    let mut skipped = end();
    skipped.cursor = Some("unexpected".into());
    let mut invalid = end();
    invalid.entries[0].name = "app".into();
    let mut duplicate = end();
    duplicate.entries[0].version = "2".into();
    let mut early = start();
    early.next = None;
    for (pages, reason) in [
        (vec![], Error::Incomplete),
        (vec![start()], Error::Incomplete),
        (vec![early], Error::Incomplete),
        (vec![start(), wrong], Error::WrongSource),
        (vec![start(), mixed], Error::WrongSource),
        (vec![start(), cyclic], Error::BadCursor),
        (vec![start(), skipped], Error::BadCursor),
        (vec![start(), end(), end()], Error::BadCursor),
        (vec![start(), invalid], Error::InvalidIdentity),
        (vec![start(), duplicate], Error::DuplicateRelease),
    ] {
        assert_eq!(index.replace("a", 2, pages), Err(reason));
        assert_eq!(index.snapshot(), Some("original"));
        assert!(index.contains("org.safe/support", "old"));
        assert_eq!(index.release_count(), 1);
    }
    index.replace("a", 2, [start(), end()]).unwrap();
    assert!(!index.contains("org.safe/support", "old"));
    assert_eq!(index.snapshot(), Some("a"));
}

#[test]
fn bounded_metadata_only() {
    let mut index = Index::new("local.example").unwrap();
    assert_eq!(index.replace("a", 20_001, []), Err(Error::Limit));
    let mut entry = row("org.good/a", "1");
    entry.tags = vec!["a".repeat(49)];
    assert_eq!(
        index.replace("a", 1, [page(None, None, vec![entry])]),
        Err(Error::InvalidTag)
    );
    let entries = (0..501)
        .map(|i| row("org.good/test", &i.to_string()))
        .collect();
    assert_eq!(
        index.replace("a", 501, [page(None, None, entries)]),
        Err(Error::Limit)
    );
    assert_eq!(index.snapshot(), None);
}
