#![forbid(unsafe_code)]
//! Local lifecycle decisions only. No I/O, process spawning or Broker authority.

use nusa_plugin_catalog::{Action, Grant, Manifest, Principal};
use std::{num::NonZeroUsize, sync::Arc, time::Duration};

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    Denied,
    Full,
    Stopping,
    Stale,
}

/// Capability for one incarnation. Identity remains distinct across pools and restarts.
#[derive(Clone, Debug)]
pub struct Runtime(Arc<()>);

impl Runtime {
    pub fn same(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.0, &other.0)
    }
}

#[derive(Debug, PartialEq, Eq)]
pub enum Intent {
    Start,
    JoinStarting,
    Reuse,
}

/// A reservation, not evidence of a successful start. Consume once via release.
#[must_use]
#[derive(Debug)]
pub struct Lease {
    runtime: Runtime,
    intent: Intent,
}

impl Lease {
    pub fn runtime(&self) -> &Runtime {
        &self.runtime
    }
    pub fn intent(&self) -> &Intent {
        &self.intent
    }
}

#[derive(PartialEq)]
enum Phase {
    Starting,
    Ready,
    Stopping,
}

struct Slot<'a> {
    grant: Grant<'a>,
    runtime: Runtime,
    phase: Phase,
    users: usize,
    idle_since: Option<Duration>,
}

/// Serialize access in the trusted host. Only configured grants are retained.
pub struct Pool<'a, Clock> {
    grants: Vec<Grant<'a>>,
    slots: Vec<Slot<'a>>,
    limit: NonZeroUsize,
    ttl: Duration,
    now: Clock,
}

fn matches(g: &Grant<'_>, caller: Principal<'_>, m: &Manifest, action: Action) -> bool {
    g.principal == caller && g.reviewed == m && g.action == action
}

impl<'a, Clock: Fn() -> Duration> Pool<'a, Clock> {
    /// Trusted project grants, not arbitrary discovery records. Replace only after draining.
    pub fn new(grants: Vec<Grant<'a>>, limit: NonZeroUsize, ttl: Duration, now: Clock) -> Self {
        Self {
            grants,
            slots: vec![],
            limit,
            ttl,
            now,
        }
    }

    pub fn occupied(&self) -> usize {
        self.slots.len()
    }

    /// Called after host authorization. Demand coalesces even before startup ACK.
    pub fn acquire(
        &mut self,
        caller: Principal<'_>,
        m: &Manifest,
        action: Action,
    ) -> Result<Lease, Error> {
        let g = self
            .grants
            .iter()
            .find(|g| m.eligible(caller, action, Some(g)))
            .ok_or(Error::Denied)?;
        if let Some(slot) = self
            .slots
            .iter_mut()
            .find(|s| matches(&s.grant, caller, m, action))
        {
            let intent = match slot.phase {
                Phase::Starting => Intent::JoinStarting,
                Phase::Ready => Intent::Reuse,
                Phase::Stopping => return Err(Error::Stopping),
            };
            slot.users = slot.users.checked_add(1).ok_or(Error::Full)?;
            slot.idle_since = None;
            return Ok(Lease {
                runtime: slot.runtime.clone(),
                intent,
            });
        }
        if self.occupied() >= self.limit.get() {
            return Err(Error::Full);
        }
        let runtime = Runtime(Arc::new(()));
        self.slots.push(Slot {
            grant: Grant {
                principal: g.principal,
                reviewed: g.reviewed,
                action,
                enabled: true,
            },
            runtime: runtime.clone(),
            phase: Phase::Starting,
            users: 1,
            idle_since: None,
        });
        Ok(Lease {
            runtime,
            intent: Intent::Start,
        })
    }

    pub fn started(&mut self, runtime: &Runtime) -> Result<(), Error> {
        let slot = self
            .slots
            .iter_mut()
            .find(|s| s.runtime.same(runtime) && s.phase == Phase::Starting)
            .ok_or(Error::Stale)?;
        slot.phase = Phase::Ready;
        Ok(())
    }

    /// Readiness alone never grants permission to call a tool.
    pub fn ready(&self, lease: &Lease) -> bool {
        self.slots
            .iter()
            .any(|s| s.runtime.same(&lease.runtime) && s.phase == Phase::Ready)
    }

    pub fn release(&mut self, lease: Lease) -> Result<(), Error> {
        let slot = self
            .slots
            .iter_mut()
            .find(|s| s.runtime.same(&lease.runtime) && s.phase != Phase::Stopping)
            .ok_or(Error::Stale)?;
        slot.users -= 1;
        if slot.users == 0 {
            slot.idle_since = Some((self.now)());
        }
        Ok(())
    }

    /// Disable all copies of this grant. A pending start must also be cancelled.
    #[must_use]
    pub fn revoke(
        &mut self,
        caller: Principal<'_>,
        m: &Manifest,
        action: Action,
    ) -> Option<Runtime> {
        self.grants.retain(|g| !matches(g, caller, m, action));
        let slot = self
            .slots
            .iter_mut()
            .find(|s| matches(&s.grant, caller, m, action))?;
        slot.phase = Phase::Stopping;
        Some(slot.runtime.clone())
    }

    /// One bounded sweep, no per-catalog timers. Return newly requested stops only.
    #[must_use]
    pub fn reap(&mut self, budget: usize) -> Vec<Runtime> {
        let now = (self.now)();
        self.slots
            .iter_mut()
            .filter(|s| {
                s.phase != Phase::Stopping
                    && s.idle_since
                        .is_some_and(|at| now.checked_sub(at).is_some_and(|d| d >= self.ttl))
            })
            .take(budget)
            .map(|s| {
                s.phase = Phase::Stopping;
                s.runtime.clone()
            })
            .collect()
    }

    /// A stop request is not proof of exit. Recover outstanding signals after lost delivery.
    pub fn pending_stops(&self) -> impl Iterator<Item = &Runtime> {
        self.slots
            .iter()
            .filter(|s| s.phase == Phase::Stopping)
            .map(|s| &s.runtime)
    }

    /// Trusted supervisor confirms absence, including startup failure or unexpected exit.
    pub fn exited(&mut self, runtime: &Runtime) -> Result<(), Error> {
        let i = self
            .slots
            .iter()
            .position(|s| s.runtime.same(runtime))
            .ok_or(Error::Stale)?;
        self.slots.swap_remove(i);
        Ok(())
    }
}
