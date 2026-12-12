package evidence

import (
	"bytes"
	"crypto/rand"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"io"
	"os"
	"strconv"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

// ReadBack is the closed projection of the adapter's actual observation.
// Never accept arbitrary text, paths, provider payloads or a model's explanation.
type ReadBack struct {
	Status      string `json:"status"`
	Source      string `json:"source"`
	RecordID    c.UUID `json:"record_id"`
	Quantity    int64  `json:"quantity"`
	AmountCents int64  `json:"amount_cents"`
}

func uuid(id c.UUID) bool {
	b, _ := json.Marshal(id)
	return c.Validate("UUID", b) == nil && id != "00000000-0000-0000-0000-000000000000"
}
func (o ReadBack) valid() bool {
	if o.Quantity < 0 || o.Quantity > 9007199254740991 || o.AmountCents < 0 || o.AmountCents > 9007199254740991 {
		return false
	}
	switch o.Status {
	case "VERIFIED", "MISMATCH":
		return (o.Source == "read_back" || o.Source == "evaluator") && uuid(o.RecordID)
	case "UNKNOWN", "EVALUATOR_ERROR":
		return ((o.Status == "UNKNOWN" && o.Source == "read_back") || (o.Status == "EVALUATOR_ERROR" && o.Source == "evaluator")) &&
			o.RecordID == "" && o.Quantity == 0 && o.AmountCents == 0
	}
	return false
}

type volume struct {
	root      *os.Root
	retention time.Duration
}

func openVolume() (*volume, error) {
	days := 30
	if v := os.Getenv("NUSA_RETENTION_DAYS"); v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 1 || n > 3650 {
			return nil, errors.New("invalid evidence retention")
		}
		days = n
	}
	path := os.Getenv("NUSA_ARTIFACT_DIR")
	if path == "" {
		return nil, errors.New("missing private evidence directory")
	}
	st, err := os.Lstat(path)
	if err != nil || !st.IsDir() || st.Mode().Perm()&0077 != 0 {
		return nil, errors.New("unsafe evidence directory")
	}
	root, err := os.OpenRoot(path)
	if err != nil {
		return nil, err
	}
	return &volume{root, time.Duration(days) * 24 * time.Hour}, nil
}

// Write before publishing a DB reference. Never overwrite or remove a file
// on an ambiguous COMMIT. Unreferenced files are invisible to the reader.
func (v *volume) write(id c.UUID, data []byte) error {
	if !uuid(id) {
		return ErrIntegrity
	}
	name := string(id)
	f, err := v.root.OpenFile(name, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	_, err = f.Write(data)
	if err == nil {
		err = f.Sync()
	}
	err = errors.Join(err, f.Close())
	if err == nil {
		dir, e := v.root.Open(".")
		if e != nil {
			return e
		}
		err = errors.Join(dir.Sync(), dir.Close())
	}
	if err != nil {
		v.root.Remove(name)
	}
	return err
}

func (v *volume) read(id c.UUID, digest []byte) (ReadBack, error) {
	var o ReadBack
	if !uuid(id) {
		return o, ErrIntegrity
	}
	st, err := v.root.Lstat(string(id))
	if err != nil || !st.Mode().IsRegular() || st.Mode().Perm()&0077 != 0 || st.Size() > 2048 {
		return o, ErrIntegrity
	}
	file, err := v.root.Open(string(id))
	if err != nil {
		return o, ErrIntegrity
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, 2049))
	sum := sha256.Sum256(data)
	if err != nil || !bytes.Equal(sum[:], digest) || json.Unmarshal(data, &o) != nil || !o.valid() {
		return ReadBack{}, ErrIntegrity
	}
	return o, nil
}

// Probe checks the actual volume under the service UID, including copy-up
// permissions on the first start of a Docker named volume.
func (s *Store) Probe() error {
	name := ".probe-" + rand.Text()
	file, err := s.files.root.OpenFile(name, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	return errors.Join(file.Close(), s.files.root.Remove(name))
}
