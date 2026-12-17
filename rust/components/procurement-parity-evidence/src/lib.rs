//! Check independent procurement observations; these types are not proof of their provenance.
#![forbid(unsafe_code)]

pub const CASE_ID: &str = "procurement";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Phase {
    Preapproval,
    EditedPayloadDenied,
    ApprovedConcurrent,
    ReceiptLost,
    RetryBlocked,
    Reconciled,
    ReconcileReplay,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum State {
    WaitingApproval,
    Rejected,
    NeedsReview,
    Completed,
}

#[derive(Clone, Copy)]
pub struct Order<'a> {
    pub id: u128,
    pub item: &'a str,
    pub color: &'a str,
    pub currency: &'a str,
    pub units: u32,
    pub cents: u64,
}

#[derive(Clone, Copy)]
pub struct Receipt {
    pub id: u128,
    pub order: u128,
    pub action: u128,
}

#[derive(Clone, Copy)]
pub struct Observation<'a> {
    pub phase: Phase,
    pub state: State,
    pub run: u128,
    pub action: u128,
    pub orders: u64,
    pub receipts: u64,
    /// Counts physical adapter invocations, including calls that deduplicated.
    pub dispatches: u64,
    pub order: Option<Order<'a>>,
    pub receipt: Option<Receipt>,
    pub peak_client_submissions: u32,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Failure {
    Fixture,
    Sequence,
    Identity(Phase),
    State(Phase),
    Counts(Phase),
    Order(Phase),
    Receipt(Phase),
    Concurrency(Phase),
}

