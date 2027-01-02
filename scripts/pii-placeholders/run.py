"""Ask a local llama-server about every ticket in every style; write one JSON line per answer.

    python3 run.py --url http://127.0.0.1:18733 --model NAME --tickets 150 --out answers.jsonl
Safe to stop and start again: answers already in the file are skipped.
"""
import argparse
import json
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tickets import make, ticket

NOTE = {"tag": "Names and contact details are replaced by tokens such as <PERSON_1>. Copy a token exactly when you need it.",
        "tag in text order": "Names and contact details are replaced by tokens such as <PERSON_1>. Copy a token exactly when you need it.",
        "random id": "Names and contact details are replaced by tokens such as PERSON_0c1d2e3f4a5b. Copy a token exactly when you need it.",
        "random tag": "Names and contact details are replaced by tokens such as <PERSON_0c1d2e3f4a5b>. Copy a token exactly when you need it.",
        "type only": "Names and contact details are replaced by tokens such as <PERSON>. Copy a token exactly when you need it."}
STYLES = ["raw", "tag", "tag-no-note", "tag in text order", "random id", "random tag", "type only", "fake"]
TASKS = {
    "extract": ("Return JSON for this ticket with the keys customer_name, customer_email, customer_phone, "
                "neighbour_name (who has the parcel) and agent_name (who promised the refund)."),
    "reply": ("Write a reply to the customer in at most four sentences. Greet the customer by name, say that we will ask the "
              "neighbour for the parcel and give the neighbour's name, and say that we will call the customer back on the "
              "customer's phone number, and give that number."),
    "value": "Which country calling code does the customer's phone number start with? Answer with the code only, or UNKNOWN.",
}


def ask(url, system, user, as_json):
    body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "temperature": 0,
            "max_tokens": 220, "stream": True, "stream_options": {"include_usage": True}}
    if as_json:
        body["response_format"] = {"type": "json_object"}
    req = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    chunks, usage, why = [], {}, None
    with urllib.request.urlopen(req, timeout=600) as r:
        for line in r:
            if not line.startswith(b"data: ") or b"[DONE]" in line:
                continue
            d = json.loads(line[6:])
            usage = d.get("usage") or usage
            for c in d.get("choices", []):
                why = c.get("finish_reason") or why
                if c["delta"].get("content"):
                    chunks.append(c["delta"]["content"])
    return chunks, usage.get("prompt_tokens"), why


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--tickets", type=int, default=150)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    out = Path(a.out)
    seen = {(r["model"], r["ticket"], r["style"], r["task"]) for r in map(json.loads, out.open())} if out.exists() else set()
    todo = [(i, s, t) for i in range(a.tickets) for s in STYLES for t in TASKS if (a.model, i, s, t) not in seen]
    lock = threading.Lock()

    def one(job):
        i, style, task = job
        facts, text = ticket(i)
        swap = make(style, facts, seed=i)
        system = "You are a support assistant for a parcel service. " + NOTE.get(style, "")
        shown = swap.hide(text) if swap else text
        chunks, tokens, why = ask(a.url, system.strip(), f"{TASKS[task]}\n\nTicket:\n{shown}", task == "extract")
        with lock, out.open("a") as f:
            f.write(json.dumps(dict(model=a.model, ticket=i, style=style, task=task, prompt_tokens=tokens,
                                    finish=why, chunks=chunks), ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, todo))
    print(f"{len(todo)} answers written")


if __name__ == "__main__":
    main()
