#!/usr/bin/env python3
"""Replay real edits onto files that changed after they were read.

Every two-parent merge in which both sides modified the same file is one case:

    base    the file at the merge base      what the agent read
    now     the file in the first parent    what is on disk when the agent writes
    wanted  the file in the second parent   what the agent meant to write
    merged  the file in the merge commit    what the project accepted

The change base -> wanted is written down in each edit format and applied to
`now`; merge_file calls safe_edit.merge(), the function the article publishes. The result is "same" (equal to merged, byte for byte), "differs" (the
tool reported success, but the file is not what was merged) or "refused".

    python3 replay.py --merges 3000 --out cases.tsv.gz cargo.git pytest.git ...

Needs only Python 3.9+ and git 2.44+ (for merge-file --diff-algorithm).
"""
import argparse
import gzip
import json
import os
import re
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

import safe_edit

HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.M)
METHODS = ["whole_file", "line_numbers", "search_min", "search_3", "git_apply", "merge_file"]
MAX_BYTES = 1_000_000


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, check=True).stdout


class Blobs:
    """One `git cat-file --batch` process, shared by all threads."""

    def __init__(self, repo):
        self.lock = threading.Lock()
        self.p = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def read(self, oid):
        with self.lock:
            self.p.stdin.write(oid.encode() + b"\n")
            self.p.stdin.flush()
            size = int(self.p.stdout.readline().split()[2])
            data = self.p.stdout.read(size)
            self.p.stdout.read(1)
            return data


def modified(repo, a, b):
    """path -> new blob for files that exist on both sides and changed."""
    out = git(repo, "diff-tree", "-r", "-z", "--no-renames", "--diff-filter=M", a, b).split(b"\0")
    found = {}
    for meta, path in zip(out[0::2], out[1::2]):
        mode_a, mode_b, old, new, _ = meta.decode().lstrip(":").split()
        if mode_a.startswith("100") and mode_b.startswith("100"):
            found[path] = (old, new)
    return found


def find_cases(repo, limit):
    merges = [l.split() for l in git(repo, "rev-list", "--parents", "--min-parents=2", "--max-parents=2",
                                     f"--max-count={limit}", "HEAD").decode().splitlines()]

    def one(row):
        merge, first, second = row
        bases = git(repo, "merge-base", "--all", first, second).split()
        if len(bases) != 1:
            return []
        base = bases[0].decode()
        a, b = modified(repo, base, first), modified(repo, base, second)
        out = []
        for path in sorted(set(a) & set(b)):
            if a[path][1] == b[path][1]:
                continue
            tree = git(repo, "ls-tree", "-z", merge, "--", path.decode("utf-8", "surrogateescape"))
            if not tree:
                continue
            out.append(dict(merge=merge, path=path.decode("utf-8", "replace"), base=a[path][0],
                            now=a[path][1], wanted=b[path][1], merged=tree.split()[2].decode()))
        return out

    def safe(row):
        try:
            return one(row)
        except subprocess.CalledProcessError:
            return []      # unrelated histories have no merge base

    with ThreadPoolExecutor(8) as pool:
        groups = list(pool.map(safe, merges))
    seen, cases = set(), []
    for group in groups:
        for c in group:
            key = (c["base"], c["now"], c["wanted"])
            if key not in seen:
                seen.add(key)
                cases.append(c)
    return len(merges), sum(1 for g in groups if g), cases


def hunks(base_file, wanted_file):
    """[(start, end, new_start, new_end)] as 0-based line ranges."""
    diff = subprocess.run(["git", "diff", "--no-index", "--no-ext-diff", "--no-color", "--text", "-U0",
                           base_file, wanted_file], capture_output=True).stdout
    out = []
    for m in HUNK.finditer(diff):
        a, n, b, k = int(m[1]), int(m[2] or 1), int(m[3]), int(m[4] or 1)
        a0, b0 = (a if n == 0 else a - 1), (b if k == 0 else b - 1)
        out.append((a0, a0 + n, b0, b0 + k))
    return out


def unique(text, search):
    """True when `search` occurs exactly once, overlapping matches included.

    bytes.count() skips overlapping matches, so it can call a repeated block unique.
    """
    first = text.find(search)
    return first >= 0 and text.find(search, first + 1) < 0


def by_line_number(now, wanted, hs):
    """Replace the line ranges the agent saw, last hunk first."""
    lines = now.splitlines(True)
    want = wanted.splitlines(True)
    for a0, a1, b0, b1 in reversed(hs):
        if a1 > len(lines):
            return None
        lines[a0:a1] = want[b0:b1]
    return b"".join(lines)


def search_blocks(base, wanted, hs, context):
    """SEARCH/REPLACE pairs, each matching exactly once when the agent writes it.

    `context` is the number of unchanged lines kept on both sides; it grows until
    the block is unique in the file as the agent sees it at that moment.
    """
    old, new = base.splitlines(True), wanted.splitlines(True)
    blocks = []
    for a0, a1, b0, b1 in hs:
        state = new[:b0] + old[a0:]           # earlier hunks are applied already
        text = b"".join(state)
        end = b0 + (a1 - a0)
        k = context if a1 > a0 else max(context, 1)
        while True:
            lo, hi = max(0, b0 - k), min(len(state), end + k)
            search = b"".join(state[lo:hi])
            if search and unique(text, search):
                break
            if lo == 0 and hi == len(state):
                return None
            k += 1
        blocks.append((search, b"".join(state[lo:b0] + new[b0:b1] + state[end:hi])))
    return blocks


