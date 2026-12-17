//! Validate the dependency projection of a Nusa plan without allocating task payloads.
#![forbid(unsafe_code)]

mod scheduler;
pub use scheduler::{Error, Outcome, Scheduler, State};

use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, PartialEq, Eq)]
pub enum PlanError {
    TaskCount,
    InvalidKey,
    DuplicateTask,
    ParentCount,
    DuplicateParent,
    UnknownParent,
    Cycle,
}

/// Borrow keys from the plan. The caller validates non-graph fields and permissions.
#[derive(Debug)]
pub struct Graph<'a> {
    nodes: BTreeMap<&'a str, Node<'a>>,
}

#[derive(Default, Debug)]
struct Node<'a> {
    children: Vec<&'a str>,
    remaining: usize,
}

impl<'a> Graph<'a> {
    /// Bounds and key grammar match worker/orchestrator/task_plan.py.
    pub fn new(tasks: &[(&'a str, &[&'a str])]) -> Result<Self, PlanError> {
        if !(1..=128).contains(&tasks.len()) {
            return Err(PlanError::TaskCount);
        }
        let mut nodes = BTreeMap::new();
        for &(key, parents) in tasks {
            if key.len() > 64
                || !key.as_bytes().first().is_some_and(u8::is_ascii_lowercase)
                || !key
                    .bytes()
                    .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b"_.-".contains(&b))
            {
                return Err(PlanError::InvalidKey);
            }
            if parents.len() > 64 {
                return Err(PlanError::ParentCount);
            }
            let node = Node {
                remaining: parents.len(),
                ..Node::default()
            };
            if nodes.insert(key, node).is_some() {
                return Err(PlanError::DuplicateTask);
            }
        }
        for &(key, parents) in tasks {
            let mut seen = BTreeSet::new();
            for &parent in parents {
                if !seen.insert(parent) {
                    return Err(PlanError::DuplicateParent);
                }
                nodes
                    .get_mut(parent)
                    .ok_or(PlanError::UnknownParent)?
                    .children
                    .push(key);
            }
        }
        let graph = Self { nodes };
        // Check the entire graph before exposing even independent roots.
        graph.topological_order()?;
        Ok(graph)
    }

    fn topological_order(&self) -> Result<Vec<&'a str>, PlanError> {
        let mut counts = BTreeMap::new();
        let mut ready = BTreeSet::new();
        for (&key, node) in &self.nodes {
            counts.insert(key, node.remaining);
            if node.remaining == 0 {
                ready.insert(key);
            }
        }
        let mut order = Vec::with_capacity(counts.len());
        while let Some(key) = ready.pop_first() {
            order.push(key);
            for child in &self.nodes[key].children {
                let count = counts.get_mut(child).expect("validated edge");
                *count -= 1;
                if *count == 0 {
                    ready.insert(*child);
                }
            }
        }
        if order.len() != counts.len() {
            return Err(PlanError::Cycle);
        }
        Ok(order)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validate_all_components_before_work() {
        assert_eq!(
            Graph::new(&[("ok", &[]), ("a", &["b"]), ("b", &["a"])]).unwrap_err(),
            PlanError::Cycle
        );
        assert_eq!(Graph::new(&[("a", &["a"])]).unwrap_err(), PlanError::Cycle);
        assert_eq!(
            Graph::new(&[("a", &["z"])]).unwrap_err(),
            PlanError::UnknownParent
        );
        assert_eq!(
            Graph::new(&[("a", &[]), ("a", &[])]).unwrap_err(),
            PlanError::DuplicateTask
        );
        assert_eq!(
            Graph::new(&[("a", &[]), ("b", &["a", "a"])]).unwrap_err(),
            PlanError::DuplicateParent
        );
    }

    #[test]
    fn enforce_plan_limits_and_key_syntax() {
        assert_eq!(Graph::new(&[]).unwrap_err(), PlanError::TaskCount);
        assert_eq!(
            Graph::new(&[("a", &[][..]); 129]).unwrap_err(),
            PlanError::TaskCount
        );
        assert_eq!(
            Graph::new(&[("a", &["b"; 65])]).unwrap_err(),
            PlanError::ParentCount
        );
        for bad in ["", "A", "0a", "a/b", "a\n", "é", &"a".repeat(65)] {
            assert_eq!(
                Graph::new(&[(bad, &[])]).unwrap_err(),
                PlanError::InvalidKey
            );
        }
        Graph::new(&[(&"a".repeat(64), &[]), ("k_9.-", &[])]).unwrap();
    }

    #[test]
    fn accept_forward_references() {
        let graph = Graph::new(&[("c", &["a", "b"]), ("b", &[]), ("a", &[])]).unwrap();
        assert_eq!(graph.topological_order().unwrap(), ["a", "b", "c"]);
    }
}
