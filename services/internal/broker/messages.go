package broker

import (
	"context"
	"encoding/json"
	"errors"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
	"io"
	"strings"
	"time"
)

type envelope struct {
	Message  c.UUID    `json:"message_id"`
	Receiver c.Key     `json:"receiver"`
	Kind     string    `json:"kind"`
	Context  string    `json:"context"`
	Evidence c.UUID    `json:"evidence_action"`
	Expires  time.Time `json:"expires_at"`
}

func decodeMessage(raw string, v any) error {
	dec := json.NewDecoder(strings.NewReader(raw))
	dec.DisallowUnknownFields()
	if dec.Decode(v) != nil || dec.Decode(new(any)) != io.EOF {
		return c.ErrInvalid
	}
	return nil
}

func (s Service) communicate(ctx context.Context, snap registry.Snapshot, op, raw string) (observation, error) {
	var obs observation
	var id c.UUID
	tx, err := s.DB.BeginTx(ctx, nil)
	if err != nil {
		return obs, err
	}
	defer tx.Rollback()
	switch op {
	case "message.send":
		var m envelope
		if decodeMessage(raw, &m) != nil || m.Context == "" || len(m.Context) > 8192 || (m.Kind != "context" && m.Kind != "handoff") {
			return obs, c.ErrInvalid
		}
		err = tx.QueryRowContext(ctx, `INSERT INTO public.agent_messages(message_id,action_id,project_id,run_id,task_id,sender,receiver,kind,context_text,evidence_action,expires_at)
 SELECT $1,$2,src.project_id,src.run_id,$3,src.actor,dst.actor,$4,$5,$6,$7
 FROM public.communication_members src JOIN public.communication_members dst USING(project_id,run_id)
 JOIN public.identities si ON si.project_id=src.project_id AND si.actor=src.actor AND si.active
 JOIN public.identities di ON di.project_id=dst.project_id AND di.actor=dst.actor AND di.active
 WHERE src.project_id=$8 AND src.run_id=$9 AND src.actor=$10 AND dst.actor=$11 AND src.actor<>dst.actor AND (src.is_hub OR dst.is_hub)
 AND $7::timestamptz>clock_timestamp() AND $7::timestamptz<=clock_timestamp()+interval '1 day'
 AND EXISTS(SELECT FROM public.receipts r WHERE r.project_id=src.project_id AND r.run_id=src.run_id AND r.action_id=$6)
 RETURNING message_id`, m.Message, snap.ActionID, snap.Action.TaskID, m.Kind, m.Context, m.Evidence, m.Expires, snap.Scope.Project, snap.Action.RunID, snap.Scope.Actor, m.Receiver).Scan(&id)
	case "message.ack":
		var ack struct {
			Message c.UUID `json:"message_id"`
		}
		if decodeMessage(raw, &ack) != nil {
			return obs, c.ErrInvalid
		}
		var result []byte
		err = tx.QueryRowContext(ctx, `WITH accepted AS (
 INSERT INTO public.message_acknowledgements(message_id,action_id)
 SELECT m.message_id,$1 FROM public.agent_messages m JOIN public.communication_members src ON (src.project_id,src.run_id,src.actor)=(m.project_id,m.run_id,m.sender)
 JOIN public.communication_members dst ON (dst.project_id,dst.run_id,dst.actor)=(m.project_id,m.run_id,m.receiver)
 JOIN public.identities si ON (si.project_id,si.actor)=(m.project_id,m.sender) AND si.active
 WHERE m.message_id=$2 AND m.project_id=$3 AND m.run_id=$4 AND m.task_id=$5 AND m.receiver=$6 AND m.expires_at>clock_timestamp() AND (src.is_hub OR dst.is_hub)
 RETURNING message_id)
 SELECT m.message_id,json_build_object('message_id',m.message_id,'sender',m.sender,'receiver',m.receiver,'task_id',m.task_id,'kind',m.kind,'context',m.context_text,'evidence_action',m.evidence_action,'evidence_receipt',(SELECT r.receipt_ref FROM public.receipts r WHERE r.project_id=m.project_id AND r.run_id=m.run_id AND r.action_id=m.evidence_action),'expires_at',m.expires_at)
 FROM public.agent_messages m JOIN accepted USING(message_id)`, snap.ActionID, ack.Message, snap.Scope.Project, snap.Action.RunID, snap.Action.TaskID, snap.Scope.Actor).Scan(&id, &result)
		obs.output = string(result)
	default:
		return obs, errors.New("unknown communication operation")
	}
	if err != nil {
		return obs, err
	}
	obs.readback.Status = "VERIFIED"
	obs.readback.Source = "read_back"
	obs.readback.RecordID = id
	if obs.output == "" {
		obs.output = string(id)
	}
	return obs, tx.Commit()
}

