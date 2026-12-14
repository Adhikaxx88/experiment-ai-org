package sandboxrunner

import "testing"

func TestIncorrectArtifacts(t *testing.T) {
	if Verify("coding", "format-go", `{"source":"package p\nvar x=1"}`, `{"formatted":"package p\n\nvar x = 2\n"}`) == nil {
		t.Fatal("accepted changed source")
	}
	if Verify("simulated-business", "quote", `{"units":20,"unit_price_cents":4000}`, `{"total_cents":79999}`) == nil {
		t.Fatal("accepted wrong amount")
	}
}
