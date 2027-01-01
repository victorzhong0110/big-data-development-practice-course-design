"""Check each native W reduction against the actual NumPy build before packaging."""
import numpy as np
from engine import Engine
from exact import Stream, request

for w in (70, 80):
    e = Engine(w)
    stream = Stream("work/dispatch")
    checked = []
    for i in range(e.d.n):
        request(e, i, stream, verify=checked)
    print("EXACT", w, "executed", len(checked), "skipped", e.d.n-len(checked))
    del e
