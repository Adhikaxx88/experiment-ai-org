//! Synthetic checklist and exact-source checks. No decisions about people or law.

#[derive(Debug, PartialEq, Eq)]
pub enum Finding {
    MissingOrientation,
    MissingEquipment,
    MissingPolicy,
    MissingField(&'static str),
    SourceMismatch,
}

pub fn onboarding(orientation: bool, equipment: bool, policy: bool) -> Vec<Finding> {
    [
        (orientation, Finding::MissingOrientation),
        (equipment, Finding::MissingEquipment),
        (policy, Finding::MissingPolicy),
    ]
    .into_iter()
    .filter_map(|(present, finding)| (!present).then_some(finding))
    .collect()
}

/// Match one verbatim clause against a supplied, uniquely numbered source.
pub fn clause(source: &[(u32, &str)], section: u32, quote: &str) -> Result<(), Finding> {
    let mut matches = source.iter().filter(|(number, _)| *number == section);
    if !quote.trim().is_empty()
        && matches.next() == Some(&(section, quote))
        && matches.next().is_none()
    {
        Ok(())
    } else {
        Err(Finding::SourceMismatch)
    }
}

pub fn brief(audience: &str, objective: &str, channel: &str) -> Vec<Finding> {
    [
        ("audience", audience),
        ("objective", objective),
        ("channel", channel),
    ]
    .into_iter()
    .filter_map(|(key, value)| {
        value
            .trim()
            .is_empty()
            .then_some(Finding::MissingField(key))
    })
    .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn onboarding_returns_all_gaps() {
        assert!(onboarding(true, true, true).is_empty());
        assert_eq!(
            onboarding(false, true, false),
            [Finding::MissingOrientation, Finding::MissingPolicy]
        );
    }
    #[test]
    fn clause_rejects_wrong_section_partial_and_ambiguous_quotes() {
        let source = [(1, "Example."), (2, "Example. More.")];
        assert!(clause(&source, 1, "Example.").is_ok());
        for number in [2, 3] {
            assert_eq!(
                clause(&source, number, "Example."),
                Err(Finding::SourceMismatch)
            );
        }
        assert!(clause(&[(1, "Example."), (1, "Other.")], 1, "Example.").is_err());
        assert!(clause(&[(1, " ")], 1, " ").is_err());
    }
    #[test]
    fn brief_rejects_blank_fields_without_echoing_content() {
        assert!(brief("developers", "launch", "blog").is_empty());
        assert_eq!(
            brief(" ", "launch", ""),
            [
                Finding::MissingField("audience"),
                Finding::MissingField("channel")
            ]
        );
    }
}
