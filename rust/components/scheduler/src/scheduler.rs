use crate::Graph;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub enum State {
    Waiting,
    Running,
    Succeeded,
    Failed,
    Blocked,
}

/// Report only final outcomes. Unknown outcomes and retries belong to the caller.
#[derive(Debug, Clone, Copy)]
pub enum Outcome {
    Succeeded,
    Failed,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    InvalidCapacity,
    UnknownTask,
    NotRunning,
}

/// Single-owner, in-memory dependency scheduler. Not a lease or authorization.
pub struct Scheduler<'a> {
    graph: Graph<'a>,
    states: BTreeMap<&'a str, State>,
    ready: BTreeSet<&'a str>,
    slots: usize,
}

impl<'a> Scheduler<'a> {
    pub fn new(graph: Graph<'a>, capacity: usize) -> Result<Self, Error> {
        if !(1..=128).contains(&capacity) {
            return Err(Error::InvalidCapacity);
        }
        let states = graph.nodes.keys().map(|&k| (k, State::Waiting)).collect();
        let ready = graph
            .nodes
            .iter()
            .filter_map(|(&k, n)| (n.remaining == 0).then_some(k))
            .collect();
        Ok(Self {
            graph,
            states,
            ready,
            slots: capacity,
        })
    }

    pub fn state(&self, key: &str) -> Option<State> {
        self.states.get(key).copied()
    }

    /// Empty with running tasks means wait, not that the plan is complete.
    pub fn is_finished(&self) -> bool {
        self.states
            .values()
            .all(|state| matches!(state, State::Succeeded | State::Failed | State::Blocked))
    }

    /// Claim in lexical key order, matching worker/orchestrator/checkpoint.py.
    #[must_use]
    pub fn claim_ready(&mut self) -> Vec<&'a str> {
        let mut batch = Vec::with_capacity(self.slots.min(self.ready.len()));
        while self.slots > 0 {
            let Some(key) = self.ready.pop_first() else {
                break;
            };
            self.states.insert(key, State::Running);
            self.slots -= 1;
            batch.push(key);
        }
        batch
    }

    /// An invalid or repeated completion never returns a slot.
    pub fn complete(&mut self, key: &str, outcome: Outcome) -> Result<(), Error> {
        let state = self.states.get_mut(key).ok_or(Error::UnknownTask)?;
        if *state != State::Running {
            return Err(Error::NotRunning);
        }
        self.slots += 1;
        match outcome {
            Outcome::Succeeded => {
                *state = State::Succeeded;
                let nodes = &mut self.graph.nodes;
                // Consume outgoing edges once; a running task cannot be reclaimed.
                let children =
                    std::mem::take(&mut nodes.get_mut(key).expect("known task").children);
                for child in children {
                    let node = nodes.get_mut(child).expect("validated edge");
                    node.remaining -= 1;
                    if node.remaining == 0 {
                        self.ready.insert(child);
                    }
                }
            }
            Outcome::Failed => {
                *state = State::Failed;
                // No descendant could have been ready: each requires all parents to succeed.
                // A failed edge is never decremented, even if other parents finish later.
                let mut queue = self.graph.nodes[key].children.clone();
                while let Some(child) = queue.pop() {
                    if self.states.insert(child, State::Blocked) != Some(State::Blocked) {
                        queue.extend(self.graph.nodes[child].children.iter().copied());
                    }
                }
            }
        }
        Ok(())
    }
}
