#![forbid(unsafe_code)]
//! JSON preflight for body-bearing T04 routes. Not a transport or authorizer.

use http::{
    HeaderMap, HeaderName, Response, StatusCode,
    header::{
        CACHE_CONTROL, CONTENT_ENCODING, CONTENT_LENGTH, CONTENT_TYPE, TRANSFER_ENCODING,
        X_CONTENT_TYPE_OPTIONS,
    },
};
use std::{fmt, io::Read, num::NonZeroU128};

pub const MAX_BYTES: usize = 256 * 1024;

/// Internal log-safe categories. No header, body, parser or I/O error text.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Rejection {
    DuplicateHeader,
    UnsupportedMedia,
    UnsupportedEncoding,
    InvalidLength,
    TooLarge,
    ReadFailed,
    InvalidJson,
}

impl Rejection {
    /// T04 reports all invalid bodies as 400. Use a fresh server trace, not a client ID.
    pub fn response(self, server_trace: NonZeroU128) -> Response<String> {
        let body = serde_json::json!({
            "error": { "code": "INVALID", "trace_id": format!("{server_trace:032x}") }
        });
        let mut response = Response::new(body.to_string());
        *response.status_mut() = StatusCode::BAD_REQUEST;
        let headers = response.headers_mut();
        headers.insert(
            CONTENT_TYPE,
            http::HeaderValue::from_static("application/json"),
        );
        headers.insert(CACHE_CONTROL, http::HeaderValue::from_static("no-store"));
        headers.insert(
            X_CONTENT_TYPE_OPTIONS,
            http::HeaderValue::from_static("nosniff"),
        );
        response
    }
}

/// Preserve original bytes: do not collapse duplicate keys before route schema checks.
pub struct JsonBody(Vec<u8>);

impl JsonBody {
    pub fn as_bytes(&self) -> &[u8] {
        &self.0
    }
}

impl fmt::Debug for JsonBody {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("JsonBody([redacted])")
    }
}

fn singleton(headers: &HeaderMap, key: HeaderName) -> Result<Option<&[u8]>, Rejection> {
    let mut values = headers.get_all(key).iter();
    let first = values.next().map(|v| v.as_bytes());
    if values.next().is_some() {
        return Err(Rejection::DuplicateHeader);
    }
    Ok(first)
}

fn json_type(raw: &[u8]) -> bool {
    let Ok(value) = std::str::from_utf8(raw) else {
        return false;
    };
    let ows = [' ', '\t'];
    let mut parts = value.split(';');
    if !parts
        .next()
        .unwrap_or_default()
        .trim_matches(ows)
        .eq_ignore_ascii_case("application/json")
    {
        return false;
    }
    let Some(param) = parts.next() else {
        return true;
    };
    let Some((key, charset)) = param.trim_matches(ows).split_once('=') else {
        return false;
    };
    parts.next().is_none()
        && key.eq_ignore_ascii_case("charset")
        && (charset.eq_ignore_ascii_case("utf-8") || charset.eq_ignore_ascii_case("\"utf-8\""))
}

fn declared_length(raw: &[u8]) -> Result<usize, Rejection> {
    if raw.is_empty() || !raw.iter().all(u8::is_ascii_digit) {
        return Err(Rejection::InvalidLength);
    }
    let mut n = 0;
    for digit in raw {
        // Previous iteration bounded n, so even an extreme decimal cannot overflow.
        n = n * 10 + usize::from(digit - b'0');
        if n > MAX_BYTES {
            return Err(Rejection::TooLarge);
        }
    }
    Ok(n)
}

/// Input must already be HTTP-framed: one finite body, never a raw connection.
/// The caller enforces read deadlines, authentication and route-specific schema.
pub fn preflight(headers: &HeaderMap, body: impl Read) -> Result<JsonBody, Rejection> {
    if headers.contains_key(TRANSFER_ENCODING) || headers.contains_key(CONTENT_ENCODING) {
        return Err(Rejection::UnsupportedEncoding);
    }
    if !singleton(headers, CONTENT_TYPE)?.is_some_and(json_type) {
        return Err(Rejection::UnsupportedMedia);
    }
    let declared = singleton(headers, CONTENT_LENGTH)?
        .map(declared_length)
        .transpose()?;
    let mut raw = Vec::new();
    let limit = declared.unwrap_or(MAX_BYTES);
    body.take((limit + 1) as u64)
        .read_to_end(&mut raw)
        .map_err(|_| Rejection::ReadFailed)?;
    if raw.len() > MAX_BYTES {
        return Err(Rejection::TooLarge);
    }
    if declared.is_some_and(|n| raw.len() != n) {
        return Err(Rejection::InvalidLength);
    }
    serde_json::from_slice::<serde_json::Value>(&raw).map_err(|_| Rejection::InvalidJson)?;
    Ok(JsonBody(raw))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_json_without_reserializing_it() {
        let mut h = HeaderMap::new();
        h.insert(
            CONTENT_TYPE,
            "Application/JSON; charset=\"UTF-8\"".parse().unwrap(),
        );
        let body = br#" { "case": 17 } "#;
        h.insert(CONTENT_LENGTH, body.len().into());
        assert_eq!(preflight(&h, &body[..]).unwrap().as_bytes(), body);
    }

    #[test]
    fn rejects_missing_media_and_extra_documents() {
        let mut h = HeaderMap::new();
        assert_eq!(
            preflight(&h, &b"{}"[..]).unwrap_err(),
            Rejection::UnsupportedMedia
        );
        h.insert(CONTENT_TYPE, "application/json".parse().unwrap());
        assert_eq!(
            preflight(&h, &b"{} {}"[..]).unwrap_err(),
            Rejection::InvalidJson
        );
    }
}
