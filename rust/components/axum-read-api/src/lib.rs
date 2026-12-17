//! In-process fixture only. No listener, authentication, database or dispatch.
#![forbid(unsafe_code)]

use axum::{
    body::HttpBody,
    extract::{Request, State},
    http::{header, StatusCode},
    response::{IntoResponse, Response},
    routing::get,
    Router,
};
use nusa::contracts::Run;
use serde_json::{json, Value};
use std::sync::Arc;
use uuid::Uuid;

/// A per-request grant supplied by the trusted test host, not HTTP headers.
/// The host must check the caller's permission for this exact run first.
#[derive(Clone, Copy, PartialEq, Eq)]
pub struct ReadGrant {
    pub tenant_id: Uuid,
    pub project_id: Uuid,
    pub run_id: Uuid,
}

struct Record {
    scope: ReadGrant,
    path: String,
    detail: Value,
}

/// Build a one-record test router. Tenant membership is a host assertion:
/// the v1 Run contract contains the project ID but not a tenant ID.
pub fn fixture_router(tenant_id: Uuid, run: Run) -> Router {
    let scope = ReadGrant {
        tenant_id,
        project_id: Uuid::parse_str(run.project_id.as_str()).expect("validated project UUID"),
        run_id: Uuid::parse_str(run.run_id.as_str()).expect("validated run UUID"),
    };
    let record = Record {
        scope,
        path: format!("/api/v1/runs/{}", run.run_id.as_str()),
        detail: json!({
            "run_id": run.run_id,
            "project_id": run.project_id,
            "status": run.status,
            "state_version": run.state_version,
        }),
    };
    Router::new()
        .route(
            "/health",
            get(|| async { reply(StatusCode::OK, json!({"status":"ok"})) }),
        )
        .route("/api/v1/runs/{id}", get(detail))
        .fallback(not_found)
        .with_state(Arc::new(record))
}

fn reply(status: StatusCode, body: Value) -> Response {
    (
        status,
        [
            (header::CACHE_CONTROL, "no-store"),
            (header::CONTENT_TYPE, "application/json"),
        ],
        body.to_string(),
    )
        .into_response()
}

async fn not_found() -> Response {
    reply(StatusCode::NOT_FOUND, json!({"error":"not_found"}))
}

async fn detail(State(record): State<Arc<Record>>, req: Request) -> Response {
    // Reject unexpected input before lookup. Never buffer or echo a body.
    if req.uri().query().is_some() || req.body().size_hint().exact() != Some(0) {
        return reply(StatusCode::BAD_REQUEST, json!({"error":"invalid_request"}));
    }
    if req.extensions().get::<ReadGrant>() != Some(&record.scope) || req.uri().path() != record.path
    {
        return not_found().await;
    }
    reply(StatusCode::OK, record.detail.clone())
}
