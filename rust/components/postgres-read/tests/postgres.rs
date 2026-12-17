#![cfg(unix)]
use nusa_postgres_read::{project, run, ProjectScope, ReadError, RunStatus, Uuid};
use postgres::{Config, IsolationLevel, NoTls};
use std::{env, path::PathBuf, time::Duration};

fn scope(tenant_id: u128, project_id: u128) -> ProjectScope {
    ProjectScope {
        tenant_id: Uuid::from_u128(tenant_id),
        project_id: Uuid::from_u128(project_id),
    }
}

#[test]
#[ignore = "run tests/run-postgres.sh (private Unix socket and disposable cluster)"]
fn reads_scoped_rows_from_postgres_as_select_only_role() {
    let socket = PathBuf::from(env::var_os("NUSA_PG_READ_TEST_SOCKET").expect("use test script"));
    assert!(socket.is_absolute());
    let mut client = Config::new()
        .host_path(&socket)
        .user("nusa_fixture_reader")
        .dbname("nusa_pg_read_fixture")
        .connect_timeout(Duration::from_secs(5))
        .connect(NoTls)
        .unwrap();
    let mut tx = client
        .build_transaction()
        .read_only(true)
        .isolation_level(IsolationLevel::RepeatableRead)
        .start()
        .unwrap();
    assert!(tx
        .query_one(
            "SELECT current_user = 'nusa_fixture_reader' AND inet_server_addr() IS NULL
          AND current_setting('transaction_read_only') = 'on'
          AND NOT has_table_privilege('public.runs', 'UPDATE,INSERT,DELETE')
          AND NOT has_table_privilege('public.projects', 'UPDATE,INSERT,DELETE')
          AND NOT has_table_privilege('public.cases', 'UPDATE,INSERT,DELETE')
          AND NOT has_table_privilege('public.iam_projects', 'UPDATE,INSERT,DELETE')",
            &[],
        )
        .unwrap()
        .get::<_, bool>(0));
    let one = scope(11, 101);
    let two = scope(22, 202);
    let id = Uuid::from_u128(1001);
    let second_id = Uuid::from_u128(2002);
    assert_eq!(project(&mut tx, one).unwrap().unwrap().name, "Simulation A");
    assert_eq!(
        project(&mut tx, two).unwrap().unwrap().project_id,
        two.project_id
    );
    let first = run(&mut tx, one, id).unwrap().unwrap();
    assert_eq!(
        (
            first.project_id,
            first.run_id,
            first.status,
            first.state_version
        ),
        (one.project_id, id, RunStatus::Completed, 3)
    );
    assert_eq!(
        run(&mut tx, two, second_id).unwrap().unwrap().status,
        RunStatus::WaitingApproval
    );

    for denied in [
        scope(22, 101),
        scope(11, 202),
        scope(11, 303),
        scope(11, 404),
    ] {
        assert_eq!(project(&mut tx, denied).unwrap(), None);
        assert_eq!(run(&mut tx, denied, id).unwrap(), None);
    }
    assert_eq!(run(&mut tx, one, second_id).unwrap(), None); // Wrong project/tenant
    assert_eq!(run(&mut tx, one, Uuid::from_u128(1002)).unwrap(), None); // Wrong project, same tenant
    assert_eq!(run(&mut tx, one, Uuid::from_u128(1003)).unwrap(), None); // Legacy run
    assert_eq!(run(&mut tx, one, Uuid::nil()).unwrap(), None); // Missing ID
                                                               // An unavailable transaction has a distinct, non-sensitive error.
    assert!(tx.batch_execute("SELECT 1 / 0").is_err());
    assert_eq!(run(&mut tx, one, id), Err(ReadError::QueryFailed));
}
