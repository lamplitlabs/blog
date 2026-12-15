//! ledger-store: keep parsed runs in SQLite (bundled, so the C build of
//! libsqlite3 is part of every cold build, as in many real services).
use anyhow::Result;
use ledger_core::{Outcome, Run};
use rusqlite::{params, Connection};

pub struct Store {
    conn: Connection,
}

impl Store {
    pub fn in_memory() -> Result<Self> {
        let conn = Connection::open_in_memory()?;
        conn.execute_batch(
            "CREATE TABLE runs (id TEXT PRIMARY KEY, at TEXT, agent TEXT, outcome TEXT, tokens INTEGER, digest TEXT);",
        )?;
        Ok(Self { conn })
    }

    pub fn insert(&mut self, runs: &[Run]) -> Result<usize> {
        let tx = self.conn.transaction()?;
        for r in runs {
            tx.execute(
                "INSERT INTO runs VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
                params![
                    r.id.to_string(),
                    r.at.to_rfc3339(),
                    r.agent,
                    serde_json::to_string(&r.outcome)?,
                    r.tokens as i64,
                    r.digest
                ],
            )?;
        }
        tx.commit()?;
        Ok(runs.len())
    }

    pub fn tokens_by_outcome(&self, outcome: &Outcome) -> Result<i64> {
        let key = serde_json::to_string(outcome)?;
        let n = self.conn.query_row(
            "SELECT COALESCE(SUM(tokens), 0) FROM runs WHERE outcome = ?1",
            params![key],
            |row| row.get(0),
        )?;
        Ok(n)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trip() {
        let runs = ledger_core::parse("2026-12-01T10:00:00Z granite-1 done 1000\n").unwrap();
        let mut s = Store::in_memory().unwrap();
        assert_eq!(s.insert(&runs).unwrap(), 1);
        assert_eq!(s.tokens_by_outcome(&Outcome::Done).unwrap(), 1000);
    }
}
