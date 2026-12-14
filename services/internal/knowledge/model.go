// Package knowledge provides local, checksum-bound word vectors and governed retrieval.
package knowledge

import (
	"bufio"
	"compress/gzip"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"math"
	"os"
	"strconv"
	"strings"
	"unicode"
)

const Width = 50

type Model struct {
	fingerprint string
	words       map[string][Width]float32
}

func Load(path, want string) (*Model, error) {
	if len(want) != 64 {
		return nil, errors.New("expected model SHA-256")
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	hash := sha256.New()
	if _, err = io.Copy(hash, f); err != nil {
		return nil, err
	}
	if hex.EncodeToString(hash.Sum(nil)) != want {
		return nil, errors.New("local embedding model checksum mismatch")
	}
	if _, err = f.Seek(0, 0); err != nil {
		return nil, err
	}
	gz, err := gzip.NewReader(f)
	if err != nil {
		return nil, err
	}
	defer gz.Close()
	scan := bufio.NewScanner(gz)
	if !scan.Scan() {
		return nil, errors.New("missing vector header")
	}
	header := strings.Fields(scan.Text())
	if len(header) != 2 || header[1] != "50" {
		return nil, errors.New("expected word2vec text with width 50")
	}
	count, err := strconv.Atoi(header[0])
	if err != nil || count < 1 || count > 500000 {
		return nil, errors.New("invalid vocabulary size")
	}
	m := &Model{fingerprint: want, words: make(map[string][Width]float32, count)}
	for scan.Scan() {
		fields := strings.Fields(scan.Text())
		if len(fields) != Width+1 {
			return nil, errors.New("malformed vector")
		}
		var vec [Width]float32
		for i, x := range fields[1:] {
			v, e := strconv.ParseFloat(x, 32)
			if e != nil || math.IsNaN(v) || math.IsInf(v, 0) {
				return nil, errors.New("invalid vector component")
			}
			vec[i] = float32(v)
		}
		m.words[fields[0]] = vec
	}
	if err = scan.Err(); err != nil {
		return nil, err
	}
	if len(m.words) != count {
		return nil, errors.New("vocabulary count mismatch")
	}
	return m, nil
}

func (m *Model) Embed(input string) (string, error) {
	if m == nil {
		return "", errors.New("local embedding model unavailable")
	}
	var sums [Width]float64
	for _, word := range strings.FieldsFunc(strings.ToLower(input), func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsDigit(r) }) {
		if vec, ok := m.words[word]; ok {
			for i, v := range vec {
				sums[i] += float64(v)
			}
		}
	}
	var norm float64
	for _, v := range sums {
		norm += v * v
	}
	if norm == 0 {
		return "", errors.New("text has no local vocabulary coverage")
	}
	var out [Width]string
	for i, v := range sums {
		out[i] = strconv.FormatFloat(v/math.Sqrt(norm), 'g', 8, 64)
	}
	return "[" + strings.Join(out[:], ",") + "]", nil
}
