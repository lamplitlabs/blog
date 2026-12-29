#!/usr/bin/env python3
"""Search this blog's own history for the change that broke it, many times, with a flake added.

    python3 replay.py > ../data/flaky-bisect/replay.json      # 100 trials each, a few minutes
    END=9655064 python3 replay.py > ../data/flaky-bisect/replay-after-repair.json

The break is real: merge 4be20b1 (pull request #83) put two posts at one address.
The next merge repaired it, so the range ends at the broken one; END moves it to a
later, repaired merge, which breaks the assumption that the last commit is bad. The flake is not real: slug_rule.sh fails FLAKE percent of the time for no reason.
Works in a temporary clone.
"""
import collections
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
GOOD, BAD, END, TRIALS = "e340878", "4be20b1", os.environ.get("END", "4be20b1"), int(sys.argv[1]) if len(sys.argv) > 1 else 100
RULE = f"echo >> \"$RUNS\"; sh '{HERE}/slug_rule.sh'"
RETRY = f"for i in 1 2 3 4 5; do ({RULE}) && exit 0; done; exit 1"


def main():
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        repo, counter = tmp + "/repo", tmp + "/runs"
        root = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=HERE, text=True, capture_output=True, check=True).stdout.strip()
        subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", root, repo], check=True)

        def sh(*cmd, **env):
            return subprocess.run(cmd, cwd=repo, text=True, capture_output=True, env={**os.environ, "RUNS": counter, **env})

        commits = sh("git", "rev-list", "--first-parent", f"{GOOD}..{END}").stdout.split()
        want = sh("git", "rev-parse", BAD).stdout.strip()
        for flake in ("0", "20"):
            for name, script in (("git bisect run", RULE), ("git bisect run, 5 tries", RETRY), ("flakebisect.py", RULE)):
                answers, runs, t0 = collections.Counter(), [], time.time()
                for _ in range(TRIALS):
                    open(counter, "w").close()
                    if name == "flakebisect.py":
                        r = sh(sys.executable, HERE + "/flakebisect.py", "--no-checkout", "--json", GOOD, END, "--", "sh", "-c", script, FLAKE=flake)
                        got = json.loads(r.stdout)["commit"] if r.returncode == 0 else "not sure"
                    else:
                        sh("git", "bisect", "start", "--first-parent", "--no-checkout", END, GOOD)
                        sh("git", "bisect", "run", "sh", "-c", script, FLAKE=flake)
                        got = sh("git", "rev-parse", "refs/bisect/bad").stdout.strip()
                        sh("git", "bisect", "reset")
                    answers[got] += 1
                    runs.append(os.path.getsize(counter))
                out.append(dict(method=name, flake=int(flake), trials=TRIALS, commits=len(commits), right=answers[want],
                                different_answers=len(answers), mean_runs=round(sum(runs) / TRIALS, 1),
                                seconds=round(time.time() - t0, 1), answers={k[:7]: v for k, v in answers.most_common()},
                                positions={len(commits) - commits.index(k): v for k, v in answers.items() if k in commits}))
                print({k: v for k, v in out[-1].items() if k not in ("answers", "positions")}, file=sys.stderr, flush=True)
    json.dump(out, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
