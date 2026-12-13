package policy

// Conflicts reports overlapping discretionary rules with incompatible outcomes.
// An explicit DENY retains the engine's existing deny precedence.
func (e *Engine) Conflicts() bool {
	for i, a := range e.p.Rules {
		for _, b := range e.p.Rules[i+1:] {
			if a.Decision == b.Decision || a.Decision == "DENY" || b.Decision == "DENY" || a.Subject.Role != b.Subject.Role || a.Action != b.Action || a.Resource != b.Resource {
				continue
			}
			if a.Subject.Actor != nil && b.Subject.Actor != nil && *a.Subject.Actor != *b.Subject.Actor {
				continue
			}
			if a.Condition.Max < b.Condition.Min || b.Condition.Max < a.Condition.Min {
				continue
			}
			for _, risk := range a.Condition.Risks {
				if riskContains(b.Condition.Risks, risk) {
					return true
				}
			}
		}
	}
	return false
}
