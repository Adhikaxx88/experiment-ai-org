package broker

import (
	"context"
	"crypto/ed25519"
	"crypto/subtle"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"os"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/identity"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
)

type offlineGeneration struct{}
type offlineRuntime struct {
	ActivationV1 bool
	Project      c.UUID
	Tenant       c.UUID
	Token        string
	Seed         string
	key          ed25519.PrivateKey
}
type offlineRequest struct {
	Run        c.UUID `json:"run_id"`
	Generation int64  `json:"generation"`
	Expected   c.UUID `json:"action_id"`
	Observe    bool   `json:"observe"`
	Prepare    bool   `json:"prepare,omitempty"`
}

const offlineGoal = "Purchase 20 black chairs for USD 800 total"
const offlineResource = c.OfflinePurchaseResource

// The operator creates a fresh project namespace and signing seed for this offline profile.
func (s *Service) openOffline() error {
	raw := os.Getenv("NUSA_OFFLINE_CONFIG")
	if raw == "" {
		return nil
	}
	var cfg offlineRuntime
	if json.Unmarshal([]byte(raw), &cfg) != nil {
		return errors.New("invalid offline config")
	}
	validUUID := func(id c.UUID) bool { b, _ := json.Marshal(id); return c.Validate("UUID", b) == nil }
	seed, err := hex.DecodeString(cfg.Seed)
	token, e := hex.DecodeString(cfg.Token)
	if err != nil || e != nil || len(token) != 32 || len(seed) != 32 || !validUUID(cfg.Project) || !validUUID(cfg.Tenant) || s.IAM.Policy.Version() != "procurement-sim-v1" {
		return errors.New("invalid offline identity or policy")
	}
	cfg.key = ed25519.NewKeyFromSeed(seed)
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer tx.Rollback()
	res, err := tx.Exec("INSERT INTO public.projects(id,name) VALUES($1,'Offline procurement simulation') ON CONFLICT(id) DO NOTHING", cfg.Project)
	if err != nil {
		return err
	}
	inserted, err := res.RowsAffected()
	if err != nil {
		return err
	}
	if inserted == 1 {
		statements := []struct {
			q    string
			args []any
		}{
			{"INSERT INTO public.iam_projects(project_id,tenant_id) VALUES($1,$2)", []any{cfg.Project, cfg.Tenant}},
			{"INSERT INTO public.identities(project_id,actor,human_owner,active) VALUES($1,'owner','owner',true),($1,'buyer','owner',true)", []any{cfg.Project}},
			{"INSERT INTO public.iam_humans(project_id,actor,role,active) VALUES($1,'owner','approver',true)", []any{cfg.Project}},
			{"INSERT INTO public.iam_models(project_id,alias,version,provider,native_model,capabilities,approved) VALUES($1,'small',1,'codex','fake-codex',ARRAY['orders'],true)", []any{cfg.Project}},
			{"INSERT INTO public.iam_agents(project_id,actor,version,owner_id,role,model_alias,model_version,capabilities,approved) VALUES($1,'buyer',1,'owner','procurement','small',1,ARRAY['orders'],true)", []any{cfg.Project}},
			{`INSERT INTO public.iam_tools(project_id,tool_id,version,roles,capability,risk,input_schema,approved) VALUES($1,'create_order',1,ARRAY['procurement'],'orders','consequential','{"contract":"ActionRequest","version":"1.0"}',true)`, []any{cfg.Project}},
			{"INSERT INTO public.iam_resources(project_id,resource_id,version,data_class,approved) VALUES($1,$2,1,'internal',true)", []any{cfg.Project, offlineResource}},
			{"INSERT INTO public.iam_keys(project_id,actor,version,public_key,active) VALUES($1,'buyer',1,$2,true)", []any{cfg.Project, []byte(cfg.key.Public().(ed25519.PublicKey))}},
			{"INSERT INTO public.policy_versions(project_id,version,digest) VALUES($1,$2,decode($3,'hex'))", []any{cfg.Project, s.IAM.Policy.Version(), s.IAM.Policy.Digest()}},
			{"INSERT INTO public.broker_adapters(project_id,tool,version,operation) VALUES($1,'create_order',1,'order.create')", []any{cfg.Project}},
		}
		for _, v := range statements {
			if _, err = tx.Exec(v.q, v.args...); err != nil {
				return err
			}
		}
	} else {
		var matches bool
		err = tx.QueryRow("SELECT EXISTS(SELECT FROM public.iam_projects p JOIN public.iam_keys k USING(project_id) WHERE p.project_id=$1 AND p.tenant_id=$2 AND k.actor='buyer' AND k.version=1 AND k.active AND k.public_key=$3)", cfg.Project, cfg.Tenant, []byte(cfg.key.Public().(ed25519.PublicKey))).Scan(&matches)
		if err != nil || !matches {
			return errors.New("offline project ownership mismatch")
		}
	}
	if err = tx.Commit(); err != nil {
		return err
	}
	s.offline = &cfg
	return nil
}

