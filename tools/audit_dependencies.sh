#!/bin/sh
# Dependency audit: asks osv.dev about every version locked or pinned in the tree
# (Gemfile.lock, Cargo.lock, go.mod, and the jsDelivr URLs the site loads).
# Exits 1 when an advisory has a fixed version, or when a page loads a jsDelivr
# npm script without an exact version; 2 when the audit could not run.
# Advisories with no fix are printed as notes. A Cargo.toml without a committed
# Cargo.lock is not covered. Needs python3 and network; no token.
exec python3 - "$(dirname "$0")/.." <<'PY'
import json, os, re, subprocess, sys, urllib.request

os.chdir(sys.argv[1])


def api(path, body=None):
    data = json.dumps(body).encode() if body else None
    with urllib.request.urlopen("https://api.osv.dev/v1/" + path, data, timeout=60) as r:
        return json.load(r)


def main():
    pins, unpinned = set(), []
    for f in subprocess.check_output(["git", "ls-files"], text=True).splitlines():
        name = os.path.basename(f)
        site = f.startswith(("_includes/", "_layouts/", "_data/"))
        if not (name in ("Gemfile.lock", "Cargo.lock", "go.mod") or site):
            continue
        text = open(f, encoding="utf-8").read()
        if name == "Gemfile.lock":
            found = [("RubyGems",) + m for m in re.findall(r"^    (\S+) \((\d[\w.]*)", text, re.M)]
        elif name == "Cargo.lock":
            found = [("crates.io",) + m for m in re.findall(r'name = "(.+)"\nversion = "(.+)"', text)]
        elif name == "go.mod":
            found = [("Go",) + m for m in re.findall(r"^(?:require\s+|\t)(\S+\.\S+/\S+) v(\S+)", text, re.M)]
        else:
            found = []
            for pkg, ver in re.findall(r"cdn\.jsdelivr\.net/npm/((?:@[\w.-]+/)?[\w.-]+)(@[^/\"'\s]+)?(?=/)", text):
                if re.fullmatch(r"@\d+\.\d+\.\d+", ver):
                    found.append(("npm", pkg, ver[1:]))
                else:
                    unpinned.append(f"{f}: {pkg}{ver} is not pinned to an exact version")
        pins.update((e, n, v, f) for e, n, v in found)

    pins = sorted(pins)
    if not pins:
        raise RuntimeError("no dependencies found")
    queries = [{"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v, _ in pins]
    results = api("querybatch", {"queries": queries})["results"]

    failed, advisories = list(unpinned), {}
    for (eco, pkg, ver, f), result in zip(pins, results):
        for hit in result.get("vulns", []):
            ident = hit["id"]
            adv = advisories.setdefault(ident, api("vulns/" + ident))
            fixes = sorted({
                ev["fixed"]
                for a in adv.get("affected", []) if a["package"]["name"] == pkg
                for r in a.get("ranges", []) for ev in r["events"] if "fixed" in ev
            })
            severity = adv.get("database_specific", {}).get("severity", "unrated")
            line = f"{f}: {pkg} {ver} {ident} ({severity})"
            if fixes:
                failed.append(f"{line} fixed in {', '.join(fixes)}")
            else:
                print(f"note: {line} no fix: {adv.get('summary', '')}")

    for line in failed:
        print("FAIL: " + line)
    print(f"{len(pins)} pinned dependencies checked, {len(failed)} to fix")
    return 1 if failed else 0


try:
    sys.exit(main())
except Exception as err:
    print(f"audit could not run: {err}", file=sys.stderr)
    sys.exit(2)
PY