func messageAuthorized(ctx context.Context, db lookup, snap registry.Snapshot, v asset) (bool, error) {
	if v.operation != "message.send" && v.operation != "message.ack" {
		return true, nil
	}
	var raw string
	if err := db.QueryRowContext(ctx, "SELECT content FROM public.broker_inputs WHERE id=$1 AND project_id=$2 AND run_id=$3", v.id, snap.Scope.Project, snap.Action.RunID).Scan(&raw); err != nil {
		return false, err
	}
	var ok bool
	if v.operation == "message.ack" {
		var ack struct {
			Message c.UUID `json:"message_id"`
		}
		if decodeMessage(raw, &ack) != nil || !validMessageID(ack.Message) {
			return false, nil
		}
		err := db.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.agent_messages m JOIN public.communication_members src ON (src.project_id,src.run_id,src.actor)=(m.project_id,m.run_id,m.sender)
 JOIN public.communication_members dst ON (dst.project_id,dst.run_id,dst.actor)=(m.project_id,m.run_id,m.receiver)
 JOIN public.identities si ON (si.project_id,si.actor)=(m.project_id,m.sender) AND si.active
 WHERE m.message_id=$1 AND m.project_id=$2 AND m.run_id=$3 AND m.task_id=$4 AND m.receiver=$5 AND m.expires_at>clock_timestamp() AND (src.is_hub OR dst.is_hub)
 AND NOT EXISTS(SELECT FROM public.message_acknowledgements a WHERE a.message_id=m.message_id))`, ack.Message, snap.Scope.Project, snap.Action.RunID, snap.Action.TaskID, snap.Scope.Actor).Scan(&ok)
		return ok, err
	}
	var m envelope
	if decodeMessage(raw, &m) != nil || !validMessageID(m.Message) || !validMessageID(m.Evidence) || strings.TrimSpace(m.Context) == "" || len(m.Context) > 8192 || (m.Kind != "context" && m.Kind != "handoff") {
		return false, nil
	}
	err := db.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.communication_members src JOIN public.communication_members dst USING(project_id,run_id)
 JOIN public.identities di ON (di.project_id,di.actor)=(dst.project_id,dst.actor) AND di.active
 WHERE src.project_id=$1 AND src.run_id=$2 AND src.actor=$3 AND dst.actor=$4 AND src.actor<>dst.actor AND (src.is_hub OR dst.is_hub)
 AND $5::timestamptz>clock_timestamp() AND $5::timestamptz<=clock_timestamp()+interval '1 day'
 AND EXISTS(SELECT FROM public.receipts r WHERE r.project_id=src.project_id AND r.run_id=src.run_id AND r.action_id=$6)
 AND NOT EXISTS(SELECT FROM public.agent_messages msg WHERE msg.message_id=$7 OR (msg.run_id=$2 AND msg.task_id=$8 AND msg.kind='handoff' AND $9='handoff')))`,
		snap.Scope.Project, snap.Action.RunID, snap.Scope.Actor, m.Receiver, m.Expires, m.Evidence, m.Message, snap.Action.TaskID, m.Kind).Scan(&ok)
	return ok, err
}
func validMessageID(id c.UUID) bool { b, _ := json.Marshal(id); return c.Validate("UUID", b) == nil }
