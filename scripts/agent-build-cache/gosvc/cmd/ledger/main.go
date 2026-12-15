// Command ledger reads run lines from a file (or a built-in sample), stores
// them and prints one JSON line. measure.py reads clone_tag
// from it to tell which clone's code a build really holds.
package main

import (
	"encoding/json"
	"fmt"
	"os"

	"example.com/ledger/internal/core"
	"example.com/ledger/internal/store"
)

const sample = "2026-12-01T10:00:00Z granite-1 done 1000\n" +
	"2026-12-01T10:05:00Z willow-2 nothing-to-do 500\n" +
	"2026-12-01T10:09:00Z fjord-3 failed 250\n"

func main() {
	text := sample
	if len(os.Args) > 1 {
		b, err := os.ReadFile(os.Args[1])
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		text = string(b)
	}
	runs, err := core.Parse(text)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	s, err := store.Open()
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if err := s.Insert(runs); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	done, _ := s.TokensByOutcome(core.Done)
	json.NewEncoder(os.Stdout).Encode(map[string]any{"rule_version": core.RuleVersion, "clone_tag": core.CloneTag, "runs": len(runs), "score": core.TokensPerDone(runs), "done_tokens": done})
}
