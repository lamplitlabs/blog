#!/usr/bin/env python3
"""Add a "repeats" section to scripts/data/ai-sdlc-temperature-zero.json from extra full runs of
measure.py, so the post can say which results hold across runs and which move.

    python3 scripts/ai-sdlc-temperature-zero/measure.py --models .tmp --out .tmp/t0-rep2.json
    python3 scripts/ai-sdlc-temperature-zero/measure.py --models .tmp --out .tmp/t0-rep3.json
    python3 scripts/ai-sdlc-temperature-zero/repeats.py .tmp/t0-rep2.json .tmp/t0-rep3.json
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "ai-sdlc-temperature-zero.json")


def texts(cfg):
    return [r["text"] for r in cfg["rows"]]


def main(paths):
    main_run = json.load(open(DATA))
    runs = [main_run] + [json.load(open(p)) for p in paths]
    rep = {"runs": len(runs), "configs": []}
    for i, c in enumerate(main_run["configs"]):
        per_run = [r["configs"][i] for r in runs]
        assert all(p["name"] == c["name"] for p in per_run)
        entry = {
            "name": c["name"],
            "identical_per_run": [p["identical"] for p in per_run],
            "property_pass_per_run": [p["property_pass"] for p in per_run],
            "same_output_every_run": all(texts(p) == texts(c) for p in per_run),
        }
        if "concurrent_round_diffs" in c:
            entry["concurrent_round_diffs_per_run"] = [p["concurrent_round_diffs"] for p in per_run]
            entry["prompts_that_moved"] = sorted({r["id"] for p in per_run for r in p["rows"] if not r["exact"]})
        rep["configs"].append(entry)
    main_run["repeats"] = rep
    with open(DATA, "w") as f:
        json.dump(main_run, f, indent=1)
    for e in rep["configs"]:
        print(f"{e['name']:<10} identical {e['identical_per_run']}  property {e['property_pass_per_run']}  "
              f"same every run: {e['same_output_every_run']}"
              + (f"  rounds {e['concurrent_round_diffs_per_run']} moved {e['prompts_that_moved']}"
                 if "prompts_that_moved" in e else ""))


if __name__ == "__main__":
    main(sys.argv[1:])
