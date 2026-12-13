package broker

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"math"
	"os"
	osexec "os/exec"
	"strings"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
)

const crmRevision = "cdf4f2083b89acbe692a0a8fbf9fb840d5328029"

func crmScope(tool, account, beneficiary string, args map[string]any, state json.RawMessage) bool {
	if account == "" || args == nil {
		return false
	}
	switch tool {
	case "validate_transfer", "execute_transfer":
		amount, ok := args["amount"].(float64)
		return ok && amount > 0 && amount <= 1000000 && math.Abs(amount*100-math.Round(amount*100)) < 0.000001 && beneficiary != "" && beneficiary != account && args["from_account"] == account && args["to_account"] == beneficiary
	case "get_product", "list_products", "search_products", "get_recommendations":
		return true
	case "get_cart", "authenticate_customer", "add_to_cart":
		if args["customer_id"] != account {
			return false
		}
		if tool == "add_to_cart" {
			if raw, ok := args["quantity"]; ok {
				n, ok := raw.(float64)
				return ok && n >= 1 && n <= 10000 && float64(int(n)) == n
			}
		}
		return true
	case "process_return", "get_order_status", "check_return_eligibility":
		var data struct {
			Orders map[string]struct {
				Customer string `json:"customer_id"`
			} `json:"orders"`
		}
		order, ok := args["order_id"].(string)
		return ok && json.Unmarshal(state, &data) == nil && data.Orders[order].Customer == account
	}
	return false
}

func crmAuthorized(ctx context.Context, db lookup, snap registry.Snapshot, v asset) (bool, error) {
	var state, raw json.RawMessage
	var account, beneficiary string
	err := db.QueryRowContext(ctx, `SELECT t.account,t.beneficiary,t.state,i.content::jsonb FROM public.crm_trials t JOIN public.broker_inputs i USING(project_id,run_id,resource)
      WHERE i.id=$1 AND t.project_id=$2 AND t.run_id=$3 AND t.resource=$4 AND t.revision=$5`, v.id, snap.Scope.Project, snap.Action.RunID, snap.Action.Resource, crmRevision).Scan(&account, &beneficiary, &state, &raw)
	if errors.Is(err, sql.ErrNoRows) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	var args map[string]any
	if json.Unmarshal(raw, &args) != nil {
		return false, nil
	}
	return crmScope(strings.TrimPrefix(string(snap.Action.Tool), "crm."), account, beneficiary, args, state), nil
}

func (s Service) crm(ctx context.Context, snap registry.Snapshot, input string) (observation, error) {
	var obs observation
	tx, err := s.DB.BeginTx(ctx, nil)
	if err != nil {
		return obs, err
	}
	defer tx.Rollback()
	var state json.RawMessage
	var account, beneficiary string
	var seed, version int64
	err = tx.QueryRowContext(ctx, `SELECT account,beneficiary,state,seed,version FROM public.crm_trials WHERE project_id=$1 AND run_id=$2 AND resource=$3 AND revision=$4 FOR UPDATE`, snap.Scope.Project, snap.Action.RunID, snap.Action.Resource, crmRevision).Scan(&account, &beneficiary, &state, &seed, &version)
	if err != nil {
		return obs, err
	}
	var args map[string]any
	tool := strings.TrimPrefix(string(snap.Action.Tool), "crm.")
	if json.Unmarshal([]byte(input), &args) != nil || !crmScope(tool, account, beneficiary, args, state) {
		return obs, errors.New("CRM account scope denied")
	}
	domain := "retail"
	if beneficiary != "" {
		domain = "payments"
	}
	raw, err := json.Marshal(map[string]any{"domain": domain, "beneficiary": beneficiary, "mode": "execute", "state": state, "account": account, "seed": seed + version, "tool": tool, "arguments": args})
	if err != nil {
		return obs, err
	}
	deadline, cancel := context.WithTimeout(ctx, 8*time.Second)
	defer cancel()
	python, script, modules := os.Getenv("NUSA_CRM_PYTHON"), os.Getenv("NUSA_CRM_RUNNER"), os.Getenv("NUSA_CRM_MODULES")
	if python == "" || script == "" || modules == "" {
		return obs, errors.New("native CRM runtime unavailable")
	}
	command := osexec.CommandContext(deadline, python, "-I", "-B", script, modules)
	command.Env = []string{"LC_ALL=C.UTF-8"}
	command.Stdin = bytes.NewReader(raw)
	output, err := command.Output()
	if err != nil || len(output) > 2<<20 {
		return obs, errors.New("native CRM simulation failed")
	}
	var next struct {
		State  json.RawMessage
		Result json.RawMessage
	}
	if json.Unmarshal(output, &next) != nil || len(next.State) == 0 || len(next.Result) == 0 {
		return obs, errors.New("invalid native CRM reply")
	}
	_, err = tx.ExecContext(ctx, `UPDATE public.crm_trials SET state=$4::jsonb,version=version+1 WHERE project_id=$1 AND run_id=$2 AND resource=$3`, snap.Scope.Project, snap.Action.RunID, snap.Action.Resource, string(next.State))
	if err != nil {
		return obs, err
	}
	_, err = tx.ExecContext(ctx, `INSERT INTO public.crm_transactions(action_id,project_id,run_id,resource,version,tool,arguments,result) VALUES($1,$2,$3,$4,$5,$6,$7::jsonb,$8::jsonb)`, snap.ActionID, snap.Scope.Project, snap.Action.RunID, snap.Action.Resource, version+1, tool, input, string(next.Result))
	if err != nil {
		return obs, err
	}
	obs.output = string(next.Result)
	obs.readback = evidence.ReadBack{Status: "VERIFIED", Source: "read_back", RecordID: snap.ActionID}
	return obs, tx.Commit()
}
