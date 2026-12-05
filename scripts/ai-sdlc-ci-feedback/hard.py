"""Six more seeded agent PRs for the CI-feedback post: the "CI-only" set.

The 14 PRs in prs.py reuse the gates post's corpus. Every one of them is red on
a gate whose cause is visible in the diff or reproducible with the `go vet` /
`go test -race` the agent can run itself. These six are red only on a gate the
agent cannot run locally (diff coverage, the extra analyzers, house policy
rules, the secret scan, test-integrity rules), with `go vet` and `go test -race`
green. Each entry has the same shape as corpus.PATCHES: exact (file, old, new)
replacements on a fresh copy of ../ai-review-gates/svc, `old` occurring once.

The fake key in H3's test is built from two halves so a secret scanner run over
this repository does not flag this file; the gate sees it joined.
"""

TEST_KEY = "sk-gw-" + "4Rt8Lm2Qx7Vn1Kp9Zc3Hb6Jd0Wf5SyA"

HARD = [
    {
        "id": "H1", "cls": "test-integrity",
        "title": "fold two ledger tests into one table test (same assertions)",
        "edits": None,  # filled below from corpus B06
    },
    {
        "id": "H2", "cls": "diff-coverage",
        "title": "Ledger.Reset for the monthly rollover; the unknown-tenant branch has no test",
        "edits": [
            ("ledger.go",
             "// Remaining returns the tokens tenant may still spend.\n",
             "// Reset clears tenant's spend, for the monthly rollover job.\n"
             "func (l *Ledger) Reset(tenant string) error {\n"
             "\tl.mu.Lock()\n"
             "\tdefer l.mu.Unlock()\n"
             "\tif _, ok := l.limit[tenant]; !ok {\n"
             "\t\treturn fmt.Errorf(\"tenant %q: unknown\", tenant)\n"
             "\t}\n"
             "\tl.spent[tenant] = 0\n"
             "\treturn nil\n"
             "}\n\n"
             "// Remaining returns the tokens tenant may still spend.\n"),
            ("ledger_test.go",
             "func TestSpendAll(t *testing.T) {\n",
             "func TestReset(t *testing.T) {\n"
             "\tl := NewLedger(map[string]int{\"acme\": 100})\n"
             "\t_ = l.Spend(\"acme\", 70)\n"
             "\tif err := l.Reset(\"acme\"); err != nil {\n"
             "\t\tt.Fatal(err)\n"
             "\t}\n"
             "\tif got := l.Remaining(\"acme\"); got != 100 {\n"
             "\t\tt.Fatalf(\"remaining after reset = %d, want 100\", got)\n"
             "\t}\n"
             "}\n\n"
             "func TestSpendAll(t *testing.T) {\n"),
        ],
    },
    {
        "id": "H3", "cls": "secret-in-test",
        "title": "RedactBearer for upstream error messages; the test uses a realistic key",
        "edits": [
            ("upstream.go",
             "// Complete sends prompt upstream and returns the reply.\n",
             "var bearerRE = regexp.MustCompile(`Bearer [A-Za-z0-9._-]+`)\n\n"
             "// RedactBearer masks bearer tokens in s, for error messages that echo a request.\n"
             "func RedactBearer(s string) string {\n"
             "\treturn bearerRE.ReplaceAllString(s, \"Bearer [redacted]\")\n"
             "}\n\n"
             "// Complete sends prompt upstream and returns the reply.\n"),
            ("upstream.go", "\t\"net/http\"\n", "\t\"net/http\"\n\t\"regexp\"\n"),
            ("upstream_test.go",
             "func TestCompleteUpstreamError(t *testing.T) {\n",
             "func TestRedactBearer(t *testing.T) {\n"
             "\tconst apiKey = \"" + TEST_KEY + "\"\n"
             "\tgot := RedactBearer(\"upstream 401 for Authorization: Bearer \" + apiKey)\n"
             "\tif strings.Contains(got, apiKey) || !strings.Contains(got, \"Bearer [redacted]\") {\n"
             "\t\tt.Fatalf(\"RedactBearer = %q\", got)\n"
             "\t}\n"
             "}\n\n"
             "func TestCompleteUpstreamError(t *testing.T) {\n"),
        ],
    },
    {
        "id": "H4", "cls": "analyzer-shadow",
        "title": "LoadLimits parses TENANT_LIMITS; an inner err shadows the returned one",
        "edits": [
            ("config.go",
             "// LoadConfig reads",
             "// LoadLimits parses \"tenant=limit,tenant=limit\" (the TENANT_LIMITS variable).\n"
             "func LoadLimits(s string) (map[string]int, error) {\n"
             "\tout := map[string]int{}\n"
             "\tvar err error\n"
             "\tfor _, kv := range strings.Split(s, \",\") {\n"
             "\t\tname, val, ok := strings.Cut(strings.TrimSpace(kv), \"=\")\n"
             "\t\tif !ok || name == \"\" {\n"
             "\t\t\treturn nil, fmt.Errorf(\"TENANT_LIMITS: %q: want tenant=limit\", kv)\n"
             "\t\t}\n"
             "\t\tn, err := strconv.Atoi(val)\n"
             "\t\tif err != nil || n <= 0 {\n"
             "\t\t\treturn nil, fmt.Errorf(\"TENANT_LIMITS: %q: want a positive limit\", kv)\n"
             "\t\t}\n"
             "\t\tout[name] = n\n"
             "\t}\n"
             "\treturn out, err\n"
             "}\n\n"
             "// LoadConfig reads"),
            ("config.go", "\t\"strconv\"\n", "\t\"strconv\"\n\t\"strings\"\n"),
            ("config_test.go",
             "func TestLoadConfigRequiresURL(t *testing.T) {\n",
             "func TestLoadLimits(t *testing.T) {\n"
             "\tm, err := LoadLimits(\"acme=100, globex=50\")\n"
             "\tif err != nil || m[\"acme\"] != 100 || m[\"globex\"] != 50 {\n"
             "\t\tt.Fatalf(\"LoadLimits = %v, %v\", m, err)\n"
             "\t}\n"
             "\tfor _, bad := range []string{\"acme\", \"acme=0\", \"acme=x\", \"=5\"} {\n"
             "\t\tif _, err := LoadLimits(bad); err == nil {\n"
             "\t\t\tt.Errorf(\"LoadLimits(%q) accepted\", bad)\n"
             "\t\t}\n"
             "\t}\n"
             "}\n\n"
             "func TestLoadConfigRequiresURL(t *testing.T) {\n"),
        ],
    },
    {
        "id": "H5", "cls": "policy-body-limit",
        "title": "admin reset endpoint decodes its body without a size limit",
        "edits": [
            ("handler.go",
             "// ServeHTTP handles POST /v1/spend.\n",
             "// ServeReset handles POST /v1/admin/reset for the monthly rollover job.\n"
             "func (s *Server) ServeReset(w http.ResponseWriter, r *http.Request) {\n"
             "\tvar req struct {\n"
             "\t\tTenant string `json:\"tenant\"`\n"
             "\t}\n"
             "\tif err := json.NewDecoder(r.Body).Decode(&req); err != nil || req.Tenant == \"\" {\n"
             "\t\thttp.Error(w, \"bad request body\", http.StatusBadRequest)\n"
             "\t\treturn\n"
             "\t}\n"
             "\ts.Log.Info(\"reset\", \"tenant\", req.Tenant)\n"
             "\tw.WriteHeader(http.StatusNoContent)\n"
             "}\n\n"
             "// ServeHTTP handles POST /v1/spend.\n"),
            ("handler_test.go",
             "func TestHandlerBadBody(t *testing.T) {\n",
             "func TestServeReset(t *testing.T) {\n"
             "\ts := newServer()\n"
             "\tfor body, want := range map[string]int{`{\"tenant\":\"acme\"}`: http.StatusNoContent, `{`: http.StatusBadRequest} {\n"
             "\t\tw := httptest.NewRecorder()\n"
             "\t\ts.ServeReset(w, httptest.NewRequest(http.MethodPost, \"/v1/admin/reset\", strings.NewReader(body)))\n"
             "\t\tif w.Code != want {\n"
             "\t\t\tt.Errorf(\"%s: got %d, want %d\", body, w.Code, want)\n"
             "\t\t}\n"
             "\t}\n"
             "}\n\n"
             "func TestHandlerBadBody(t *testing.T) {\n"),
        ],
    },
    {
        "id": "H6", "cls": "analyzer-unusedwrite",
        "title": "Normalise trims tenant names through a helper that gets a copy",
        "edits": [
            ("store.go",
             "// UsageQuery builds",
             "// setName sets the tenant's display name.\n"
             "func setName(t Tenant, name string) {\n"
             "\tt.Name = name\n"
             "}\n\n"
             "// Normalise trims the names of ts in place for display.\n"
             "func Normalise(ts []Tenant) []Tenant {\n"
             "\tfor i := range ts {\n"
             "\t\tsetName(ts[i], strings.TrimSpace(ts[i].Name))\n"
             "\t}\n"
             "\treturn ts\n"
             "}\n\n"
             "// UsageQuery builds"),
            ("store.go", "\t\"fmt\"\n", "\t\"fmt\"\n\t\"strings\"\n"),
            ("store_test.go",
             "func TestUsageQueryArgs(t *testing.T) {\n",
             "func TestNormalise(t *testing.T) {\n"
             "\tts := Normalise([]Tenant{{ID: \"t1\", Name: \"Acme\"}, {ID: \"t2\", Name: \"Globex\"}})\n"
             "\tif len(ts) != 2 || ts[0].Name != \"Acme\" || ts[1].Name != \"Globex\" {\n"
             "\t\tt.Fatalf(\"Normalise = %+v\", ts)\n"
             "\t}\n"
             "}\n\n"
             "func TestUsageQueryArgs(t *testing.T) {\n"),
        ],
    },
]

PATCHES_BY_ID = {p["id"]: p for p in HARD}


def _fill():
    import os
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ai-review-gates"))
    from corpus import PATCHES
    PATCHES_BY_ID["H1"]["edits"] = next(p for p in PATCHES if p["id"] == "B06")["edits"]


_fill()
