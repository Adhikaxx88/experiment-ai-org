package broker

import (
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"encoding/json"
	"strings"
	"testing"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/identity"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
)

func TestCommunication(t *testing.T) {
	f := setupOperation(t, 0, "communication")
	run := f.action.RunID
	seed := f.submit(t)
	if seed.Code != 200 {
		t.Fatal(seed.Code, seed.Body.String())
	}
	var original Result
	must(t, json.Unmarshal(seed.Body.Bytes(), &original))
	for _, op := range []string{"message.send", "message.ack"} {
		exec(t, f.db, "INSERT INTO public.iam_tools(project_id,tool_id,version,roles,capability,risk,input_schema,approved) SELECT project_id,$2,version,roles,capability,risk,input_schema,approved FROM public.iam_tools WHERE project_id=$1 AND tool_id='kb.read'", f.project, op)
		exec(t, f.db, "INSERT INTO public.broker_adapters(project_id,tool,version,operation) VALUES($1,$2,1,$2)", f.project, op)
	}
	exec(t, f.db, "INSERT INTO public.communication_members VALUES($1,$2,'buyer',true),($1,$2,'helper',false),($1,$2,'reader',false)", f.project, run)
	makeAction := func(base fixture, op, ref string, input any) fixture {
		base.action.Tool = c.Key(op)
		base.action.IdempotencyKey = c.Key(ref)
		base.action.Args.InputRefs = []c.Key{c.Key(ref)}
		base.grant = addGrant(t, f.db, f.project, run, base.action.Actor, c.Key(op), 100, false, nil, time.Now().Add(time.Hour))
		exec(t, f.db, "INSERT INTO public.broker_inputs(project_id,run_id,tool,resource,refs,operation,content,expires_at) VALUES($1,$2,$3,$4,ARRAY[$5::text],$3,$6,now()+interval '1 hour')", f.project, run, op, resource, ref, string(wire(t, input)))
		return base
	}
	msg := envelope{Message: "30000000-0000-4000-a000-000000000099", Receiver: "helper", Kind: "handoff", Context: "Review approved stock count", Evidence: original.Action, Expires: time.Now().Add(time.Hour)}
	send := makeAction(f, "message.send", "send", msg)
	result := send.submit(t)
	if result.Code != 200 {
		t.Fatal(result.Code, result.Body.String())
	}
	if replay := send.submit(t); replay.Code != 200 {
		t.Fatal(replay.Code)
	}
	helper := helperFixture(t, f)
	denied := func(req fixture) {
		t.Helper()
		resp := req.submit(t)
		if resp.Code != 403 || strings.Contains(resp.Body.String(), msg.Context) {
			t.Fatalf("expected scoped denial %d %s", resp.Code, resp.Body.String())
		}
	}
	denied(makeAction(f, "message.ack", "wrong_ack", map[string]any{"message_id": msg.Message}))
	ack := makeAction(helper, "message.ack", "right_ack", map[string]any{"message_id": msg.Message})
	received := ack.submit(t)
	if received.Code != 200 || !strings.Contains(received.Body.String(), msg.Context) {
		t.Fatalf("missing handoff %d %s", received.Code, received.Body.String())
	}
	retry := ack.submit(t)
	if retry.Code != 200 || !strings.Contains(retry.Body.String(), msg.Context) {
		t.Fatalf("lost ACK response: %d %s", retry.Code, retry.Body.String())
	}
	denied(makeAction(helper, "message.ack", "duplicate_ack", map[string]any{"message_id": msg.Message}))
	msg.Message = "30000000-0000-4000-a000-000000000098"
	denied(makeAction(f, "message.send", "duplicate_handoff", msg))
	msg.Kind = "context"
	msg.Receiver = "reader"
	denied(makeAction(helper, "message.send", "peer", msg))
	msg.Expires = time.Now().Add(-time.Minute)
	denied(makeAction(f, "message.send", "expired", msg))
	var messages, acks, tasks int
	must(t, f.db.QueryRow("SELECT (SELECT count(*) FROM public.agent_messages WHERE run_id=$1),(SELECT count(*) FROM public.message_acknowledgements a JOIN public.agent_messages m USING(message_id) WHERE m.run_id=$1),(SELECT count(*) FROM public.subtasks WHERE run_id=$1)", run).Scan(&messages, &acks, &tasks))
	if messages != 1 || acks != 1 || tasks != 1 {
		t.Fatalf("messages %d ACKs %d tasks %d", messages, acks, tasks)
	}
}

func helperFixture(t *testing.T, f fixture) fixture {
	t.Helper()
	run := f.action.RunID
	helper := f
	helper.action.Actor = "helper"
	pub, priv, err := ed25519.GenerateKey(rand.Reader)
	must(t, err)
	exec(t, f.db, "INSERT INTO public.iam_keys(project_id,actor,version,public_key,active) VALUES($1,'helper',1,$2,true)", f.project, []byte(pub))
	var tenant c.UUID
	must(t, f.db.QueryRow("SELECT tenant_id FROM public.iam_projects WHERE project_id=$1", f.project).Scan(&tenant))
	now := time.Now()
	claims, err := identity.NewClaims(tenant, f.project, "helper", 1, now, 3*time.Minute)
	must(t, err)
	sig, err := identity.Sign(priv, claims, now)
	must(t, err)
	helper.assertion = sig.TransportValue()
	must(t, (quota.Ledger{DB: f.db}).ConfigureAgent(context.Background(), quota.Scope{ProjectID: string(f.project), RunID: string(run), AgentID: "helper"}, quota.Limits{Total: 4, Tool: 4, Model: 1, Concurrent: 1, Deadline: time.Now().Add(time.Minute)}))
	return helper
}
