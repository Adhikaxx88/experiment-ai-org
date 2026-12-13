package main

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"time"
	"unicode/utf8"
)

func knowledgeAdmin(args []string) error {
	db, err := sql.Open("postgres", "sslmode=disable connect_timeout=2")
	if err != nil {
		return err
	}
	defer db.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	switch {
	case len(args) == 5 && args[0] == "kb-stage":
		data, err := io.ReadAll(io.LimitReader(os.Stdin, 1048577))
		if err != nil || len(data) == 0 || len(data) > 1048576 || !utf8.Valid(data) {
			return errors.New("invalid document bytes")
		}
		sum := fmt.Sprintf("%x", sha256.Sum256(data))
		var id string
		err = db.QueryRowContext(ctx, `INSERT INTO public.kb_uploads(tenant_id,project_id,resource,actor,content,checksum)
 SELECT p.tenant_id,p.project_id,r.resource_id,i.actor,$5,$6 FROM public.iam_projects p JOIN public.identities i USING(project_id)
 JOIN public.iam_resources r USING(project_id) WHERE p.tenant_id=$1 AND p.project_id=$2 AND r.resource_id=$3 AND i.actor=$4 AND i.active AND r.approved
 ORDER BY r.version DESC LIMIT 1 RETURNING id`, args[1], args[2], args[3], args[4], string(data), sum).Scan(&id)
		if err != nil {
			return err
		}
		return json.NewEncoder(os.Stdout).Encode(map[string]string{"upload_id": id, "checksum": sum})
	case len(args) == 1 && args[0] == "kb-expire":
		tx, err := db.BeginTx(ctx, nil)
		if err != nil {
			return err
		}
		defer tx.Rollback()
		for _, q := range []string{"DELETE FROM public.kb_uploads WHERE expires_at<=clock_timestamp()", "DELETE FROM public.kb_versions WHERE expires_at<=clock_timestamp()", "DELETE FROM public.kb_documents d WHERE NOT EXISTS(SELECT FROM public.kb_versions v WHERE (v.tenant_id,v.project_id,v.resource,v.document_id)=(d.tenant_id,d.project_id,d.resource,d.document_id))"} {
			if _, err = tx.ExecContext(ctx, q); err != nil {
				return err
			}
		}
		return tx.Commit()
	default:
		return errors.New("expected kb-stage tenant project resource actor or kb-expire")
	}
}
