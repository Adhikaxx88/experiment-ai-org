#![forbid(unsafe_code)]

#[tokio::main(flavor = "current_thread")]
async fn main() -> std::io::Result<()> {
    let listener = tokio::net::TcpListener::bind(("127.0.0.1", 0)).await?;
    println!(
        "Pratinjau simulasi: http://{}/workspace",
        listener.local_addr()?
    );
    axum::serve(listener, nusa_leptos_workspace::preview_router(true)).await
}
