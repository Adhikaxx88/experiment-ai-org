package broker

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"testing"
)

func TestReconcileCompletedRequiresPersistedProof(t *testing.T) {
	t.Run("reserved ID without receipt", func(t *testing.T) {
		f := setup(t, 10000)
		exec(t, f.db, `CREATE FUNCTION public.t26_drop_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
 BEGIN RAISE EXCEPTION 'synthetic receipt outage'; END $$`)
		t.Cleanup(func() { exec(t, f.db, "DROP FUNCTION public.t26_drop_receipt() CASCADE") })
		exec(t, f.db, "CREATE TRIGGER t26_drop_receipt BEFORE INSERT ON public.receipts FOR EACH ROW EXECUTE FUNCTION public.t26_drop_receipt()")
		response := f.submit(t)
		if response.Code != http.StatusServiceUnavailable {
			t.Fatalf("dispatch status %d", response.Code)
		}
		var result Result
		must(t, json.Unmarshal(response.Body.Bytes(), &result))
		f.expectCounts(t, 1, 0)
		// Simulate an inconsistent dispatch state without modifying receipt history.
		exec(t, f.db, "UPDATE public.broker_dispatch SET state='COMPLETED' WHERE action_id=$1", result.Action)
		exec(t, f.db, "INSERT INTO public.watchdog_incidents(action_id,reason) VALUES($1,'STALLED')", result.Action)
		got, err := f.handler.Reconcile(context.Background(), f.project, f.action.RunID, result.Action)
		if !errors.Is(err, ErrUncertain) || got.State != "NEEDS_REVIEW" || got.Receipt != "" {
			t.Fatalf("claimed receipt: %+v (%v)", got, err)
		}
		var state string
		must(t, f.db.QueryRow("SELECT state FROM public.watchdog_incidents WHERE action_id=$1", result.Action).Scan(&state))
		if state == "RECONCILED" {
			t.Fatal("marked reconciled without durable proof")
		}
		f.expectCounts(t, 1, 0)
	})
	t.Run("allocated reference must match", func(t *testing.T) {
		f := setup(t, 10000)
		response := f.submit(t)
		if response.Code != http.StatusOK {
			t.Fatalf("dispatch status %d", response.Code)
		}
		var result Result
		must(t, json.Unmarshal(response.Body.Bytes(), &result))
		got, err := f.handler.Reconcile(context.Background(), f.project, f.action.RunID, result.Action)
		if err != nil || got.State != "COMPLETED" || got.Receipt == "" || got.Receipt != result.Receipt {
			t.Fatalf("valid proof rejected: %+v (%v)", got, err)
		}
		exec(t, f.db, "UPDATE public.broker_dispatch SET receipt_id=gen_random_uuid() WHERE action_id=$1", result.Action)
		got, err = f.handler.Reconcile(context.Background(), f.project, f.action.RunID, result.Action)
		if !errors.Is(err, ErrUncertain) || got.State != "NEEDS_REVIEW" || got.Receipt != "" {
			t.Fatalf("claimed mismatched proof: %+v (%v)", got, err)
		}
		f.expectCounts(t, 1, 1)
	})
}
