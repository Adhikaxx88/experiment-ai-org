//! Simulated amounts in integer cents, with no tax, currency conversion or payment.

#[derive(Debug, PartialEq, Eq)]
pub enum Issue {
    EmptyInvoice,
    ZeroQuantity,
    Overflow,
    TotalMismatch,
    DiscountOutOfRange,
}

#[derive(Debug, Clone, Copy)]
pub struct Line {
    pub units: u32,
    pub unit_cents: u64,
}

impl Line {
    fn subtotal(self) -> Result<u64, Issue> {
        if self.units == 0 {
            return Err(Issue::ZeroQuantity);
        }
        self.unit_cents
            .checked_mul(self.units.into())
            .ok_or(Issue::Overflow)
    }
}

pub fn invoice(lines: &[Line], stated_cents: u64) -> Result<(), Issue> {
    if lines.is_empty() {
        return Err(Issue::EmptyInvoice);
    }
    let total = lines.iter().try_fold(0_u64, |sum, line| {
        sum.checked_add(line.subtotal()?).ok_or(Issue::Overflow)
    })?;
    if total == stated_cents {
        Ok(())
    } else {
        Err(Issue::TotalMismatch)
    }
}

/// Discount in basis points (10_000 = 100%). Round final total half-up once.
pub fn quote(line: Line, discount_bps: u16) -> Result<u64, Issue> {
    let retained = 10_000u16
        .checked_sub(discount_bps)
        .ok_or(Issue::DiscountOutOfRange)?;
    let scaled = u128::from(line.subtotal()?) * u128::from(retained);
    u64::try_from((scaled + 5_000) / 10_000).map_err(|_| Issue::Overflow)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Stage {
    New,
    Qualified,
    Proposed,
    Closed,
}
#[derive(Debug, PartialEq, Eq)]
pub enum Change {
    Applied,
    AlreadyAtTarget,
    Invalid,
}

impl Stage {
    /// Pure preview; the caller owns state. No external CRM access.
    pub fn preview(self, target: Self) -> (Self, Change) {
        use Stage::*;
        match (self, target) {
            (New, Qualified) | (Qualified, Proposed) | (Proposed, Closed) => {
                (target, Change::Applied)
            }
            _ if self == target => (self, Change::AlreadyAtTarget),
            _ => (self, Change::Invalid),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn line(units: u32, unit_cents: u64) -> Line {
        Line { units, unit_cents }
    }
    #[test]
    fn invoice_checks_all_lines() {
        let lines = [line(3, 10), line(2, 20)];
        assert_eq!(invoice(&lines, 70), Ok(()));
        assert_eq!(invoice(&lines, 40), Err(Issue::TotalMismatch));
        assert_eq!(invoice(&[], 0), Err(Issue::EmptyInvoice));
        assert_eq!(invoice(&[line(0, 1)], 0), Err(Issue::ZeroQuantity));
    }
    #[test]
    fn overflow_is_not_a_match() {
        assert_eq!(
            invoice(&[line(1, u64::MAX), line(1, 1)], 0),
            Err(Issue::Overflow)
        );
        assert_eq!(quote(line(2, u64::MAX), 0), Err(Issue::Overflow));
    }
    #[test]
    fn discount_bounds_and_rounding() {
        assert_eq!(quote(line(1, u64::MAX), 0), Ok(u64::MAX));
        assert_eq!(quote(line(1, 5), 5000), Ok(3));
        assert_eq!(quote(line(2, 5), 5000), Ok(5));
        assert_eq!(quote(line(1, 1), 10000), Ok(0));
        assert_eq!(quote(line(1, 1), 10001), Err(Issue::DiscountOutOfRange));
    }
    #[test]
    fn stage_preview_rejects_skips_and_regression() {
        use Stage::*;
        for (start, end) in [(New, Qualified), (Qualified, Proposed), (Proposed, Closed)] {
            assert_eq!(start.preview(end), (end, Change::Applied));
            assert_eq!(end.preview(end), (end, Change::AlreadyAtTarget));
            assert_eq!(end.preview(start), (end, Change::Invalid));
        }
        assert_eq!(New.preview(Closed), (New, Change::Invalid));
    }
}
