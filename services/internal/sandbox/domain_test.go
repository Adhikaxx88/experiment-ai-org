package sandbox

import "testing"

func TestPacks(t *testing.T) {
	for _, tc := range []struct{ domain, tool, input, want string }{
		{"coding", "format-go", `{"source":"package p\nvar x=3"}`, `{"formatted":"package p\n\nvar x = 3\n"}`},
		{"simulated-business", "quote", `{"units":20,"unit_price_cents":4000}`, `{"total_cents":80000}`},
		{"coding", "quote", "{}", ""}, {"simulated-business", "quote", `{"units":1}`, ""},
		{"simulated-business", "quote", `{"units":20,"unit_price_cents":4000,"recipient":"external"}`, ""},
	} {
		out, err := RunTool(tc.domain, tc.tool, tc.input)
		if tc.want == "" {
			if err == nil {
				t.Fatal("unexpected acceptance", tc)
			}
			continue
		}
		if err != nil || string(out) != tc.want {
			t.Fatalf("%s: %s %v", tc.tool, out, err)
		}
	}
}
