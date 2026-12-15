// Package core parses and scores the run lines an agent fleet writes. It is
// the Go half of the "project" in the build-cache measurements of the post:
// a small service with a router, JWT checks, YAML config and a pure-Go
// SQLite driver, so a cold build compiles a realistic dependency graph.
package core

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/google/uuid"
)

// RuleVersion is the version of the scoring rule below.
const RuleVersion = 1

// CloneTag says which clone wrote this code. measure.py sets it per clone and
// reads it back from the built program: a different tag means a stale build.
const CloneTag = "base"

type Outcome string

const (
	Done        Outcome = "done"
	Failed      Outcome = "failed"
	Blocked     Outcome = "blocked"
	NothingToDo Outcome = "nothing-to-do"
)

type Run struct {
	ID      uuid.UUID `json:"id"`
	At      time.Time `json:"at"`
	Agent   string    `json:"agent"`
	Outcome Outcome   `json:"outcome"`
	Tokens  int64     `json:"tokens"`
	Digest  string    `json:"digest"`
}

var lineRE = regexp.MustCompile(`^(\S+)\s+([a-z]+-\d+)\s+(done|failed|blocked|nothing-to-do)\s+(\d+)$`)

var ErrShape = errors.New("line does not match `<ts> <agent> <outcome> <tokens>`")

func Parse(text string) ([]Run, error) {
	var out []Run
	for i, raw := range strings.Split(text, "\n") {
		line := strings.TrimSpace(raw)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		m := lineRE.FindStringSubmatch(line)
		if m == nil {
			return nil, fmt.Errorf("line %d: %w", i+1, ErrShape)
		}
		at, err := time.Parse(time.RFC3339, m[1])
		if err != nil {
			return nil, fmt.Errorf("line %d: %w", i+1, err)
		}
		tok, err := strconv.ParseInt(m[4], 10, 64)
		if err != nil {
			return nil, fmt.Errorf("line %d: %w", i+1, err)
		}
		sum := sha256.Sum256([]byte(line))
		out = append(out, Run{ID: uuid.New(), At: at, Agent: m[2], Outcome: Outcome(m[3]), Tokens: tok, Digest: hex.EncodeToString(sum[:])})
	}
	return out, nil
}

// TokensPerDone is tokens per landed change: every run's tokens over the
// runs that landed.
func TokensPerDone(runs []Run) float64 {
	done, spent := 0, int64(0)
	for _, r := range runs {
		if r.Outcome == Done {
			done++
		}
		spent += r.Tokens
	}
	if done == 0 {
		done = 1
	}
	return float64(spent) / float64(done)
}