def by_search(now, blocks):
    if blocks is None:
        return None
    for search, replace in blocks:
        if not unique(now, search):
            return None
        now = now.replace(search, replace, 1)
    return now


def replay(blobs, case):
    base, now, wanted, merged = (blobs.read(case[k]) for k in ("base", "now", "wanted", "merged"))
    if max(map(len, (base, now, wanted))) > MAX_BYTES or any(b"\0" in x for x in (base, now, wanted)):
        return None
    with tempfile.TemporaryDirectory() as d:
        for folder in ("a", "b", "base"):
            os.makedirs(f"{d}/{folder}")
        for name, data in (("a/f", base), ("b/f", wanted), ("base/f", base), ("f", now), ("now", now)):
            with open(f"{d}/{name}", "wb") as fh:
                fh.write(data)
        hs = hunks(f"{d}/a/f", f"{d}/b/f")
        results = {
            "whole_file": wanted,
            "line_numbers": by_line_number(now, wanted, hs),
            "search_min": by_search(now, search_blocks(base, wanted, hs, 0)),
            "search_3": by_search(now, search_blocks(base, wanted, hs, 3)),
        }
        patch = subprocess.run(["git", "diff", "--no-index", "--no-ext-diff", "--no-color", "--text",
                                "a/f", "b/f"], cwd=d, capture_output=True).stdout
        # Keep git away from any repository around the temporary folder.
        env = dict(os.environ, GIT_CEILING_DIRECTORIES=os.path.dirname(d))
        # The formats must reproduce the edit when nothing changed in between.
        clean = subprocess.run(["git", "apply", "-p2", "--whitespace=nowarn", "-"], cwd=f"{d}/base",
                               input=patch, capture_output=True, env=env)
        with open(f"{d}/base/f", "rb") as fh:
            assert clean.returncode == 0 and fh.read() == wanted, (case, clean.stderr)
        for check in (by_line_number(base, wanted, hs),
                      by_search(base, search_blocks(base, wanted, hs, 0)),
                      by_search(base, search_blocks(base, wanted, hs, 3))):
            assert check is None or check == wanted, case
        # The patch names a/a/f and b/b/f, so strip two levels to reach `f`.
        applied = subprocess.run(["git", "apply", "-p2", "--whitespace=nowarn", "-"], cwd=d, input=patch,
                                 capture_output=True, env=env)
        with open(f"{d}/f", "rb") as fh:
            results["git_apply"] = fh.read() if applied.returncode == 0 else None
        try:
            results["merge_file"] = safe_edit.merge(now, base, wanted)
        except safe_edit.Conflict as clash:
            if str(clash).startswith("error:"):
                raise
            results["merge_file"] = None
        moved = subprocess.run(["git", "diff", "--no-index", "--numstat", "--text", "a/f", "now"],
                               cwd=d, capture_output=True).stdout.split()
    added = [b"".join(wanted.splitlines(True)[b0:b1]) for _, _, b0, b1 in hs]
    added = [x for x in added if len(x.strip()) >= 20]

    def twice(result):
        """The edit's own new lines were in the file already, and now are there once more."""
        return any(x in now and result.count(x) > max(now.count(x), merged.count(x)) for x in added)

    return {
        "hunks": len(hs),
        "moved": int(moved[0]) + int(moved[1]),      # lines added + removed since the read
        "twice": [k for k, v in results.items() if v is not None and v != merged and twice(v)],
        **{k: "refused" if v is None else "same" if v == merged else "differs" for k, v in results.items()},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repos", nargs="+")
    ap.add_argument("--merges", type=int, default=3000)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    summary = {}
    with gzip.open(args.out, "wt") as out:
        out.write("\t".join(["repo", "merge", "path", "hunks", "moved", *METHODS, "twice"]) + "\n")
        for repo in args.repos:
            name = os.path.basename(repo.rstrip("/")).removesuffix(".git")
            merges, touched, cases = find_cases(repo, args.merges)
            blobs, rows = Blobs(repo), 0
            with ThreadPoolExecutor(8) as pool:
                for case, res in zip(cases, pool.map(lambda c: replay(blobs, c), cases)):
                    if res:
                        rows += 1
                        out.write("\t".join([name, case["merge"][:12], case["path"], str(res["hunks"]), str(res["moved"]),
                                             *(res[m] for m in METHODS), ",".join(res["twice"])]) + "\n")
            summary[name] = dict(head=git(repo, "rev-parse", "HEAD").decode().strip(),
                                 merges=merges, merges_with_shared_file=touched, cases=rows)
            print(name, summary[name], flush=True)
    with open(os.path.join(os.path.dirname(args.out), "repos.json"), "w") as fh:
        json.dump(summary, fh, indent=1)


if __name__ == "__main__":
    main()
