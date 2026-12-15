// Package api serves the score over HTTP behind a JWT check, with its
// settings read from YAML.
package api

import (
	"encoding/json"
	"net/http"
	"strings"

	"example.com/ledger/internal/core"
	"github.com/go-chi/chi/v5"
	"github.com/golang-jwt/jwt/v5"
	"gopkg.in/yaml.v3"
)

type Config struct {
	Secret string `yaml:"secret"`
}

func LoadConfig(b []byte) (Config, error) {
	var c Config
	err := yaml.Unmarshal(b, &c)
	return c, err
}

func Router(cfg Config, runs []core.Run) http.Handler {
	r := chi.NewRouter()
	r.Get("/score", func(w http.ResponseWriter, req *http.Request) {
		raw := strings.TrimPrefix(req.Header.Get("Authorization"), "Bearer ")
		_, err := jwt.Parse(raw, func(*jwt.Token) (any, error) { return []byte(cfg.Secret), nil }, jwt.WithValidMethods([]string{"HS256"}))
		if err != nil {
			http.Error(w, "unauthorized", http.StatusUnauthorized)
			return
		}
		json.NewEncoder(w).Encode(map[string]any{"rule_version": core.RuleVersion, "score": core.TokensPerDone(runs)})
	})
	return r
}
