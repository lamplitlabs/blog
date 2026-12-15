//! ledger-core: parse and score the run lines an agent fleet writes.
//!
//! The crate exists to be built: it is the "project" in the build-cache
//! measurements of the post, sized like a small real service (three crates,
//! ten direct dependencies, ~120 crates in the graph).
use chrono::{DateTime, Utc};
use regex::Regex;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::sync::OnceLock;
use thiserror::Error;

/// The version of the scoring rule below.
pub const RULE_VERSION: u32 = 1;

/// Which clone wrote this code. measure.py sets it per clone and reads it
/// back from the built program: a different tag means a stale build.
pub const CLONE_TAG: &str = "base";

#[derive(Debug, Error)]
pub enum ParseError {
    #[error("line {0}: does not match `<ts> <agent> <outcome> <tokens>`")]
    Shape(usize),
    #[error("line {0}: bad timestamp: {1}")]
    Time(usize, chrono::ParseError),
    #[error("line {0}: bad token count")]
    Tokens(usize),
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub enum Outcome {
    Done,
    Failed,
    Blocked,
    NothingToDo,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Run {
    pub id: uuid::Uuid,
    pub at: DateTime<Utc>,
    pub agent: String,
    pub outcome: Outcome,
    pub tokens: u64,
    pub digest: String,
}

fn line_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| {
        Regex::new(r"^(\S+)\s+([a-z]+-\d+)\s+(done|failed|blocked|nothing-to-do)\s+(\d+)$").unwrap()
    })
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

pub fn parse(text: &str) -> Result<Vec<Run>, ParseError> {
    let mut out = Vec::new();
    for (i, raw) in text.lines().enumerate() {
        let line = raw.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let c = line_re().captures(line).ok_or(ParseError::Shape(i + 1))?;
        let at = DateTime::parse_from_rfc3339(&c[1])
            .map_err(|e| ParseError::Time(i + 1, e))?
            .with_timezone(&Utc);
        let outcome = match &c[3] {
            "done" => Outcome::Done,
            "failed" => Outcome::Failed,
            "blocked" => Outcome::Blocked,
            _ => Outcome::NothingToDo,
        };
        let tokens = c[4].parse().map_err(|_| ParseError::Tokens(i + 1))?;
        let digest = hex(&Sha256::digest(line.as_bytes()));
        out.push(Run {
            id: uuid::Uuid::new_v4(),
            at,
            agent: c[2].to_string(),
            outcome,
            tokens,
            digest,
        });
    }
    Ok(out)
}

/// Tokens per landed change: every run's tokens over the runs that landed.
pub fn tokens_per_done(runs: &[Run]) -> f64 {
    let done = runs
        .iter()
        .filter(|r| r.outcome == Outcome::Done)
        .count()
        .max(1) as f64;
    let spent: u64 = runs.iter().map(|r| r.tokens).sum();
    spent as f64 / done
}

#[cfg(test)]
mod tests {
    use super::*;

    const SAMPLE: &str = "2026-12-01T10:00:00Z granite-1 done 1000\n\
                          2026-12-01T10:05:00Z willow-2 nothing-to-do 500\n\
                          2026-12-01T10:09:00Z fjord-3 failed 250\n";

    #[test]
    fn parses_three_runs() {
        let runs = parse(SAMPLE).unwrap();
        assert_eq!(runs.len(), 3);
        assert_eq!(runs[1].outcome, Outcome::NothingToDo);
        assert_eq!(runs[0].digest.len(), 64);
    }

    #[test]
    fn rejects_a_bad_line() {
        assert!(matches!(parse("nope"), Err(ParseError::Shape(1))));
    }

    #[test]
    fn scores_per_done() {
        let runs = parse(SAMPLE).unwrap();
        let want = 1750.0;
        assert_eq!(tokens_per_done(&runs), want);
    }
}
