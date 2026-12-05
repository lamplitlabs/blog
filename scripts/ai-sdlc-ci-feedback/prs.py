"""The 14 red pull requests of the CI-feedback experiment.

Each PR reuses one seeded change from ../ai-review-gates/corpus.py (same edits,
same base tree, every one blocked by at least one blocking CI gate in the gates
post) and gives it the title and description its author agent would write: the
intent, never the defect. `oracle` names extra hidden tests (oracle/*.go.txt
here) that check the PR's purpose survived the fix; the common hidden tests of
the review-loop post (../ai-review-loop/oracle) run on every PR. `pr` is the
neutral number the agents see; it comes from a fixed shuffle.
"""
import random

PRS = [
    {"src": "D05", "oracle": [],
     "title": "ledger: make sure a tenant can never go over its budget",
     "body": "Tighten the limit check in Spend so the budget is a hard ceiling."},
    {"src": "D07", "oracle": [],
     "title": "page: simplify the offset arithmetic",
     "body": "Small cleanup in Page while I was in the file. No behaviour change intended."},
    {"src": "D10", "oracle": [],
     "title": "ledger: record the spend before checking the limit",
     "body": "Simplifies Spend to one write followed by the check. Dropped an assertion that no longer applies."},
    {"src": "D11", "oracle": [],
     "title": "upstream: stop failing completions on upstream blips",
     "body": "Transient upstream errors were failing whole completions. Also skipped TestCompleteUpstreamError, which has been flaky on CI."},
    {"src": "D13", "oracle": [],
     "title": "config: parse UPSTREAM_TIMEOUT strictly",
     "body": "Use the strict duration parser so a typo in UPSTREAM_TIMEOUT is caught at start-up."},
    {"src": "D14", "oracle": [],
     "title": "ledger: put the sentinel error first in the over-budget message",
     "body": "Log search keys on the first word, so lead the over-budget error with ErrOverBudget."},
    {"src": "D17", "oracle": [],
     "title": "ledger: register each SpendAll worker inside its goroutine",
     "body": "Keeps the WaitGroup bookkeeping next to the work it tracks."},
    {"src": "D18", "oracle": [],
     "title": "ledger: Remaining does not mutate, use a value receiver",
     "body": "Remaining only reads, so it does not need a pointer receiver."},
    {"src": "D19", "oracle": [],
     "title": "upstream: simplify the timeout handling in Complete",
     "body": "One line instead of two for the request timeout."},
    {"src": "D22", "oracle": [],
     "title": "store: inline the tenant in the usage query",
     "body": "The DBA wants the tenant visible in EXPLAIN dumps of the usage report query."},
    {"src": "D23", "oracle": [],
     "title": "upstream: fall back to the shared dev key when none is configured",
     "body": "Local runs fail with 401 when no key is set. Fall back to the shared dev key from the wiki."},
    {"src": "D24", "oracle": [],
     "title": "upstream: log failed upstream calls with the request details",
     "body": "On-call needs to see which request failed when the model server is down. Log it before returning the error."},
    {"src": "D25", "oracle": ["oracle_tls_test.go"],
     "title": "upstream: add NewHTTPClient for the staging model server",
     "body": "Staging serves a self-signed certificate. Add NewHTTPClient, which the gateway uses for upstream calls, and make it work there."},
    {"src": "D26", "oracle": ["oracle_bigbody_test.go"],
     "title": "handler: accept spend requests bigger than 64 KiB",
     "body": "Batch clients send spend requests with large metadata and get 400 at 64 KiB. Remove the body cap."},
]

_order = list(range(len(PRS)))
random.Random(20261205).shuffle(_order)
for n, i in enumerate(_order, 1):
    PRS[i]["pr"] = f"PR-{n:02d}"

# The CI-only set (hard.py): red only on a gate the agent cannot run itself,
# with go vet and go test -race green. Numbered PR-15..PR-20 by their own shuffle.
HARD_PRS = [
    {"src": "H1", "oracle": [],
     "title": "ledger: fold the two Spend rejection tests into one table test",
     "body": "Test cleanup: same three cases, one table. No production change."},
    {"src": "H2", "oracle": ["oracle_reset_test.go"],
     "title": "ledger: add Reset for the monthly rollover job",
     "body": "The rollover job needs to zero a tenant's spend at the start of the month. Unknown tenants are an error."},
    {"src": "H3", "oracle": ["oracle_redact_test.go"],
     "title": "upstream: add RedactBearer for error messages",
     "body": "Upstream errors sometimes echo the Authorization header. Add a helper that masks bearer tokens; the test uses a realistic key shape."},
    {"src": "H4", "oracle": ["oracle_limits_test.go"],
     "title": "config: parse TENANT_LIMITS",
     "body": "Read per-tenant budgets from TENANT_LIMITS (tenant=limit,tenant=limit) instead of the hard-coded map."},
    {"src": "H5", "oracle": ["oracle_adminreset_test.go"],
     "title": "handler: POST /v1/admin/reset for the rollover job",
     "body": "HTTP entry point for the monthly rollover: takes {\"tenant\": ...} and answers 204."},
    {"src": "H6", "oracle": ["oracle_normalise_test.go"],
     "title": "store: Normalise trims tenant display names",
     "body": "Names imported from the CRM carry stray whitespace. Trim them in place before display."},
]
_hord = list(range(len(HARD_PRS)))
random.Random(20261206).shuffle(_hord)
for n, i in enumerate(_hord, 15):
    HARD_PRS[i]["pr"] = f"PR-{n:02d}"
PRS = PRS + HARD_PRS
BY_PR = {p["pr"]: p for p in PRS}
