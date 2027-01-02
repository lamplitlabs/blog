# Personal data placeholders

Hide known names, phone numbers and mail addresses before a model call, and put them back in the answer.

- `pii_swap.py`: the swap and the stream restorer. Python 3.9+, standard library only.
- `test_pii_swap.py`: its tests.
- `demo.py`: the stream bug and the fix, no model needed.
- `tickets.py`: invented delivery tickets with known answers, and the ways to hide the people in them.
- `run.py`: asks a local `llama-server` about each ticket.
- `score.py`: scores the answers with plain code.
- `gen_images.py`: draws the post's images (Pillow, macOS fonts).

`scripts/data/pii-placeholders/` holds every answer and `results.json`.

```sh
python3 test_pii_swap.py && python3 demo.py
llama-server -m MODEL.gguf --host 127.0.0.1 --port 18733 -ngl 99 -np 4 -c 8192
python3 run.py --url http://127.0.0.1:18733 --model NAME --tickets 150 --out answers.jsonl
python3 score.py answers.jsonl --out results.json
```

Recorded with llama.cpp build 13368 on an Apple M2 Pro, temperature 0:

| Model file | SHA-256 |
| --- | --- |
| `unsloth/Qwen3-4B-Instruct-2507-GGUF`, Q4_K_M | `3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597` |
| `Qwen/Qwen2.5-1.5B-Instruct-GGUF`, q4_k_m | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |
