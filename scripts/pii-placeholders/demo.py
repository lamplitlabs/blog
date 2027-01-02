"""The stream bug and the fix, without a model. Then: what the buffer costs.

    python3 demo.py
"""
import time

from pii_swap import Swap

swap = Swap({"PERSON": ["Anna Keller", "Jonas Weber"], "PHONE": ["+44 20 7946 0123"]})
print("sent:    ", swap.hide("Anna Keller (+44 20 7946 0123) says Jonas Weber has the parcel."))

chunks = ["Hi <", "PERSON", "_", "1", ">, we will ask <", "PERSON", "_", "2", ">."]
print("naive:   ", "".join(swap.restore(c) for c in chunks))
stream = swap.stream()
print("buffered:", "".join(stream.feed(c) for c in chunks) + stream.close())

rounds = 2000
start = time.perf_counter()
for _ in range(rounds):
    stream = swap.stream()
    for c in chunks:
        stream.feed(c)
    stream.close()
print(f"cost:     {(time.perf_counter() - start) / rounds / len(chunks) * 1e6:.1f} microseconds per chunk")
