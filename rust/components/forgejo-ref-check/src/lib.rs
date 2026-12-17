//! Compare two complete, trusted exports of branch and tag tips, without Git access.
#![forbid(unsafe_code)]

use std::collections::BTreeMap;

pub const MAX_BYTES: usize = 8 * 1024 * 1024;
const MAX_REFS: usize = 50_000;

#[derive(Debug, PartialEq, Eq)]
pub enum Invalid {
    Size,
    Format,
    Duplicate,
    ObjectFormat,
}

#[derive(Debug, Default, PartialEq, Eq)]
pub struct Counts {
    pub matched: usize,
    pub missing: usize,
    pub extra: usize,
    pub different: usize,
}

impl Counts {
    pub fn in_sync(&self) -> bool {
        self.missing == 0 && self.extra == 0 && self.different == 0
    }
}

fn valid_ref(name: &str) -> bool {
    let Some(short) = name
        .strip_prefix("refs/heads/")
        .or_else(|| name.strip_prefix("refs/tags/"))
    else {
        return false;
    };
    name.len() <= 1024
        && !short.contains("..")
        && !short.ends_with('.')
        && short
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-/".contains(&b))
        && short
            .split('/')
            .all(|part| !part.is_empty() && !part.starts_with('.') && !part.ends_with(".lock"))
}

fn parse<'a>(
    snapshot: &'a str,
    width: &mut Option<usize>,
) -> Result<BTreeMap<&'a str, &'a str>, Invalid> {
    if snapshot.is_empty() || snapshot.len() > MAX_BYTES {
        return Err(Invalid::Size);
    }
    let mut refs = BTreeMap::new();
    for line in snapshot.lines() {
        if refs.len() >= MAX_REFS {
            return Err(Invalid::Size);
        }
        let (oid, name) = line.split_once(' ').ok_or(Invalid::Format)?;
        if !valid_ref(name) {
            return Err(Invalid::Format);
        }
        if !matches!(oid.len(), 40 | 64)
            || oid.bytes().all(|b| b == b'0')
            || !oid
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
            || *width.get_or_insert(oid.len()) != oid.len()
        {
            return Err(Invalid::ObjectFormat);
        }
        if refs.insert(name, oid).is_some() {
            return Err(Invalid::Duplicate);
        }
    }
    Ok(refs)
}

/// Missing = only on GitHub. Extra = only on Forgejo. Different = same full
/// ref name but distinct direct object IDs, including annotated tag objects.
pub fn compare(github: &str, forgejo: &str) -> Result<Counts, Invalid> {
    let mut width = None;
    let expected = parse(github, &mut width)?;
    let mut actual = parse(forgejo, &mut width)?;
    let mut counts = Counts::default();
    for (name, oid) in expected {
        match actual.remove(name) {
            None => counts.missing += 1,
            Some(other) if other == oid => counts.matched += 1,
            Some(_) => counts.different += 1,
        }
    }
    counts.extra = actual.len();
    Ok(counts)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn row(c: char, name: &str) -> String {
        format!("{} {name}\n", c.to_string().repeat(40))
    }

    #[test]
    fn order_and_newlines_are_irrelevant() {
        let a = row('1', "refs/heads/feature/demo");
        let b = row('a', "refs/tags/v0.1.0");
        let rhs = format!("{b}{a}").replace('\n', "\r\n");
        let counts = compare(&format!("{a}{b}"), rhs.trim_end()).unwrap();
        assert!(counts.in_sync());
        assert_eq!(counts.matched, 2);
    }

    #[test]
    fn names_are_case_sensitive_and_namespaced() {
        let a = row('1', "refs/heads/v1");
        let b = row('2', "refs/tags/v1");
        let c = row('2', "refs/tags/V1");
        let d = row('3', "refs/heads/v1");
        assert_eq!(
            compare(&format!("{a}{b}"), &format!("{c}{d}")),
            Ok(Counts {
                matched: 0,
                missing: 1,
                extra: 1,
                different: 1
            })
        );
    }

    #[test]
    fn reject_duplicates_even_when_identical() {
        let a = row('1', "refs/heads/main");
        for b in ['1', '2'] {
            assert_eq!(
                compare(&a, &format!("{a}{}", row(b, "refs/heads/main"))),
                Err(Invalid::Duplicate)
            );
        }
    }

    #[test]
    fn reject_unknown_namespaces_or_unsafe_names() {
        let valid = row('1', "refs/heads/main");
        for name in [
            "HEAD",
            "refs/pull/1/head",
            "refs/remotes/a",
            "refs/tags/",
            "refs/tags/x^{}",
            "refs/heads/.hide",
            "refs/heads/x..y",
            "refs/tags/a.lock/b",
            "refs/heads/a//b",
            "refs/heads/a b",
            "refs/heads/x.",
            "refs/heads/x\0",
            "refs/tags/a\r",
            "refs/heads/é",
            " refs/heads/main",
        ] {
            assert!(
                compare(row('1', name).trim_end_matches('\n'), &valid).is_err(),
                "{name:?}"
            );
        }
    }

    #[test]
    fn reject_abbreviated_null_uppercase_and_mixed_ids() {
        let valid = row('b', "refs/heads/main");
        let sha256 = format!("{} refs/heads/main", "a".repeat(64));
        assert!(compare(&sha256, &sha256).unwrap().in_sync());
        for other in [
            row('0', "refs/heads/a"),
            row('A', "refs/heads/a"),
            row('g', "refs/heads/a"),
            "abcd refs/heads/a".into(),
            sha256,
        ] {
            assert_eq!(compare(&valid, &other), Err(Invalid::ObjectFormat));
        }
    }

    #[test]
    fn reject_empty_malformed_and_excessive_inventories() {
        let valid = row('1', "refs/heads/main");
        let excessive: String = (0..=MAX_REFS)
            .map(|i| row('b', &format!("refs/tags/{i}")))
            .collect();
        for bad in [
            "",
            "\n",
            "x",
            "ref: refs/heads/main",
            &format!("{valid}\n"),
            &"x".repeat(MAX_BYTES + 1),
            &excessive,
        ] {
            assert!(compare(&valid, bad).is_err());
        }
    }
}
