//! Offline preflight for the planner's JSON contract. No task execution.
#![forbid(unsafe_code)]
pub mod contracts;
use serde::{
    de::{Error, SeqAccess, Visitor},
    Deserialize, Deserializer,
};
use std::marker::PhantomData;

// Enforce collection limits during decoding, including for hostile oversized arrays.
fn bounded<'de, D: Deserializer<'de>, T: Deserialize<'de>, const LIMIT: usize>(
    deserializer: D,
) -> Result<Vec<T>, D::Error> {
    struct Items<T, const LIMIT: usize>(PhantomData<T>);
    impl<'de, T: Deserialize<'de>, const LIMIT: usize> Visitor<'de> for Items<T, LIMIT> {
        type Value = Vec<T>;

        fn expecting(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            write!(f, "at most {LIMIT} items")
        }

        fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<Self::Value, A::Error> {
            let mut items = Vec::new();
            while let Some(item) = seq.next_element()? {
                if items.len() == LIMIT {
                    return Err(A::Error::custom("too many items"));
                }
                items.push(item);
            }
            Ok(items)
        }
    }
    deserializer.deserialize_seq(Items::<T, LIMIT>(PhantomData))
}

use std::collections::{BTreeMap, BTreeSet, VecDeque};

/// Transport limit for this local command, not a change to the Python planner.
pub const MAX_BYTES: usize = 16 * 1024 * 1024;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Plan<'a> {
    #[serde(borrow, deserialize_with = "bounded::<_, _, 128>")]
    tasks: Vec<&'a serde_json::value::RawValue>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Task {
    key: String,
    objective: String,
    #[serde(deserialize_with = "bounded::<_, _, 16>")]
    done_when: Vec<String>,
    capability: String,
    #[serde(default, deserialize_with = "bounded::<_, _, 64>")]
    depends_on: Vec<String>,
}

// Keep only the data needed after decoding. Save semantic errors until every
// task's shape has been checked, preserving the validator's error precedence.
struct GraphTask {
    key: String,
    depends_on: Vec<String>,
    validation: Result<(), &'static str>,
}

impl From<Task> for GraphTask {
    fn from(task: Task) -> Self {
        let validation = if !valid_key(&task.key) || !valid_key(&task.capability) {
            Err("invalid_key_or_capability")
        } else if !description(&task.objective)
            || task.done_when.is_empty()
            || !task.done_when.iter().all(|s| description(s))
        {
            Err("invalid_description_or_criteria")
        } else {
            Ok(())
        };
        Self {
            key: task.key,
            depends_on: task.depends_on,
            validation,
        }
    }
}

fn valid_key(s: &str) -> bool {
    matches!(s.as_bytes().first(), Some(b'a'..=b'z'))
        && s.len() <= 64
        && s.bytes()
            .all(|b| matches!(b, b'a'..=b'z' | b'0'..=b'9' | b'_' | b'.' | b'-'))
}

fn description(s: &str) -> bool {
    (1..=4096).contains(&s.trim().chars().take(4097).count())
}