/// Normal and fault observations must be from two isolated runs of the same case.
pub fn assert_parity(case_id: &str, observations: &[Observation<'_>]) -> Result<(), Failure> {
    use Phase::*;
    use State::*;
    const EXPECTED: [(Phase, State, u64, u64); 7] = [
        (Preapproval, WaitingApproval, 0, 0),
        (EditedPayloadDenied, Rejected, 0, 0),
        (ApprovedConcurrent, Completed, 1, 1),
        (ReceiptLost, NeedsReview, 1, 0),
        (RetryBlocked, NeedsReview, 1, 0),
        (Reconciled, Completed, 1, 1),
        (ReconcileReplay, Completed, 1, 1),
    ];
    if case_id != CASE_ID {
        return Err(Failure::Fixture);
    }
    if observations.len() != EXPECTED.len() {
        return Err(Failure::Sequence);
    }
    let normal = &observations[0];
    let fault = &observations[3];
    for (index, (o, (phase, state, orders, receipts))) in
        observations.iter().zip(EXPECTED).enumerate()
    {
        if o.phase != phase {
            return Err(Failure::Sequence);
        }
        let run = if index < 3 { normal } else { fault };
        if o.run == 0
            || o.action == 0
            || normal.run == fault.run
            || normal.action == fault.action
            || (o.run, o.action) != (run.run, run.action)
        {
            return Err(Failure::Identity(phase));
        }
        if o.state != state {
            return Err(Failure::State(phase));
        }
        if (o.orders, o.receipts, o.dispatches) != (orders, receipts, orders) {
            return Err(Failure::Counts(phase));
        }
        if phase == ApprovedConcurrent && o.peak_client_submissions < 4 {
            return Err(Failure::Concurrency(phase));
        }
        match o.order {
            None if orders == 0 => {}
            Some(d)
                if orders == 1
                    && d.id != 0
                    && (d.item, d.color, d.currency, d.units, d.cents)
                        == ("chair", "black", "USD", 20, 80_000) =>
            {
                if index >= 3 && observations[2].order.map(|old| old.id) == Some(d.id)
                    || index > 3 && fault.order.map(|old| old.id) != Some(d.id)
                {
                    return Err(Failure::Order(phase));
                }
            }
            _ => return Err(Failure::Order(phase)),
        }
        match o.receipt {
            None if receipts == 0 => {}
            Some(r)
                if receipts == 1
                    && r.id != 0
                    && r.action == o.action
                    && o.order.map(|d| d.id) == Some(r.order) =>
            {
                if index >= 5 && observations[2].receipt.map(|old| old.id) == Some(r.id)
                    || index == 6 && observations[5].receipt.map(|old| old.id) != Some(r.id)
                {
                    return Err(Failure::Receipt(phase));
                }
            }
            _ => return Err(Failure::Receipt(phase)),
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use Phase::*;
    use State::*;

    const ORDER: Order<'static> = Order {
        id: 41,
        item: "chair",
        color: "black",
        currency: "USD",
        units: 20,
        cents: 80_000,
    };
    const WAIT: Observation<'static> = Observation {
        phase: Preapproval,
        state: WaitingApproval,
        run: 1,
        action: 2,
        orders: 0,
        receipts: 0,
        dispatches: 0,
        order: None,
        receipt: None,
        peak_client_submissions: 0,
    };
    const DONE: Observation<'static> = Observation {
        phase: ApprovedConcurrent,
        state: Completed,
        orders: 1,
        receipts: 1,
        dispatches: 1,
        order: Some(ORDER),
        receipt: Some(Receipt {
            id: 50,
            order: 41,
            action: 2,
        }),
        peak_client_submissions: 4,
        ..WAIT
    };
    const FAULT: Observation<'static> = Observation {
        phase: ReceiptLost,
        state: NeedsReview,
        run: 3,
        action: 4,
        orders: 1,
        dispatches: 1,
        order: Some(Order { id: 42, ..ORDER }),
        ..WAIT
    };
    const RECON: Observation<'static> = Observation {
        phase: Reconciled,
        state: Completed,
        receipts: 1,
        receipt: Some(Receipt {
            id: 51,
            order: 42,
            action: 4,
        }),
        ..FAULT
    };

    fn sample() -> [Observation<'static>; 7] {
        [
            WAIT,
            Observation {
                phase: EditedPayloadDenied,
                state: Rejected,
                ..WAIT
            },
            DONE,
            FAULT,
            Observation {
                phase: RetryBlocked,
                ..FAULT
            },
            RECON,
            Observation {
                phase: ReconcileReplay,
                ..RECON
            },
        ]
    }

    #[test]
    fn oracle_accepts_values_but_does_not_collect_evidence() {
        assert_eq!(assert_parity(CASE_ID, &sample()), Ok(()));
        assert_eq!(
            assert_parity(CASE_ID, &sample()[..6]),
            Err(Failure::Sequence)
        );
        assert_eq!(assert_parity("different", &sample()), Err(Failure::Fixture));
    }

    #[test]
    fn no_preapproval_or_edited_request_dispatch() {
        let mut rows = sample();
        for index in [0, 1] {
            rows[index].dispatches = 1;
            assert_eq!(
                assert_parity(CASE_ID, &rows),
                Err(Failure::Counts(rows[index].phase))
            );
            rows[index].dispatches = 0;
        }
    }

    #[test]
    fn fail_wrong_amount_or_insufficient_concurrency() {
        let mut rows = sample();
        rows[2].peak_client_submissions = 3;
        assert_eq!(
            assert_parity(CASE_ID, &rows),
            Err(Failure::Concurrency(ApprovedConcurrent))
        );
        rows[2] = DONE;
        rows[2].order = Some(Order {
            cents: 79_999,
            ..ORDER
        });
        assert_eq!(
            assert_parity(CASE_ID, &rows),
            Err(Failure::Order(ApprovedConcurrent))
        );
    }

    #[test]
    fn fail_a_second_adapter_call_even_if_physical_row_counts_match() {
        for index in [2, 4, 5, 6] {
            let mut rows = sample();
            rows[index].dispatches = 2;
            assert_eq!(
                assert_parity(CASE_ID, &rows),
                Err(Failure::Counts(rows[index].phase))
            );
        }
    }

    #[test]
    fn fault_requires_review_then_replays_same_receipt() {
        let mut rows = sample();
        rows[3].state = Completed;
        assert_eq!(
            assert_parity(CASE_ID, &rows),
            Err(Failure::State(ReceiptLost))
        );
        rows[3] = FAULT;
        rows[6].receipt = Some(Receipt {
            id: 444,
            order: 42,
            action: 4,
        });
        assert_eq!(
            assert_parity(CASE_ID, &rows),
            Err(Failure::Receipt(ReconcileReplay))
        );
        rows[6] = Observation {
            phase: ReconcileReplay,
            ..RECON
        };
        rows[5].receipt = Some(Receipt {
            id: 51,
            order: 42,
            action: 2,
        });
        assert_eq!(
            assert_parity(CASE_ID, &rows),
            Err(Failure::Receipt(Reconciled))
        );
    }
}
