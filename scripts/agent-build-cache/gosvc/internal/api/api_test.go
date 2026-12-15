package api

import (
	"net/http"
	"net/http/httptest"
	"testing"

	"example.com/ledger/internal/core"
	"github.com/golang-jwt/jwt/v5"
)

func TestScoreNeedsToken(t *testing.T) {
	cfg, err := LoadConfig([]byte("secret: test-only\n"))
	if err != nil {
		t.Fatal(err)
	}
	runs, _ := core.Parse("2026-12-01T10:00:00Z granite-1 done 1000\n")
	h := Router(cfg, runs)

	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest("GET", "/score", nil))
	if rec.Code != http.StatusUnauthorized {
		t.Fatalf("no token: got %d", rec.Code)
	}

	tok, _ := jwt.NewWithClaims(jwt.SigningMethodHS256, jwt.MapClaims{"sub": "granite-1"}).SignedString([]byte(cfg.Secret))
	req := httptest.NewRequest("GET", "/score", nil)
	req.Header.Set("Authorization", "Bearer "+tok)
	rec = httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("with token: got %d", rec.Code)
	}
}