/// Return the validated task count. Error codes never contain submitted data.
pub fn check(input: &[u8]) -> Result<usize, &'static str> {
    if input.len() > MAX_BYTES {
        return Err("input_too_large");
    }
    // Derived struct visitors may also accept positional arrays. Require JSON objects.
    if input.iter().find(|b| !b.is_ascii_whitespace()) != Some(&b'{') {
        return Err("invalid_json_or_shape");
    }
    let Plan { tasks } = serde_json::from_slice(input).map_err(|_| "invalid_json_or_shape")?;
    let count = tasks.len();
    if count == 0 {
        return Err("task_count");
    }
    let tasks = tasks
        .into_iter()
        .map(|item| {
            let raw = item.get();
            if !raw.starts_with('{') {
                return Err("invalid_json_or_shape");
            }
            serde_json::from_str::<Task>(raw)
                .map(GraphTask::from)
                .map_err(|_| "invalid_json_or_shape")
        })
        .collect::<Result<Vec<_>, _>>()?;
    let mut index = BTreeMap::new();
    for (i, task) in tasks.iter().enumerate() {
        task.validation?;
        if index.insert(task.key.as_str(), i).is_some() {
            return Err("duplicate_task");
        }
    }

    let mut children = vec![Vec::new(); count];
    let mut remaining = Vec::with_capacity(count);
    let mut ready = VecDeque::new();
    for (i, task) in tasks.iter().enumerate() {
        let mut parents = BTreeSet::new();
        for key in &task.depends_on {
            let &parent = index.get(key.as_str()).ok_or("unknown_dependency")?;
            if !parents.insert(parent) {
                return Err("duplicate_dependency");
            }
            children[parent].push(i);
        }
        remaining.push(parents.len());
        if parents.is_empty() {
            ready.push_back(i);
        }
    }
    let mut seen = 0;
    while let Some(i) = ready.pop_front() {
        seen += 1;
        for &child in &children[i] {
            remaining[child] -= 1;
            if remaining[child] == 0 {
                ready.push_back(child);
            }
        }
    }
    if seen != count {
        return Err("cycle");
    }
    Ok(count)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn task(key: &str, deps: &[&str]) -> serde_json::Value {
        json!({"key":key,"objective":"Measure","capability":"metrology","done_when":["Reading logged"],"depends_on":deps})
    }

    fn validate(tasks: Vec<serde_json::Value>) -> Result<usize, &'static str> {
        check(&serde_json::to_vec(&json!({"tasks":tasks})).unwrap())
    }

    #[test]
    fn accepts_out_of_order_join() {
        assert_eq!(
            validate(vec![
                task("report", &["sensor", "loadcell"]),
                task("loadcell", &[]),
                task("sensor", &[])
            ]),
            Ok(3)
        );
    }

    #[test]
    fn rejects_bad_graphs() {
        let a = task("a", &[]);
        assert_eq!(validate(vec![a.clone(), a.clone()]), Err("duplicate_task"));
        assert_eq!(
            validate(vec![a, task("b", &["a", "a"])]),
            Err("duplicate_dependency")
        );
        assert_eq!(
            validate(vec![task("a", &["missing"])]),
            Err("unknown_dependency")
        );
        assert_eq!(validate(vec![task("a", &["a"])]), Err("cycle"));
        assert_eq!(
            validate(vec![task("a", &["b"]), task("b", &["a"]), task("c", &[])]),
            Err("cycle")
        );
    }

    #[test]
    fn preserves_error_precedence_across_tasks_and_phases() {
        let mut bad_description = task("b", &[]);
        bad_description["objective"] = json!(" ");
        assert_eq!(
            validate(vec![task("9invalid", &[]), json!({"key":"b"})]),
            Err("invalid_json_or_shape")
        );
        assert_eq!(
            validate(vec![
                task("a", &[]),
                task("a", &[]),
                bad_description.clone()
            ]),
            Err("duplicate_task")
        );
        assert_eq!(
            validate(vec![task("a", &["missing"]), bad_description]),
            Err("invalid_description_or_criteria")
        );
    }

    #[test]
    fn checks_task_boundaries() {
        let tasks: Vec<_> = (0..128).map(|i| task(&format!("a{i}"), &[])).collect();
        assert_eq!(validate(tasks.clone()), Ok(128));
        let mut more = tasks;
        more.push(task("last", &[]));
        assert_eq!(validate(more), Err("invalid_json_or_shape"));
        assert_eq!(validate(vec![]), Err("task_count"));
        assert!(valid_key(&"x".repeat(64)));
        assert!(!valid_key(&"x".repeat(65)));
        assert!(!valid_key("9invalid"));
        assert!(description(&"é".repeat(4096)));
        assert!(!description(&"é".repeat(4097)));
        assert!(!description("   "));
    }
}
