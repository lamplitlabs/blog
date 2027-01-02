"""Score the answers from run.py with plain code, no model as judge.

    python3 score.py answers.jsonl [more.jsonl.gz] --out ../data/pii-placeholders/results.json
"""
import argparse
import gzip
import json
import re
from collections import Counter, defaultdict

from pii_swap import StreamRestorer
from tickets import make, ticket

FIELDS = {"customer_name": "customer", "customer_email": "email", "customer_phone": "phone",
          "neighbour_name": "neighbour", "agent_name": "agent"}
# Anything that still looks like one of our tokens, damaged or not. "[Your Name]" is the model's own and does not count.
TOKEN = re.compile(r"\b(?:PERSON|EMAIL|PHONE)(?:_[0-9a-zA-Z]+|\b)")
FAKE = re.compile(r"\b(?:Clara|Felix|Marta|Brandt|Moreau|Jensen)\b|clara\.brandt|99 00 12 34")


def leftovers(text, style):
    return (FAKE if style.startswith("fake") else TOKEN).findall(text)


def score_extract(text, facts, restore_json):
    try:
        data = restore_json(json.loads(text))
    except ValueError:
        return dict(right=False, fields=0)
    hits = sum(isinstance(data, dict) and str(data.get(k, "")).strip() == facts[v] for k, v in FIELDS.items())
    return dict(right=hits == 5, fields=hits)


def score_reply(text, facts, style):
    head = re.split(r"[,\n!]|(?<!Mr)(?<!Ms)(?<!Mrs)\.\s", text.strip(), maxsplit=1)[0]
    first = {k: facts[k].split()[0] for k in ("customer", "neighbour", "agent")}
    greeted = first["customer"] in head
    other = not greeted and any(first[k] in head for k in ("neighbour", "agent"))
    left = leftovers(text, style)
    neighbour, number = facts["neighbour"] in text, facts["phone"] in text
    return dict(right=greeted and neighbour and number and not left, greeted=greeted, greeted_other=other,
                neighbour=neighbour, phone=number, leftover=bool(left))


def score_value(text, facts):
    want, got = facts["phone"].split()[0], "+" + text.strip().strip("+.")
    return dict(right=got == want, unknown="UNKNOWN" in got.upper(), wrong=got != want and "UNKNOWN" not in got.upper())


def stream_check(chunks, values):
    """Restore chunk by chunk, naively and with the buffer, against the whole text."""
    def swap(t):
        for k in sorted(values, key=len, reverse=True):
            t = t.replace(k, values[k])
        return t
    text = "".join(chunks)
    r = StreamRestorer(values)
    fed, held = [], 0
    for c in chunks:
        fed.append(r.feed(c))
        held = max(held, len(r.held))
    fed.append(r.close())
    has = any(k in text for k in values)
    return dict(has=has, naive_wrong="".join(map(swap, chunks)) != swap(text), buffered_wrong="".join(fed) != swap(text), held=held)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("files", nargs="+")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    table, stream, tokens = defaultdict(Counter), defaultdict(Counter), defaultdict(list)
    for name in a.files:
        for r in map(json.loads, (gzip.open if name.endswith(".gz") else open)(name, "rt")):
            facts, text = ticket(r["ticket"])
            styles = [r["style"]]
            if r["style"] == "fake":  # same prompt, so the same answer, restored with the extra name parts
                assert make("fake", facts).hide(text) == make("fake+parts", facts).hide(text)
                styles.append("fake+parts")
            for style in styles:
                swap = make(style, facts, seed=r["ticket"])
                if swap:
                    swap.hide(text)  # fills the map, as it did before the call
                    assert swap.values
                answer = "".join(r["chunks"])
                shown = swap.restore(answer) if swap else answer
                if r["task"] == "extract":
                    walk = getattr(swap, "restore_json", None) or (lambda d: json.loads(swap.restore(json.dumps(d))) if swap else d)
                    s = score_extract(answer, facts, walk)
                elif r["task"] == "reply":
                    s = score_reply(shown, facts, style)
                else:
                    s = score_value(shown, facts)
                key = (r["model"], r["task"], style)
                table[key]["n"] += 1
                table[key]["cut"] += r["finish"] != "stop"
                table[key].update({k: int(v) for k, v in s.items()})
                if r["task"] == "reply" and swap and style != "fake+parts":
                    c = stream_check(r["chunks"], swap.values)
                    st = stream[(r["model"], style)]
                    st["n"] += 1
                    st.update({k: int(v) for k, v in c.items() if k != "held"})
                    st["held"] = max(st["held"], c["held"])
            if r["task"] == "reply":
                tokens[(r["model"], r["style"])].append(r["prompt_tokens"])
    out = dict(answers=[dict(model=m, task=t, style=s, **c) for (m, t, s), c in sorted(table.items())],
               stream=[dict(model=m, style=s, **c) for (m, s), c in sorted(stream.items())],
               prompt_tokens=[dict(model=m, style=s, mean=round(sum(v) / len(v), 1)) for (m, s), v in sorted(tokens.items())])
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
        f.write("\n")
    for part in out.values():
        for row in part:
            print(*(f"{k}={v}" for k, v in row.items()))


if __name__ == "__main__":
    main()
