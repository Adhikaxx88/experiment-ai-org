package providers

import (
	"encoding/json"
	"errors"
)

// ParseRegistry only accepts an explicit operator-pinned model alias catalog.
// Catalog entries are not a claim of entitlement; CLI/provider decides availability.
func ParseRegistry(raw string) (map[string]string, error) {
	var models map[string]string
	if len(raw) > 16384 || !strictJSON([]byte(raw)) || json.Unmarshal([]byte(raw), &models) != nil || len(models) == 0 || len(models) > 64 {
		return nil, errors.New("invalid operator model registry")
	}
	for alias, model := range models {
		if !identifier.MatchString(alias) || !identifier.MatchString(model) {
			return nil, errors.New("invalid operator model registry")
		}
	}
	return models, nil
}
