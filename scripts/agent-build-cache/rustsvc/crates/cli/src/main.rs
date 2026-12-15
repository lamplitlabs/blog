//! ledger-cli: read run lines from a file (or a built-in sample), store them
//! and print one JSON line. measure.py reads `clone_tag` from
//! that line to tell which clone's code a build really holds.
use anyhow::Result;
use ledger_core::{parse, tokens_per_done, Outcome, CLONE_TAG, RULE_VERSION};
use ledger_store::Store;

const SAMPLE: &str = "2026-12-01T10:00:00Z granite-1 done 1000\n\
                      2026-12-01T10:05:00Z willow-2 nothing-to-do 500\n\
                      2026-12-01T10:09:00Z fjord-3 failed 250\n";

#[tokio::main(flavor = "multi_thread", worker_threads = 2)]
async fn main() -> Result<()> {
    let text = match std::env::args().nth(1) {
        Some(path) => tokio::task::spawn_blocking(move || std::fs::read_to_string(path)).await??,
        None => SAMPLE.to_string(),
    };
    let runs = parse(&text)?;
    let mut store = Store::in_memory()?;
    store.insert(&runs)?;
    let out = serde_json::json!({
        "rule_version": RULE_VERSION,
        "clone_tag": CLONE_TAG,
        "runs": runs.len(),
        "score": tokens_per_done(&runs),
        "done_tokens": store.tokens_by_outcome(&Outcome::Done)?,
    });
    println!("{out}");
    Ok(())
}
