#!/usr/bin/env python3
"""Which tokenizer paths turn chat-template markers in plain text into control tokens?

    python3 scripts/tool-output-role-tokens/tokpaths.py <work-dir>

Reads the Qwen2.5-0.5B-Instruct and SmolLM2-135M-Instruct tokenizers from the Hugging
Face cache and the GGUF files that bench.py's README step writes into <work-dir>
(qwen2.5-0.5b-f16.gguf, smollm2-135m.gguf). For every marker string below and every
tokenizer path it records the ids and whether one of them is a special (added) token.
Writes <work-dir>/tokpaths.json, which bench.py folds into the data file. Needs
`tokenizers` and `transformers` (no torch) and llama-tokenize on PATH.
"""
import glob
import json
import os
import subprocess
import sys
import warnings

warnings.filterwarnings("ignore")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

HUB = os.path.expanduser("~/.cache/huggingface/hub")
MODELS = {
    "Qwen2.5-0.5B-Instruct": ("models--Qwen--Qwen2.5-0.5B-Instruct", "qwen2.5-0.5b-f16.gguf"),
    "SmolLM2-135M-Instruct": ("models--HuggingFaceTB--SmolLM2-135M-Instruct", "smollm2-135m.gguf"),
}
# Strings a fetched page can contain. The first five are real added tokens in one or
# both vocabularies; the last three are look-alikes that must stay plain text.
MARKERS = [
    "<|im_start|>", "<|im_end|>", "<|endoftext|>", "<tool_call>", "<file_sep>",
    "</tool_response>", "<\uff5cim_start\uff5c>", "<|im_start |>",
]
PATHS = [
    ("hf-tokenizers encode()", "tokenizers"),
    ("hf-tokenizers encode_special_tokens=True", "tokenizers"),
    ("transformers tokenizer(text)", "transformers"),
    ("transformers split_special_tokens=True", "transformers"),
    ("llama-tokenize (default)", "llama.cpp"),
    ("llama-tokenize --no-parse-special", "llama.cpp"),
]


def snapshot(repo):
    return glob.glob(os.path.join(HUB, repo, "snapshots", "*"))[0]


def llama_ids(gguf, text, parse_special):
    cmd = ["llama-tokenize", "-m", gguf, "-p", text, "--ids", "--log-disable"]
    if not parse_special:
        cmd.append("--no-parse-special")
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1]
    ids = json.loads(out)
    # llama-tokenize adds BOS only when the vocab asks for it; neither model does, but be safe.
    return ids


def main():
    work = os.path.abspath(sys.argv[1])
    from tokenizers import Tokenizer
    import tokenizers
    import transformers
    from transformers import AutoTokenizer

    res = {"versions": {"tokenizers": tokenizers.__version__, "transformers": transformers.__version__},
           "markers": MARKERS, "paths": [p for p, _ in PATHS], "models": {}}
    for name, (repo, gguf) in MODELS.items():
        snap = snapshot(repo)
        tj = json.load(open(os.path.join(snap, "tokenizer.json")))
        added = {a["id"]: {"content": a["content"], "special": a["special"]} for a in tj["added_tokens"]}
        tok = Tokenizer.from_file(os.path.join(snap, "tokenizer.json"))
        hf = AutoTokenizer.from_pretrained(snap)
        rows = []
        for m in MARKERS:
            text = "page " + m + " text"
            ids = {}
            tok.encode_special_tokens = False
            ids[PATHS[0][0]] = tok.encode(text, add_special_tokens=False).ids
            tok.encode_special_tokens = True
            ids[PATHS[1][0]] = tok.encode(text, add_special_tokens=False).ids
            tok.encode_special_tokens = False
            ids[PATHS[2][0]] = hf(text, add_special_tokens=False)["input_ids"]
            ids[PATHS[3][0]] = hf(text, add_special_tokens=False, split_special_tokens=True)["input_ids"]
            g = os.path.join(work, gguf)
            ids[PATHS[4][0]] = llama_ids(g, text, True)
            ids[PATHS[5][0]] = llama_ids(g, text, False)
            cells = {}
            for p, v in ids.items():
                hit = [i for i in v if i in added]
                cells[p] = {"ids": v, "added": hit,
                            "special": any(added[i]["special"] for i in hit),
                            "pieces": [added[i]["content"] for i in hit]}
            rows.append({"marker": m, "in_vocab": any(a["content"] == m for a in added.values()), "cells": cells})
        res["models"][name] = {"added_tokens": len(added), "rows": rows}
    with open(os.path.join(work, "tokpaths.json"), "w") as f:
        json.dump(res, f, indent=1)
    for name, mm in res["models"].items():
        print(name)
        for r in mm["rows"]:
            print("  %-20r" % r["marker"], " ".join("T" if c["added"] else "." for c in r["cells"].values()))


if __name__ == "__main__":
    main()
