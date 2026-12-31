"""Equal weight per experimental cell, not traffic-weighted."""
from pathlib import Path
from itertools import product
import csv
from statistics import median
import sys

with (Path(__file__).parent / "evidence/shapes" / (sys.argv[1] if len(sys.argv)>1 else "results.csv")).open() as f:
    rows = list(csv.DictReader(f))
keys = {(int(r["seed"]), int(r["length"]), int(r["percent"]), int(r["levels"]), r["dtype"], r["path"]) for r in rows}
if len(rows) != 216 or keys != set(product((42,73,109),(256,10000,50000),(1,20,100),(0,8),("f4","f8"),("primary","aux"))):
    raise ValueError("incomplete design")
for r in rows:
    for name in ("cpu", "p95"):
        r[name] = 100 * (1 - float(r["native_"+name+"_us"]) / float(r["base_"+name+"_us"]))
for length, percent, path in product(("256","10000","50000"),("1","20","100"),("primary","aux")):
    group = [r for r in rows if (r["length"],r["percent"],r["path"]) == (length,percent,path)]
    print(length, percent, path, *(round(median(r[k] for r in group),1) for k in ("cpu","p95")),
          *(round(median(r["cpu"] for r in group if r["levels"]==level),1) for level in ("0","8")),
          sum(r["cpu"]>0 for r in group))
