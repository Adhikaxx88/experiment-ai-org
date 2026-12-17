//! Disposable staging for untrusted bytes. This is not document validation.
#![forbid(unsafe_code)]
use std::{
    fs::File,
    io::{self, Read},
    path::Path,
};

/// Hard per-stream ceiling, not a concurrency or disk quota.
pub const MAX_BYTES: u64 = 16 * 1024 * 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Signature {
    Pdf,
    Png,
    Jpeg,
}

/// Only a read-only descriptor escapes. Drop closes it.
pub struct Staged {
    pub signature: Signature,
    pub bytes: u64,
    pub reader: File,
}

/// The caller supplies a stable service-owned private directory and a fresh
/// internal ID, never a display filename or a request-controlled path.
/// Apply authentication, concurrency limits and read deadlines upstream.
pub fn stage(root: &Path, id: u128, source: impl Read, limit: u64) -> io::Result<Staged> {
    use io::ErrorKind::{InvalidData, InvalidInput};
    if !(8..=MAX_BYTES).contains(&limit) {
        return Err(io::Error::new(InvalidInput, "invalid byte limit"));
    }
    let mut input = source.take(limit + 1);
    let mut prefix = [0; 8];
    input.read_exact(&mut prefix)?;
    let signature = if prefix.starts_with(b"%PDF-") {
        Signature::Pdf
    } else if prefix == *b"\x89PNG\r\n\x1a\n" {
        Signature::Png
    } else if prefix.starts_with(b"\xff\xd8\xff") {
        Signature::Jpeg
    } else {
        return Err(io::Error::new(InvalidData, "unsupported signature"));
    };

    let (mut writer, reader) = disposable(root, id)?;
    let mut stream = prefix.as_slice().chain(input);
    let mut buf = [0; 8192];
    let mut bytes = 0;
    loop {
        let count = match stream.read(&mut buf) {
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            result => result?,
        };
        if count == 0 {
            break;
        }
        bytes += count as u64;
        if bytes > limit {
            return Err(io::Error::new(InvalidData, "attachment too large"));
        }
        io::Write::write_all(&mut writer, &buf[..count])?;
    }
    io::Write::flush(&mut writer)?;
    Ok(Staged {
        signature,
        bytes,
        reader,
    })
}

#[cfg(unix)]
fn disposable(root: &Path, id: u128) -> io::Result<(File, File)> {
    use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
    let meta = root.symlink_metadata()?;
    if !meta.is_dir() || meta.permissions().mode() & 0o077 != 0 {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "private staging directory required",
        ));
    }
    let path = root.join(format!("intake-{id:032x}"));
    let writer = File::options()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&path)?;
    // Unlink even on read-open failure. Never write payload bytes to a named file.
    let reader = File::open(&path);
    std::fs::remove_file(&path)?;
    Ok((writer, reader?))
}

#[cfg(not(unix))]
fn disposable(_: &Path, _: u128) -> io::Result<(File, File)> {
    Err(io::Error::new(
        io::ErrorKind::Unsupported,
        "Unix private staging required",
    ))
}
