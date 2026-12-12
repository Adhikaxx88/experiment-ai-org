package api

import (
	"crypto/rand"
	"errors"
	"net/http"
	"os"
	"strings"
)

// A local administrator is provisioned for exactly one UUID, even before
// creating it. Never return a host repo path or edit a legacy project.
func (s *server) project(w http.ResponseWriter, r *request) error {
	s.drafts.Lock()
	defer s.drafts.Unlock()
	var name string
	var err error
	code := 200
	switch r.Method {
	case "POST", "PUT":
		name, err = r.field("name", "Key")
		if err != nil {
			return err
		}
		stmt := "UPDATE public.projects SET name=$2 WHERE id=$1 AND repo_path IS NULL RETURNING name"
		if r.Method == "POST" {
			code = 201
			stmt = "INSERT INTO public.projects(id,name) VALUES($1,$2) RETURNING name"
		}
		err = s.DB.QueryRowContext(r.Context(), stmt, r.Project, name).Scan(&name)
	case "GET":
		err = s.DB.QueryRowContext(r.Context(), "SELECT name FROM public.projects WHERE id=$1", r.Project).Scan(&name)
	case "DELETE":
		entries, err := os.ReadDir(os.Getenv("NUSA_ARTIFACT_DIR"))
		if err != nil {
			return err
		}
		for _, e := range entries {
			if strings.HasPrefix(e.Name(), draftPrefix(r)) {
				return conflict
			}
		}
		err = s.DB.QueryRowContext(r.Context(), "DELETE FROM public.projects WHERE id=$1 AND repo_path IS NULL RETURNING name", r.Project).Scan(&name)
		if err != nil {
			return err
		}
		w.WriteHeader(204)
		return nil
	}
	if err != nil {
		return err
	}
	return reply(w, code, object{"project_id": r.Project, "name": name})
}

func draftPrefix(r *request) string { return "draft-" + string(r.Project) + "-" }

// Local drafts are never evidence, indexed knowledge or executable policy.
// Single API instance. Keys contain only validated UUIDs and a fixed namespace.
func (s *server) draft(w http.ResponseWriter, r *request) error {
	s.drafts.Lock()
	defer s.drafts.Unlock()
	var one int
	if err := s.DB.QueryRowContext(r.Context(), "SELECT 1 FROM public.projects WHERE id=$1", r.Project).Scan(&one); err != nil {
		return err
	}
	root, err := os.OpenRoot(os.Getenv("NUSA_ARTIFACT_DIR"))
	if err != nil {
		return err
	}
	defer root.Close()
	kind := "kb"
	if strings.HasPrefix(r.Pattern, r.Method+" /api/v1/policies/") {
		kind = "policy"
	}
	name := draftPrefix(r) + kind + "-" + r.PathValue("doc")
	stat, err := root.Lstat(name)
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if err == nil && (!stat.Mode().IsRegular() || stat.Mode().Perm()&0077 != 0 || stat.Size() > 16384) {
		return denied
	}
	if r.Method == "POST" && err == nil {
		return conflict
	}
	if r.Method != "POST" && err != nil {
		return denied
	}
	code := 200
	var content string
	switch r.Method {
	case "DELETE":
		if err = root.Remove(name); err != nil {
			return err
		}
		w.WriteHeader(204)
		return nil
	case "GET":
		data, err := root.ReadFile(name)
		if err != nil {
			return err
		}
		content = string(data)
	default:
		content, err = r.field("content", "Text")
		if err != nil {
			return err
		}
		tmp := "pending-" + rand.Text()
		f, err := root.OpenFile(tmp, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if err != nil {
			return err
		}
		defer root.Remove(tmp)
		_, err = f.WriteString(content)
		if err = errors.Join(err, f.Sync(), f.Close()); err != nil {
			return err
		}
		if err = root.Rename(tmp, name); err != nil {
			return err
		}
		if r.Method == "POST" {
			code = 201
		}
	}
	return reply(w, code, object{"content": content})
}
