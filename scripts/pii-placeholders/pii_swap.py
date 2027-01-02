"""Hide known personal data before a model call and put it back in the answer.

Python 3.9+, standard library only. It hides the values you give it; it does not find them.
"""
import re


class Swap:
    """One per request. The map from stand-in to value never leaves your process."""

    def __init__(self, known, style="<{kind}_{n}>"):
        self.known = [(kind, v) for kind, values in known.items() for v in values if v]
        self.style = style
        self.values = {}  # stand-in -> real value

    def hide(self, text):
        by_value = {v: k for k, v in self.values.items()}
        for kind, value in self.known:
            if value in by_value:
                continue
            n = 1
            # Skip a stand-in that is taken, or that the sender typed into the text.
            while (key := self.style.format(kind=kind, n=n)) in self.values or key in text:
                n += 1
            self.values[key] = value
            by_value[value] = key
        return _replace(text, by_value, r"(?<!\w)(?:%s)(?!\w)")  # "Mark", not "Market"

    def restore(self, text):
        return _replace(text, self.values)

    def restore_json(self, data):
        """For parsed JSON: a quote in a value cannot break the document."""
        if isinstance(data, str):
            return self.restore(data)
        if isinstance(data, list):
            return [self.restore_json(x) for x in data]
        if isinstance(data, dict):
            return {k: self.restore_json(v) for k, v in data.items()}
        return data

    def stream(self):
        return StreamRestorer(self.values)


def _replace(text, table, pattern="%s"):
    if not table:
        return text
    keys = sorted(table, key=len, reverse=True)
    return re.sub(pattern % "|".join(map(re.escape, keys)), lambda m: table[m[0]], text)


class StreamRestorer:
    """feed() returns text that is safe to show; it holds back a stand-in that is still arriving."""

    def __init__(self, table):
        self.table = table
        self.keys = sorted(table, key=len, reverse=True)
        self.held = ""

    def feed(self, chunk):
        return self._run(self.held + chunk, last=False)

    def close(self):
        return self._run(self.held, last=True)

    def _run(self, text, last):
        out, i = [], 0
        while i < len(text):
            rest = text[i:]
            if not last and any(len(k) > len(rest) and k.startswith(rest) for k in self.keys):
                break
            key = next((k for k in self.keys if rest.startswith(k)), None)
            out.append(self.table[key] if key else text[i])
            i += len(key) if key else 1
        self.held = text[i:]
        return "".join(out)
