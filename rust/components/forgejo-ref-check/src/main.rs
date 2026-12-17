#![forbid(unsafe_code)]

use nusa_forgejo_ref_check::{MAX_BYTES, compare};
use std::{env, fs, io::Read, path::Path, process::ExitCode};

fn read(path: &Path) -> Option<String> {
    let metadata = fs::symlink_metadata(path).ok()?;
    if !metadata.is_file() || metadata.len() > MAX_BYTES as u64 {
        return None;
    }
    let mut snapshot = String::new();
    fs::File::open(path)
        .ok()?
        .take(MAX_BYTES as u64 + 1)
        .read_to_string(&mut snapshot)
        .ok()?;
    Some(snapshot)
}

fn main() -> ExitCode {
    let args: Vec<_> = env::args_os().skip(1).collect();
    let [github, forgejo] = args.as_slice() else {
        eprintln!("usage: nusa-forgejo-ref-check GITHUB.refs FORGEJO.refs");
        return ExitCode::from(2);
    };
    let (Some(a), Some(b)) = (read(Path::new(github)), read(Path::new(forgejo))) else {
        eprintln!("cannot read inventories");
        return ExitCode::from(2);
    };
    let Ok(counts) = compare(&a, &b) else {
        eprintln!("invalid or incompatible inventories");
        return ExitCode::from(2);
    };
    println!(
        "matched={} missing={} extra={} different={}",
        counts.matched, counts.missing, counts.extra, counts.different
    );
    if counts.in_sync() {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    }
}
