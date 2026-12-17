#![cfg(unix)]
use nusa_document_intake::{stage, Signature, MAX_BYTES};
use std::{
    fs,
    io::{self, ErrorKind, Read, Write},
    os::unix::fs::{symlink, DirBuilderExt, MetadataExt, PermissionsExt},
    path::PathBuf,
};
struct Root(PathBuf);
impl Root {
    fn new(case: &str) -> Self {
        let path = std::env::temp_dir().join(format!("nusa-intake-{}-{case}", std::process::id()));
        fs::DirBuilder::new().mode(0o700).create(&path).unwrap();
        Self(path)
    }
}
impl Drop for Root {
    fn drop(&mut self) {
        fs::remove_dir(&self.0).unwrap();
    }
}
const PDF: &[u8] = b"%PDF-1.6";

#[test]
fn preserves_bytes_at_exact_limit_in_anonymous_read_only_file() {
    let r = Root::new("stream");
    for (header, kind) in [
        (PDF, Signature::Pdf),
        (b"\x89PNG\r\n\x1a\n", Signature::Png),
        (b"\xff\xd8\xff12345", Signature::Jpeg),
    ] {
        let payload = [header, &[42; 17000]].concat();
        let mut output = stage(&r.0, 42, &payload[..], payload.len() as u64).unwrap();
        assert_eq!(output.signature, kind);
        assert_eq!(output.bytes, payload.len() as u64);
        let meta = output.reader.metadata().unwrap();
        assert_eq!(meta.nlink(), 0);
        assert_eq!(meta.permissions().mode() & 0o077, 0);
        assert!(output.reader.write_all(b"!").is_err());
        let mut actual = Vec::new();
        output.reader.read_to_end(&mut actual).unwrap();
        assert_eq!(actual, payload);
    }
}

#[test]
fn rejects_bad_headers_and_invalid_limits() {
    let r = Root::new("invalid");
    for (input, limit, kind) in [
        (b"bad data".as_slice(), 8, ErrorKind::InvalidData),
        (b"abc", 8, ErrorKind::UnexpectedEof),
        (PDF, 7, ErrorKind::InvalidInput),
        (PDF, MAX_BYTES + 1, ErrorKind::InvalidInput),
    ] {
        assert_eq!(stage(&r.0, 0, input, limit).err().unwrap().kind(), kind);
    }
}

#[test]
fn reads_only_one_extra_byte_on_overflow() {
    let r = Root::new("large");
    let mut input = io::Cursor::new(b"%PDF-1.6extra");
    assert_eq!(
        stage(&r.0, 1, &mut input, 8).err().unwrap().kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(input.position(), 9);
}

#[test]
fn interrupted_transfer_leaves_no_named_bytes() {
    struct Broken;
    impl Read for Broken {
        fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
            Err(ErrorKind::ConnectionReset.into())
        }
    }
    let r = Root::new("broken");
    assert_eq!(
        stage(&r.0, 1, PDF.chain(Broken), 64).err().unwrap().kind(),
        ErrorKind::ConnectionReset
    );
}

#[test]
fn collision_never_overwrites_or_unlinks_existing_file() {
    let r = Root::new("exists");
    let path = r.0.join(format!("intake-{:032x}", 1));
    fs::write(&path, b"keep").unwrap();
    assert_eq!(
        stage(&r.0, 1, PDF, 8).err().unwrap().kind(),
        ErrorKind::AlreadyExists
    );
    assert_eq!(fs::read(&path).unwrap(), b"keep");
    fs::remove_file(path).unwrap();
}

#[test]
fn refuses_symlink_and_shared_roots() {
    let r = Root::new("permission");
    let link = r.0.join("link");
    symlink(&r.0, &link).unwrap();
    assert_eq!(
        stage(&link, 1, PDF, 8).err().unwrap().kind(),
        ErrorKind::PermissionDenied
    );
    fs::remove_file(link).unwrap();
    fs::set_permissions(&r.0, fs::Permissions::from_mode(0o755)).unwrap();
    assert_eq!(
        stage(&r.0, 1, PDF, 8).err().unwrap().kind(),
        ErrorKind::PermissionDenied
    );
}
