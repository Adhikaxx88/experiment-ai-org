use std::{
    collections::BTreeMap,
    fs,
    path::{Path, PathBuf},
    process::Command,
    time::SystemTime,
};

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let n = SystemTime::now()
            .duration_since(SystemTime::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = std::env::temp_dir().join(format!("nusa-ref-check-{}-{n}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }

    fn git(&self, repo: &str, args: &[&str]) -> Vec<u8> {
        // Never inherit a checkout, credential helper, hooks or signing settings.
        let out = Command::new("git")
            .current_dir(self.0.join(repo))
            .env_clear()
            .env("PATH", std::env::var_os("PATH").unwrap())
            .env("GIT_CONFIG_NOSYSTEM", "1")
            .env("HOME", &self.0)
            .env("GIT_AUTHOR_DATE", "2025-01-01T00:00:00Z")
            .env("GIT_COMMITTER_DATE", "2025-01-01T00:00:00Z")
            .args([
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
            ])
            .args(args)
            .output()
            .unwrap();
        assert!(
            out.status.success(),
            "git {args:?}: {}",
            String::from_utf8_lossy(&out.stderr)
        );
        out.stdout
    }

    fn prepare(&self, repo: &str, message: &str) {
        fs::create_dir(self.0.join(repo)).unwrap();
        self.git(repo, &["init", "-q", "-b", "main"]);
        self.git(repo, &["commit", "--allow-empty", "-qm", "base"]);
        self.git(repo, &["tag", "-a", "v1", "-m", message]);
        fs::write(
            self.0.join(format!("{repo}.refs")),
            self.git(repo, &["show-ref", "--heads", "--tags"]),
        )
        .unwrap();
    }

    fn run(&self, args: &[&str], code: i32, summary: &str) {
        let before = snapshot(&self.0);
        let out = Command::new(env!("CARGO_BIN_EXE_nusa-forgejo-ref-check"))
            .current_dir(&self.0)
            .args(args)
            .output()
            .unwrap();
        assert_eq!(snapshot(&self.0), before);
        assert_eq!(out.status.code(), Some(code));
        assert_eq!(out.stdout, summary.as_bytes());
        assert_eq!(out.stderr.is_empty(), code != 2);
        assert!(!String::from_utf8_lossy(&out.stderr).contains("private"));
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

fn snapshot(dir: &Path) -> BTreeMap<PathBuf, Vec<u8>> {
    let mut map = BTreeMap::new();
    for entry in fs::read_dir(dir).unwrap() {
        let p = entry.unwrap().path();
        if p.is_dir() {
            map.extend(snapshot(&p));
        } else {
            map.insert(p.clone(), fs::read(p).unwrap());
        }
    }
    map
}

#[test]
fn same_commit_different_annotated_tag_is_drift_and_inputs_are_unchanged() {
    let fx = Fixture::new();
    fx.prepare("github", "first");
    fx.prepare("forgejo", "second");
    fx.prepare("equal", "first");
    fx.run(
        &["github.refs", "equal.refs"],
        0,
        "matched=2 missing=0 extra=0 different=0\n",
    );
    fx.run(
        &["github.refs", "forgejo.refs"],
        1,
        "matched=1 missing=0 extra=0 different=1\n",
    );
}

#[test]
fn rejected_input_never_reveals_contents_or_paths() {
    let fx = Fixture::new();
    fs::write(fx.0.join("a"), "private").unwrap();
    fs::write(fx.0.join("b"), [0xff]).unwrap();
    for args in [
        &[][..],
        &["private", "a"],
        &["a", "a"],
        &["a", "b"],
        &["a", "."],
    ] {
        fx.run(args, 2, "");
    }
}
