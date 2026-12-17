use http::{HeaderMap, StatusCode};
use nusa_api_ingress::{MAX_BYTES, Rejection, preflight};
use std::{
    io::{self, Read},
    num::NonZeroU128,
};

fn headers() -> HeaderMap {
    let mut h = HeaderMap::new();
    h.insert("content-type", "application/json".parse().unwrap());
    h
}

struct Unread;
impl Read for Unread {
    fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
        panic!("body read before header rejection")
    }
}

#[test]
fn rejects_ambiguous_media_before_reading() {
    for value in [
        "text/json",
        "application/jsonp",
        "application/json,application/json",
        "application/json; charset=latin1",
        "application/json; charset=utf-8;charset=utf-8",
        "application/json;foo=utf-8",
        "application/json;",
        "application/json; charset=\"utf-8",
    ] {
        let mut h = headers();
        h.insert("Content-Type", value.parse().unwrap());
        assert_eq!(
            preflight(&h, Unread).unwrap_err(),
            Rejection::UnsupportedMedia
        );
    }
}

#[test]
fn singletons_reject_duplicate_and_conflicting_values() {
    let mut h = headers();
    h.insert("Content-Length", 2.into());
    for (key, value) in [
        ("Content-Type", "application/json"),
        ("Content-Type", "text/plain"),
        ("Content-Length", "2"),
        ("Content-Length", "3"),
    ] {
        let mut dup = h.clone();
        dup.append(key, value.parse().unwrap());
        assert_eq!(
            preflight(&dup, Unread).unwrap_err(),
            Rejection::DuplicateHeader
        );
    }
    for (key, value) in [
        ("Transfer-Encoding", "chunked"),
        ("Content-Encoding", "gzip"),
    ] {
        let mut encoded = h.clone();
        encoded.insert(key, value.parse().unwrap());
        assert_eq!(
            preflight(&encoded, Unread).unwrap_err(),
            Rejection::UnsupportedEncoding
        );
    }
}

#[test]
fn malformed_and_oversize_declarations_do_not_read() {
    let mut h = headers();
    for val in ["", "2,2", "-1", "+1", "0x10", "2 2", "1.0"] {
        h.insert("content-length", val.parse().unwrap());
        assert_eq!(preflight(&h, Unread).unwrap_err(), Rejection::InvalidLength);
    }
    for val in [(MAX_BYTES + 1).to_string(), "9".repeat(128)] {
        h.insert("content-length", val.parse().unwrap());
        assert_eq!(preflight(&h, Unread).unwrap_err(), Rejection::TooLarge);
    }
}

#[test]
fn exactly_at_cap_and_single_sentinel_byte() {
    let mut body = vec![b' '; MAX_BYTES + 100];
    body[..2].copy_from_slice(b"{}");
    let mut h = headers();
    for declared in [false, true] {
        if declared {
            h.insert("content-length", MAX_BYTES.into());
        }
        assert!(preflight(&h, &body[..MAX_BYTES]).is_ok());
        let mut stream = body.as_slice();
        assert_eq!(preflight(&h, &mut stream).unwrap_err(), Rejection::TooLarge);
        assert_eq!(stream.len(), 99);
    }
}

#[test]
fn declared_length_must_match_both_directions() {
    let mut h = headers();
    h.insert("content-length", 2.into());
    let mut stream = &b"{}    "[..];
    assert_eq!(
        preflight(&h, &mut stream).unwrap_err(),
        Rejection::InvalidLength
    );
    assert_eq!(stream.len(), 3);
    assert_eq!(
        preflight(&h, &b"0"[..]).unwrap_err(),
        Rejection::InvalidLength
    );
}

#[test]
fn rejects_malformed_json_and_invalid_utf8() {
    for body in [&b""[..], b"{", b"\"bad\xff\"", b"{} null"] {
        assert_eq!(
            preflight(&headers(), body).unwrap_err(),
            Rejection::InvalidJson
        );
    }
}

#[test]
fn secrets_never_reach_debug_or_error_envelope() {
    const MARKER: &str = "Bearer synthetic-private-marker";
    let mut h = headers();
    h.insert("Authorization", MARKER.parse().unwrap());
    h.insert("X-Request-Id", MARKER.parse().unwrap());
    h.insert(
        "Traceparent",
        "00-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-bbbbbbbbbbbbbbbb-01"
            .parse()
            .unwrap(),
    );
    let json = format!(r#"{{"secret":"{MARKER}"}}"#);
    let accepted = preflight(&h, json.as_bytes()).unwrap();
    assert_eq!(format!("{accepted:?}"), "JsonBody([redacted])");
    struct Broken;
    impl Read for Broken {
        fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
            Err(io::Error::other(MARKER))
        }
    }
    let errors = [
        preflight(&h, Broken).unwrap_err(),
        preflight(&h, MARKER.as_bytes()).unwrap_err(),
    ];
    assert_eq!(errors, [Rejection::ReadFailed, Rejection::InvalidJson]);
    for err in errors {
        let response = err.response(NonZeroU128::new(42).unwrap());
        assert!(!format!("{err:?} {response:?}").contains(MARKER));
        assert_eq!(response.status(), StatusCode::BAD_REQUEST);
        assert_eq!(response.headers()["cache-control"], "no-store");
        assert_eq!(response.headers()["x-content-type-options"], "nosniff");
        assert_eq!(response.headers()["content-type"], "application/json");
        assert_eq!(
            serde_json::from_str::<serde_json::Value>(response.body()).unwrap(),
            serde_json::json!({"error":{"code":"INVALID","trace_id":"0000000000000000000000000000002a"}})
        );
    }
}