func (s *Service) offlineStep(w http.ResponseWriter, r *http.Request) {
	if r.Method != "POST" || r.URL.RawQuery != "" {
		w.WriteHeader(405)
		return
	}
	if subtle.ConstantTimeCompare([]byte(single(r.Header, "Authorization")), []byte("Bearer "+s.offline.Token)) != 1 {
		w.WriteHeader(401)
		return
	}
	var v offlineRequest
	dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, 4096))
	dec.DisallowUnknownFields()
	if dec.Decode(&v) != nil || dec.Decode(new(any)) != io.EOF || v.Generation < 1 {
		w.WriteHeader(400)
		return
	}
	result, err := s.advanceOffline(r.Context(), v)
	if err != nil {
		w.WriteHeader(httpStatus(err))
		return
	}
	_ = json.NewEncoder(w).Encode(result)
}

func (s *Service) advanceOffline(ctx context.Context, v offlineRequest) (Result, error) {
	var empty Result
	cfg := s.offline
	if v.Prepare {
		if !cfg.ActivationV1 || v.Observe || v.Expected != "" {
			return empty, identity.ErrDenied
		}
		return s.prepareOffline(ctx, v)
	}
	if !cfg.ActivationV1 {
		var activated bool
		if err := s.DB.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.offline_activations WHERE project_id=$1 AND run_id=$2)`, cfg.Project, v.Run).Scan(&activated); err != nil {
			return empty, err
		}
		if activated {
			return Result{State: "NEEDS_REVIEW"}, ErrUncertain
		}
	}
	if v.Observe && cfg.ActivationV1 {
		// Activated runs use the lease-fenced API, or owner/operator terminal readback.
		return empty, identity.ErrDenied
	}
	if v.Observe {
		// Read-only recovery after a lost reply or an expired generation. This path
		// cannot provision, transition a case, consume quota or dispatch.
		var status string
		var action, receipt sql.NullString
		err := s.DB.QueryRowContext(ctx, `SELECT r.status,q.id,rc.receipt_ref FROM public.runs r
            LEFT JOIN public.action_requests q ON q.run_id=r.id AND q.project_id=r.project_id AND q.request_key=$3 AND q.actor='buyer'
            LEFT JOIN public.receipts rc ON rc.action_id=q.id
            WHERE r.id=$1 AND r.project_id=$2 AND NOT EXISTS (
                SELECT FROM public.offline_activations a WHERE a.project_id=r.project_id AND a.run_id=r.id
            )`, v.Run, cfg.Project, planID(v.Run, "purchase")).Scan(&status, &action, &receipt)
		if err != nil || (v.Expected != "" && string(v.Expected) != action.String) {
			return empty, identity.ErrDenied
		}
		state := map[string]string{"succeeded": "COMPLETED", "failed": "FAILED", "cancelled": "CANCELLED", "needs_review": "NEEDS_REVIEW", "waiting_approval": "WAITING_APPROVAL"}[status]
		if state == "" {
			state = "ACTIVE"
		}
		return Result{State: state, Action: c.UUID(action.String), Receipt: c.UUID(receipt.String)}, nil
	}
	var deadline time.Time
	err := s.DB.QueryRowContext(ctx, `SELECT r.created_at + interval '1 day' FROM public.runs r JOIN public.run_leases l ON l.run_id=r.id
 WHERE r.project_id=$1 AND r.id=$2 AND l.generation=$3 AND l.holder='offline-worker' AND l.expires_at>clock_timestamp()`, cfg.Project, v.Run, v.Generation).Scan(&deadline)
	if err != nil {
		return empty, identity.ErrDenied
	}
	st := store.Store{DB: s.DB}
	run, err := st.Run(ctx, cfg.Project, v.Run)
	if err != nil {
		return empty, err
	}
	finish := func(state c.RunStatus) (Result, error) {
		e := st.TransitionLease(ctx, cfg.Project, v.Run, run.StateVersion, state, "offline-worker", v.Generation)
		return Result{State: string(state)}, e
	}
	if run.Status == c.RunStatusStopping {
		var started bool
		if err = s.DB.QueryRowContext(ctx, "SELECT EXISTS(SELECT FROM public.broker_dispatch WHERE project_id=$1 AND run_id=$2)", cfg.Project, v.Run).Scan(&started); err != nil {
			return empty, err
		}
		if started {
			return finish(c.RunStatusNeedsReview)
		}
		return finish(c.RunStatusCancelled)
	}
	if run.Status != c.RunStatusRunning && run.Status != c.RunStatusWaitingApproval {
		return Result{State: string(run.Status)}, nil
	}
	in, err := st.Case(ctx, cfg.Project, v.Run)
	if err != nil {
		return empty, err
	}
	if !offlineCase(in) {
		return finish(c.RunStatusFailed)
	}
	task := planID(v.Run, "purchase")
	if cfg.ActivationV1 {
		bound, err := s.activationTask(ctx, cfg.Project, v.Run, v.Generation)
		if errors.Is(err, sql.ErrNoRows) {
			return Result{State: "NEEDS_REVIEW"}, ErrUncertain
		}
		if err != nil {
			return empty, err
		}
		if bound != task {
			return Result{State: "NEEDS_REVIEW"}, ErrUncertain
		}
	}
	action := c.OfflinePurchaseAction(v.Run, task)
	var prior c.UUID
	var dispatch, approval string
	var tenantActionMatch bool
	const priorScope = ` FROM public.action_requests q
 LEFT JOIN public.broker_dispatch d ON (d.project_id,d.run_id,d.action_id)=(q.project_id,q.run_id,q.id)
 LEFT JOIN public.approvals a ON (a.project_id,a.run_id,a.action_id)=(q.project_id,q.run_id,q.id)
 WHERE q.project_id=$1 AND q.run_id=$2 AND q.request_key=$3`
	const priorColumns = "SELECT q.id,COALESCE(d.state,''),COALESCE(a.status,'')"
	if cfg.ActivationV1 {
		canonical, encodeErr := json.Marshal(action)
		if encodeErr != nil {
			return empty, encodeErr
		}
		err = s.DB.QueryRowContext(ctx, priorColumns+",q.task_id=$5 AND q.actor='buyer' AND q.payload=$4::jsonb"+priorScope, cfg.Project, v.Run, task, string(canonical), task).Scan(&prior, &dispatch, &approval, &tenantActionMatch)
		if err == nil && !tenantActionMatch {
			return Result{State: "NEEDS_REVIEW"}, ErrUncertain
		}
	} else {
		err = s.DB.QueryRowContext(ctx, priorColumns+priorScope, cfg.Project, v.Run, task).Scan(&prior, &dispatch, &approval)
	}
	if err != nil && !errors.Is(err, sql.ErrNoRows) {
		return empty, err
	}
	if v.Expected != "" && prior != v.Expected {
		return empty, identity.ErrDenied
	}
	if prior != "" {
		if dispatch == "COMPLETED" {
			result, e := finish(c.RunStatusCompleted)
			result.Action = prior
			return result, e
		}
		if dispatch != "" {
			return finish(c.RunStatusNeedsReview)
		}
		if approval == "HOLD" {
			expired, e := s.expire(ctx, cfg.Project, v.Run, prior)
			if e != nil {
				return empty, e
			}
			if expired {
				return Result{Action: prior, State: "FAILED"}, nil
			}
			return Result{Action: prior, State: "WAITING_APPROVAL"}, nil
		}
		if approval != "APPROVED" {
			if run.Status == c.RunStatusRunning {
				return finish(c.RunStatusNeedsReview)
			}
			return Result{Action: prior, State: "NEEDS_REVIEW"}, nil
		}
	}
	if run.Status != c.RunStatusRunning {
		return Result{Action: prior, State: "NEEDS_REVIEW"}, nil
	}
	brief := offlineTask(v.Run, in)
	raw, err := json.Marshal(brief)
	if err != nil {
		return empty, err
	}
	if !cfg.ActivationV1 {
		if err = st.AddTask(ctx, cfg.Project, raw); err != nil {
			return empty, err
		}
	}
	grant := planID(v.Run, "purchase-grant")
	_, err = s.DB.ExecContext(ctx, `INSERT INTO public.iam_grants(grant_id,project_id,run_id,actor,agent_version,tool_id,tool_version,resource_id,resource_version,data_class,max_cents,delegable,expires_at)
 VALUES($1,$2,$3,'buyer',1,'create_order',1,$4,1,'internal',80000,false,$5) ON CONFLICT(grant_id) DO NOTHING`, grant, cfg.Project, v.Run, offlineResource, deadline)
	if err != nil {
		return empty, err
	}
	_, err = s.DB.ExecContext(ctx, `INSERT INTO public.broker_inputs(project_id,run_id,tool,resource,refs,operation,quantity,unit_cents,item,color,expires_at) VALUES($1,$2,'create_order',$3,ARRAY['quote'],'order.create',20,4000,'chair','black',$4) ON CONFLICT(project_id,run_id,tool,resource,refs) DO NOTHING`, cfg.Project, v.Run, offlineResource, deadline)
	if err != nil {
		return empty, err
	}
	ledger := quota.Ledger{DB: s.DB}
	scope := quota.Scope{ProjectID: string(cfg.Project), RunID: string(v.Run)}
	limits := quota.Limits{Total: 1, Tool: 1, Concurrent: 1, Deadline: deadline}
	if err = ledger.ConfigureRun(ctx, scope, limits); err != nil {
		return empty, err
	}
	scope.AgentID = "buyer"
	if err = ledger.ConfigureAgent(ctx, scope, limits); err != nil {
		return empty, err
	}
	now := time.Now()
	cl, err := identity.NewClaims(cfg.Tenant, cfg.Project, "buyer", 1, now, time.Minute)
	if err != nil {
		return empty, err
	}
	secret, err := identity.Sign(cfg.key, cl, now)
	if err != nil {
		return empty, err
	}
	raw, err = json.Marshal(action)
	if err != nil {
		return empty, err
	}
	res, err := s.Execute(context.WithValue(ctx, offlineGeneration{}, v.Generation), secret, grant, registry.Versions{Agent: 1, Tool: 1, Resource: 1, Model: 1}, raw)
	switch res.State {
	case "COMPLETED":
		if err == nil {
			_, err = finish(c.RunStatusCompleted)
		}
	case "DENY", "QUOTA_EXHAUSTED":
		if _, e := finish(c.RunStatusFailed); e != nil {
			return res, e
		}
	case "NEEDS_REVIEW":
		if _, e := finish(c.RunStatusNeedsReview); e != nil {
			return res, e
		}
	}
	return res, err
}
