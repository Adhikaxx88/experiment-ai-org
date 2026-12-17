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
	t.Run("matching receipt without verified outcome", func(t *testing.T) {
		f := setup(t, 10000)
		exec(t, f.db, `CREATE FUNCTION public.t26_drop_outcome() RETURNS trigger LANGUAGE plpgsql AS $$
 BEGIN RAISE EXCEPTION 'synthetic outcome outage'; END $$`)
		t.Cleanup(func() { exec(t, f.db, "DROP FUNCTION public.t26_drop_outcome() CASCADE") })
		exec(t, f.db, `CREATE TRIGGER t26_drop_outcome BEFORE INSERT ON public.run_events
 FOR EACH ROW WHEN (NEW.kind='outcome.recorded') EXECUTE FUNCTION public.t26_drop_outcome()`)
		response := f.submit(t)
		if response.Code != http.StatusServiceUnavailable {
			t.Fatalf("dispatch status %d", response.Code)
		}
		var result Result
		must(t, json.Unmarshal(response.Body.Bytes(), &result))
		f.expectCounts(t, 1, 1)
		var receiptMatches, hasOutcome bool
		must(t, f.db.QueryRow(`SELECT EXISTS(SELECT FROM public.receipts r
 JOIN public.broker_dispatch d USING(project_id,run_id,action_id)
 WHERE r.action_id=$1 AND r.receipt_ref=d.receipt_id::text),
 EXISTS(SELECT FROM public.run_events WHERE action_id=$1 AND kind='outcome.recorded')`,
			result.Action).Scan(&receiptMatches, &hasOutcome))
		if !receiptMatches || hasOutcome {
			t.Fatal("fixture needs a matching receipt without outcome evidence")
		}
		exec(t, f.db, "UPDATE public.broker_dispatch SET state='COMPLETED' WHERE action_id=$1", result.Action)
		got, err := f.handler.Reconcile(context.Background(), f.project, f.action.RunID, result.Action)
		if !errors.Is(err, ErrUncertain) || got.State != "NEEDS_REVIEW" || got.Receipt != "" {
			t.Fatalf("claimed a receipt without verified outcome: %+v (%v)", got, err)
		}
		f.expectCounts(t, 1, 1)
	})
	t.Run("allocated reference must match", func(t *testing.T) {
		f := setup(t, 10000)
		response := f.submit(t)
		if response.Code != http.StatusOK {
			t.Fatalf("dispatch status %d", response.Code)
		}
		var result Result
		must(t, json.Unmarshal(response.Body.Bytes(), &result))
		exec(t, f.db, "INSERT INTO public.watchdog_incidents(action_id,reason) VALUES($1,'STALLED')", result.Action)
		got, err := f.handler.Reconcile(context.Background(), f.project, f.action.RunID, result.Action)
		if err != nil || got.State != "COMPLETED" || got.Receipt == "" || got.Receipt != result.Receipt {
			t.Fatalf("valid proof rejected: %+v (%v)", got, err)
		}
		var state string
		must(t, f.db.QueryRow("SELECT state FROM public.watchdog_incidents WHERE action_id=$1", result.Action).Scan(&state))
		if state != "RECONCILED" {
			t.Fatalf("valid proof did not reconcile the incident: %s", state)
		}
		exec(t, f.db, "UPDATE public.broker_dispatch SET receipt_id=gen_random_uuid() WHERE action_id=$1", result.Action)
		got, err = f.handler.Reconcile(context.Background(), f.project, f.action.RunID, result.Action)
		if !errors.Is(err, ErrUncertain) || got.State != "NEEDS_REVIEW" || got.Receipt != "" {
			t.Fatalf("claimed mismatched proof: %+v (%v)", got, err)
		}
		f.expectCounts(t, 1, 1)
	})
}
