use nusa_scheduler::{Error, Graph, Outcome::*, Scheduler, State};

#[test]
fn chain_never_runs_in_parallel() {
    let graph = Graph::new(&[("c", &["b"]), ("b", &["a"]), ("a", &[])]).unwrap();
    let mut s = Scheduler::new(graph, 128).unwrap();
    for step in ["a", "b", "c"] {
        assert_eq!(s.claim_ready(), [step]);
        assert!(s.claim_ready().is_empty());
        assert!(!s.is_finished());
        s.complete(step, Succeeded).unwrap();
        assert_eq!(s.state(step), Some(State::Succeeded));
    }
    assert!(s.is_finished());
}

#[test]
fn diamond_joins_after_both_in_either_order() {
    for [first, second] in [["b", "c"], ["c", "b"]] {
        let graph = Graph::new(&[
            ("d", &["a", "b", "c"]),
            ("c", &["a"]),
            ("a", &[]),
            ("b", &["a"]),
        ])
        .unwrap();
        let mut s = Scheduler::new(graph, 2).unwrap();
        assert_eq!(s.claim_ready(), ["a"]);
        s.complete("a", Succeeded).unwrap();
        assert_eq!(s.claim_ready(), ["b", "c"]);
        s.complete(first, Succeeded).unwrap();
        assert!(s.claim_ready().is_empty());
        s.complete(second, Succeeded).unwrap();
        assert_eq!(s.claim_ready(), ["d"]);
        s.complete("d", Succeeded).unwrap();
        assert!(s.is_finished());
    }
}

#[test]
fn failure_blocks_only_descendants_even_after_a_late_success() {
    let graph = Graph::new(&[
        ("a", &[]),
        ("b", &[]),
        ("c", &["a", "b"]),
        ("d", &["c"]),
        ("e", &["b"]),
    ])
    .unwrap();
    let mut s = Scheduler::new(graph, 2).unwrap();
    assert_eq!(s.claim_ready(), ["a", "b"]);
    s.complete("a", Failed).unwrap();
    s.complete("b", Succeeded).unwrap();
    assert_eq!(s.state("a"), Some(State::Failed));
    for key in ["c", "d"] {
        assert_eq!(s.state(key), Some(State::Blocked));
        assert_eq!(s.complete(key, Succeeded), Err(Error::NotRunning));
    }
    assert_eq!(s.claim_ready(), ["e"]);
    s.complete("e", Succeeded).unwrap();
    assert!(s.is_finished());
}

#[test]
fn invalid_completions_cannot_inflate_capacity() {
    let graph = || Graph::new(&[("d", &[]), ("c", &[]), ("b", &[]), ("a", &[])]).unwrap();
    for n in [0, 129] {
        assert!(matches!(
            Scheduler::new(graph(), n),
            Err(Error::InvalidCapacity)
        ));
    }
    let mut s = Scheduler::new(graph(), 2).unwrap();
    assert_eq!(s.claim_ready(), ["a", "b"]);
    assert_eq!(s.complete("z", Failed), Err(Error::UnknownTask));
    assert_eq!(s.complete("d", Succeeded), Err(Error::NotRunning));
    assert!(s.claim_ready().is_empty());
    s.complete("b", Succeeded).unwrap();
    assert_eq!(s.complete("b", Failed), Err(Error::NotRunning));
    assert_eq!(s.claim_ready(), ["c"]);
    assert_eq!(s.state("a"), Some(State::Running));
    assert_eq!(s.state("d"), Some(State::Waiting));
}

#[test]
fn every_four_node_forward_dag_matches_dependency_scan() {
    let keys = ["a", "b", "c", "d"];
    // All six possible forward edges; every subset is acyclic.
    for edges in 0..64 {
        let mut bit = 1;
        let parents: Vec<Vec<_>> = (0..keys.len())
            .map(|child| {
                keys[..child]
                    .iter()
                    .copied()
                    .filter(|_| {
                        let include = edges & bit != 0;
                        bit <<= 1;
                        include
                    })
                    .collect()
            })
            .collect();
        let tasks: Vec<_> = keys
            .iter()
            .zip(&parents)
            .map(|(&key, p)| (key, p.as_slice()))
            .collect();
        for limit in 1..=4 {
            for failures in 0..16 {
                let mut s = Scheduler::new(Graph::new(&tasks).unwrap(), limit).unwrap();
                let mut running = Vec::new();
                let mut passed = Vec::new();
                let mut finished = Vec::new();
                loop {
                    let ready: Vec<_> = tasks
                        .iter()
                        .filter(|(key, deps)| {
                            !running.contains(key)
                                && !finished.contains(key)
                                && deps.iter().all(|parent| passed.contains(parent))
                        })
                        .take(limit - running.len())
                        .map(|(key, _)| *key)
                        .collect();
                    assert_eq!(s.claim_ready(), ready);
                    running.extend(ready);
                    let Some(next) = running.pop() else { break };
                    let index = keys.iter().position(|&k| k == next).unwrap();
                    let outcome = if failures & (1 << index) == 0 {
                        passed.push(next);
                        Succeeded
                    } else {
                        Failed
                    };
                    s.complete(next, outcome).unwrap();
                    finished.push(next);
                }
                assert!(s.is_finished());
                for k in keys {
                    assert_eq!(s.state(k) == Some(State::Blocked), !finished.contains(&k));
                }
            }
        }
    }
}
