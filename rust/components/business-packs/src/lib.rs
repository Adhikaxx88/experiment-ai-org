//! Pure, offline exercises. A passing check is not authorization to act.

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Domain {
    Hr,
    Legal,
    Marketing,
    Accounting,
    Sales,
    Crm,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Task {
    Onboarding,
    ClauseMatch,
    Brief,
    Invoice,
    Quote,
    StageChange,
}

impl Task {
    pub const ALL: [Self; 6] = [
        Self::Onboarding,
        Self::ClauseMatch,
        Self::Brief,
        Self::Invoice,
        Self::Quote,
        Self::StageChange,
    ];

    pub const fn domain(self) -> Domain {
        match self {
            Self::Onboarding => Domain::Hr,
            Self::ClauseMatch => Domain::Legal,
            Self::Brief => Domain::Marketing,
            Self::Invoice => Domain::Accounting,
            Self::Quote => Domain::Sales,
            Self::StageChange => Domain::Crm,
        }
    }
}

#[test]
fn six_distinct_domains() {
    for (i, task) in Task::ALL.iter().enumerate() {
        assert!(
            Task::ALL[..i]
                .iter()
                .all(|other| other.domain() != task.domain())
        );
    }
}
pub mod commerce;
pub mod documents;
