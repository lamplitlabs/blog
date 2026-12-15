// Package store keeps parsed runs in SQLite through modernc.org/sqlite, a
// pure-Go driver whose transpiled libc makes up most of a cold build.
package store

import (
	"database/sql"

	"example.com/ledger/internal/core"
	_ "modernc.org/sqlite"
)

type Store struct{ db *sql.DB }

func Open() (*Store, error) {
	db, err := sql.Open("sqlite", ":memory:")
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)
	if _, err := db.Exec(`CREATE TABLE runs (id TEXT PRIMARY KEY, at TEXT, agent TEXT, outcome TEXT, tokens INTEGER, digest TEXT)`); err != nil {
		return nil, err
	}
	return &Store{db: db}, nil
}

func (s *Store) Insert(runs []core.Run) error {
	tx, err := s.db.Begin()
	if err != nil {
		return err
	}
	for _, r := range runs {
		if _, err := tx.Exec(`INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?)`, r.ID.String(), r.At.Format("2006-01-02T15:04:05Z07:00"), r.Agent, string(r.Outcome), r.Tokens, r.Digest); err != nil {
			tx.Rollback()
			return err
		}
	}
	return tx.Commit()
}

func (s *Store) TokensByOutcome(o core.Outcome) (int64, error) {
	var n int64
	err := s.db.QueryRow(`SELECT COALESCE(SUM(tokens), 0) FROM runs WHERE outcome = ?`, string(o)).Scan(&n)
	return n, err
}
