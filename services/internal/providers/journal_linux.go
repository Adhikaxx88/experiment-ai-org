//go:build linux

package providers

import (
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"syscall"

 "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
)

var jobName = regexp.MustCompile(`^job_[0-9a-f]{32}\.json$`)

type reservation struct {
	JobID string `json:"job_id"`
	RequestID string `json:"request_id"`
	RunID string `json:"run_id"`
	Model string `json:"model"`
	Hash string `json:"request_sha256"`
 Claim *quota.Claim `json:"claim,omitempty"`
 Receipt *quota.Receipt `json:"receipt,omitempty"`
}
type journal struct {
	dir string
	lock *os.File
}

// Only the digest and job metadata are retained, not prompt, output or CLI
// credential. On restart a former result is unavailable and must never be scored
// or silently redispatched. T07 handles quota reconciliation separately.
func NewPersistentServer(token string, models map[string]string, adapter Adapter, dir string) (*Server, error) {
	s, err := NewServer(token, models, adapter)
	if err != nil || !s.enabled {
		return nil, errors.New("persistent gateway requires valid configuration")
	}
	if !filepath.IsAbs(dir) || filepath.Clean(dir) != dir {
		return nil, errors.New("invalid journal path")
	}
	info, err := os.Lstat(dir)
	if err != nil || !info.IsDir() || info.Mode().Perm() != 0700 {
		return nil, errors.New("private job journal unavailable")
	}
	fd, err := syscall.Open(filepath.Join(dir, ".lock"), syscall.O_RDWR|syscall.O_CREAT|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0600)
	if err != nil {
		return nil, errors.New("job journal lock unavailable")
	}
	lock := os.NewFile(uintptr(fd), "gateway-journal-lock")
	info, err = lock.Stat()
	if err != nil || !info.Mode().IsRegular() || info.Mode().Perm() != 0600 || syscall.Flock(fd, syscall.LOCK_EX|syscall.LOCK_NB) != nil {
		lock.Close()
		return nil, errors.New("job journal is locked or invalid")
	}
	j := &journal{dir: dir, lock: lock}
	s.journal = j
	if err = j.load(s); err != nil {
		lock.Close()
		return nil, errors.New("job journal recovery failed")
	}
	return s, nil
}

func (j *journal) load(s *Server) error {
	files, err := os.ReadDir(j.dir)
	if err != nil || len(files) > jobLimit+2 {
		return errors.New("job journal capacity or read failure")
	}
	for _, f := range files {
		name := f.Name()
		if name == ".receipt-pending" {
 if !f.Type().IsRegular() {return errors.New("invalid temporary receipt")}; continue
 }
 if name == ".lock" {
			continue
		}
		if !jobName.MatchString(name) || !f.Type().IsRegular() {
			return errors.New("unexpected job journal entry")
		}
		info, e := f.Info()
		if e != nil || info.Mode().Perm() != 0600 || info.Size() > 2048 {
			return errors.New("invalid job reservation")
		}
		file, e := os.Open(filepath.Join(j.dir, name))
		if e != nil {
			return e
		}
		b, e := io.ReadAll(io.LimitReader(file, 2049))
		file.Close()
		var v reservation
		if e != nil || len(b)>2048 || !strictJSON(b) || json.Unmarshal(b,&v)!=nil || v.JobID+".json"!=name ||
			!identifier.MatchString(v.RequestID) || !identifier.MatchString(v.RunID) || !identifier.MatchString(v.Model) {
			return errors.New("corrupt job reservation")
		}
		var hash [32]byte
		h, e := hex.DecodeString(v.Hash)
		if e != nil || len(h)!=len(hash) || s.requests[v.RequestID]!=nil {
			return errors.New("invalid or duplicate reservation")
		}
		copy(hash[:], h)
		en := &entry{hash:hash, job:Job{ID:v.JobID, RequestID:v.RequestID, RunID:v.RunID, Provider:"codex", Model:v.Model,
			Status:"failed", Error:&Problem{503,"job_result_unavailable_after_restart"}}}
		if v.Claim != nil {
			if v.Claim.RequestID != v.RequestID || v.Claim.RunID != v.RunID || v.Claim.ProjectID == "" || v.Claim.AgentID == "" || v.Claim.LeaseToken == "" {
				return errors.New("invalid journal claim")
			}
			en.quotaClaim = v.Claim
		}
		if v.Receipt != nil {
			if v.Claim == nil || v.Receipt.Claim != *v.Claim || v.Receipt.EvidenceRef != v.JobID {
				return errors.New("unbound journal receipt")
			}
			en.recoveredReceipt = v.Receipt
		}
		s.jobs[v.JobID]=en
		s.requests[v.RequestID]=en
	}
	return nil
}
func (j *journal) reserve(en *entry) error {
	v := reservation{JobID:en.job.ID,RequestID:en.job.RequestID,RunID:en.job.RunID,Model:en.job.Model,Hash:hex.EncodeToString(en.hash[:]),Claim:en.quotaClaim}
	b, err := json.Marshal(v)
	if err != nil {
		return err
	}
	file, err := os.OpenFile(filepath.Join(j.dir,v.JobID+".json"),os.O_WRONLY|os.O_CREATE|os.O_EXCL,0600)
	if err != nil {
		return err
	}
	_, err = file.Write(b)
	if err==nil {
		err=file.Sync()
	}
	if e:=file.Close();err==nil {
		err=e
	}
	if err!=nil {
		return err
	}
	d,err:=os.Open(j.dir)
	if err!=nil {
		return err
	}
	defer d.Close()
	return d.Sync()
}

// Release only after Close and all child processes have terminated.
func (s *Server) Release() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if !s.closed || s.busy {
		return errors.New("gateway is still executing")
	}
	if s.journal!=nil {
		err:=s.journal.lock.Close()
		s.journal=nil
		return err
	}
	return nil
}

func (j *journal) saveReceipt(en *entry, receipt quota.Receipt) error {
	v := reservation{JobID: en.job.ID, RequestID: en.job.RequestID, RunID: en.job.RunID, Model: en.job.Model, Hash: hex.EncodeToString(en.hash[:]), Claim: en.quotaClaim, Receipt: &receipt}
	body, err := json.Marshal(v)
	if err != nil { return err }
	// The exclusive journal lock and single active job serialize receipt writes.
	tmp := filepath.Join(j.dir, ".receipt-pending")
	fd, err := syscall.Open(tmp, syscall.O_WRONLY|syscall.O_CREAT|syscall.O_TRUNC|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0600)
	if err != nil { return err }
	f := os.NewFile(uintptr(fd), tmp)
	if _, err = f.Write(body); err == nil { err = f.Sync() }
	closeErr := f.Close()
	if err != nil { return err }
	if closeErr != nil { return closeErr }
	if err = os.Rename(tmp, filepath.Join(j.dir, v.JobID+".json")); err != nil { return err }
	d, err := os.Open(j.dir)
	if err != nil { return err }
	defer d.Close()
	return d.Sync()
}
