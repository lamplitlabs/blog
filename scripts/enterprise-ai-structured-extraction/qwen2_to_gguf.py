#!/usr/bin/env python3
"""Convert Qwen2.5-0.5B-Instruct (Hugging Face safetensors) to an F16 GGUF for llama.cpp.

Stdlib + numpy only, like scripts/finetune-eval/hf_to_gguf.py (which handles SmolLM2), whose
safetensors reader and GGUF writer helpers it reuses. Qwen2 differs from the llama layout in
three ways that matter here: q/k/v carry biases, rope is NEOX-style (so q/k are NOT permuted),
and the embedding matrix is padded past the tokenizer's last id.

    python3 scripts/enterprise-ai-structured-extraction/qwen2_to_gguf.py <hf_snapshot_dir> <out.gguf>
"""
from __future__ import annotations

import importlib.util
import json
import struct
import sys
from pathlib import Path

import numpy as np

_spec = importlib.util.spec_from_file_location(
    "hf_to_gguf", Path(__file__).resolve().parent.parent / "finetune-eval" / "hf_to_gguf.py")
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

T_U32, T_I32, T_F32, T_BOOL, T_STR, T_ARR = h.T_U32, h.T_I32, h.T_F32, h.T_BOOL, h.T_STR, h.T_ARR
GGML_F32, GGML_F16 = 0, 1

LAYER_MAP = dict(h.LAYER_MAP)
LAYER_MAP.update({
    "self_attn.q_proj.bias": "attn_q.bias",
    "self_attn.k_proj.bias": "attn_k.bias",
    "self_attn.v_proj.bias": "attn_v.bias",
})


def gguf_name(hf: str) -> str | None:
    if hf == "model.embed_tokens.weight":
        return "token_embd.weight"
    if hf == "model.norm.weight":
        return "output_norm.weight"
    if hf.startswith("model.layers."):
        _, _, idx, *rest = hf.split(".")
        tail = LAYER_MAP.get(".".join(rest))
        return f"blk.{idx}.{tail}" if tail else None
    return None


def main(src: Path, dst: Path) -> None:
    cfg = json.loads((src / "config.json").read_text())
    tok = json.loads((src / "tokenizer.json").read_text())
    tcfg = json.loads((src / "tokenizer_config.json").read_text())
    n_head, n_kv = cfg["num_attention_heads"], cfg["num_key_value_heads"]
    a = "qwen2"
    kv: list[tuple[str, int, object]] = [
        ("general.architecture", T_STR, a),
        ("general.name", T_STR, "Qwen2.5-0.5B-Instruct"),
        ("general.file_type", T_U32, 1),
        (f"{a}.context_length", T_U32, cfg["max_position_embeddings"]),
        (f"{a}.embedding_length", T_U32, cfg["hidden_size"]),
        (f"{a}.block_count", T_U32, cfg["num_hidden_layers"]),
        (f"{a}.feed_forward_length", T_U32, cfg["intermediate_size"]),
        (f"{a}.attention.head_count", T_U32, n_head),
        (f"{a}.attention.head_count_kv", T_U32, n_kv),
        (f"{a}.attention.layer_norm_rms_epsilon", T_F32, cfg["rms_norm_eps"]),
        (f"{a}.rope.freq_base", T_F32, float(cfg["rope_theta"])),
    ]
    vocab = tok["model"]["vocab"]
    added = {t["id"]: t for t in tok.get("added_tokens", [])}
    n_vocab = cfg["vocab_size"]
    tokens = [f"[PAD{i}]" for i in range(n_vocab)]
    types = [h.TOK_USER] * n_vocab
    for text, i in vocab.items():
        tokens[i], types[i] = text, h.TOK_NORMAL
    for i, t in added.items():
        tokens[i] = t["content"]
        types[i] = h.TOK_CONTROL if t.get("special") else h.TOK_USER
    merges = [m if isinstance(m, str) else " ".join(m) for m in tok["model"]["merges"]]
    by_text = {t: i for i, t in enumerate(tokens)}
    kv += [
        ("tokenizer.ggml.model", T_STR, "gpt2"),
        ("tokenizer.ggml.pre", T_STR, "qwen2"),
        ("tokenizer.ggml.tokens", T_ARR, (T_STR, tokens)),
        ("tokenizer.ggml.token_type", T_ARR, (T_I32, types)),
        ("tokenizer.ggml.merges", T_ARR, (T_STR, merges)),
        ("tokenizer.ggml.add_bos_token", T_BOOL, False),
        ("tokenizer.ggml.bos_token_id", T_U32, by_text["<|endoftext|>"]),
        ("tokenizer.ggml.eos_token_id", T_U32, by_text[tcfg["eos_token"]]),
        ("tokenizer.ggml.padding_token_id", T_U32, by_text[tcfg["pad_token"]]),
        ("tokenizer.chat_template", T_STR, tcfg["chat_template"]),
    ]

    weights = load(src / "model.safetensors")
    tensors = []
    for hf in sorted(weights):
        name = gguf_name(hf)
        if name is None:
            continue
        arr = weights[hf]
        if arr.ndim == 2:
            tensors.append((name, GGML_F16, np.ascontiguousarray(arr.astype(np.float16))))
        else:
            tensors.append((name, GGML_F32, np.ascontiguousarray(arr.astype(np.float32))))

    head = bytearray(b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kv)))
    for key, t, v in kv:
        head += h.s(key) + struct.pack("<I", t) + h.val(t, v)
    off = 0
    for name, gt, arr in tensors:
        dims = list(reversed(arr.shape))
        head += h.s(name) + struct.pack("<I", len(dims)) + b"".join(struct.pack("<Q", d) for d in dims)
        head += struct.pack("<IQ", gt, off)
        off += h.pad(arr.nbytes)
    head += b"\0" * (h.pad(len(head)) - len(head))
    with dst.open("wb") as fh:
        fh.write(head)
        for _, _, arr in tensors:
            data = arr.tobytes()
            fh.write(data + b"\0" * (h.pad(len(data)) - len(data)))
    print(f"wrote {dst} ({len(tensors)} tensors, {dst.stat().st_size / 1e6:.0f} MB)")


def load(path: Path) -> dict[str, np.ndarray]:
    """bf16 safetensors -> float32 arrays (the shared reader in hf_to_gguf.py does the same)."""
    return h.load_safetensors(path)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
