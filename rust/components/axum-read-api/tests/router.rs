use axum::{
    body::{to_bytes, Body},
    http::{header, Request, StatusCode},
    Router,
};
use nusa::contracts::Run;
use nusa_axum_read_api::{fixture_router, ReadGrant};
use serde_json::{json, Value};
use tower::ServiceExt;
use uuid::Uuid;

const RUN: &str = "/api/v1/runs/00000000-0000-0000-0000-000000000003";

fn grant() -> ReadGrant {
    ReadGrant {
        tenant_id: Uuid::from_u128(1),
        project_id: Uuid::from_u128(2),
        run_id: Uuid::from_u128(3),
    }
}

fn app() -> Router {
    let g = grant();
    let input = json!({
        "schema_version":"1.0", "case_id":"sample", "config_version":"private",
        "project_id":g.project_id.to_string(), "run_id":g.run_id.to_string(),
        "status":"WAITING_APPROVAL","state_version":7,
        "limits":{"business_cents":50,"max_requests":4}
    });
    fixture_router(
        g.tenant_id,
        Run::read(input.to_string().as_bytes()).unwrap(),
    )
}

async fn read(path: &str, auth: Option<ReadGrant>, body: &'static str) -> (StatusCode, Value) {
    let mut request = Request::get(path)
        .header("x-tenant-id", grant().tenant_id.to_string())
        .header("x-project-id", grant().project_id.to_string())
        .header("authorization", "Bearer not-a-grant")
        .body(Body::from(body))
        .unwrap();
    if let Some(g) = auth {
        request.extensions_mut().insert(g);
    }
    let response = app().oneshot(request).await.unwrap();
    assert_eq!(response.headers()[header::CACHE_CONTROL], "no-store");
    assert_eq!(response.headers()[header::CONTENT_TYPE], "application/json");
    let status = response.status();
    let bytes = to_bytes(response.into_body(), 1024).await.unwrap();
    (status, serde_json::from_slice(&bytes).unwrap())
}

#[tokio::test]
async fn health_requires_no_grant() {
    assert_eq!(
        read("/health", None, "").await,
        (StatusCode::OK, json!({"status":"ok"}))
    );
}

#[tokio::test]
async fn exact_scope_returns_only_public_projection() {
    let g = grant();
    assert_eq!(
        read(RUN, Some(g), "").await,
        (
            StatusCode::OK,
            json!({
                "project_id":g.project_id.to_string(),"run_id":g.run_id.to_string(),
                "status":"WAITING_APPROVAL","state_version":7
            })
        )
    );
}

#[tokio::test]
async fn no_grant_or_any_scope_mismatch_is_indistinguishable_from_absent() {
    let g = grant();
    let other = Uuid::from_u128(4);
    let missing = read(
        "/api/v1/runs/00000000-0000-0000-0000-000000000004",
        Some(g),
        "",
    )
    .await;
    assert_eq!(
        missing,
        (StatusCode::NOT_FOUND, json!({"error":"not_found"}))
    );
    for auth in [
        None,
        Some(ReadGrant {
            tenant_id: other,
            ..g
        }),
        Some(ReadGrant {
            project_id: other,
            ..g
        }),
        Some(ReadGrant { run_id: other, ..g }),
    ] {
        assert_eq!(read(RUN, auth, "").await, missing);
    }
}

#[tokio::test]
async fn unknown_and_malformed_paths_are_redacted() {
    for path in [
        "/secret",
        "/api/v1/runs/%FF",
        "/api/v1/runs/not-a-uuid",
        "/api/v1/runs/00000000-0000-0000-0000-00000000000%33",
    ] {
        assert_eq!(
            read(path, Some(grant()), "").await,
            (StatusCode::NOT_FOUND, json!({"error":"not_found"}))
        );
    }
}

#[tokio::test]
async fn extra_inputs_are_not_echoed_or_used_as_scope() {
    let rejected = (StatusCode::BAD_REQUEST, json!({"error":"invalid_request"}));
    assert_eq!(
        read(RUN, Some(grant()), r#"{"project_id":"private"}"#).await,
        rejected
    );
    assert_eq!(
        read(&format!("{RUN}?key=private"), Some(grant()), "").await,
        rejected
    );
}

#[tokio::test]
async fn cannot_post_to_read_route() {
    let request = Request::post(RUN)
        .extension(grant())
        .body(Body::empty())
        .unwrap();
    assert_eq!(
        app().oneshot(request).await.unwrap().status(),
        StatusCode::METHOD_NOT_ALLOWED
    );
}
