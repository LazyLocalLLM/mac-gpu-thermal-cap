"""Rank readings by how consistently the cap follows them.

For each reading, the threshold is its lowest value at onset across capped episodes (from onsets.json).
In every capped log, find when the reading first crossed that threshold after load began, and how long after that
the cap came. A reading the controller acts on should give a short, steady lag. A clipped reading gets no unfair
advantage here, unlike a ranking by spread.

Usage: python3 analysis/lag_rank.py data/tables/onsets.json LOG [LOG ...]
"""
import json
from statistics import median
import sys

import onsets as o

table = {r["sensor"]: r["min_c"] for r in json.load(open(sys.argv[1]))["sensors"]}
lags = {k: [] for k in table}
episodes = 0
hot_uncapped = []
for path in sys.argv[2:]:
    data = o.rows(path)
    start = next((i for i, r in enumerate(data) if (o.watts(r) or 0) > o.LOAD_W), None)
    if start is None or o.capped(data[0]) is None and all(o.capped(r) is None for r in data[:50]):
        continue
    onset = next((i for i in range(start, len(data)) if (o.capped(data[i]) or 0) > 0.5), None)
    if onset is None:
        loaded = [r["t"] for r in data if (o.watts(r) or 0) > o.LOAD_W]
        cross = next((r["t"] for r in data[start:] if o.readings(r).get("fan target rpm", 0) >= table.get("fan target rpm", 9e9)), None)
        if cross:
            after = sum(r["dt"] for r in data if r["t"] > cross and (o.watts(r) or 0) > o.LOAD_W)
            hot_uncapped.append((round(loaded[-1] - loaded[0], 1), round(cross - loaded[0], 1), round(after, 1)))
        continue
    episodes += 1
    t1 = data[onset]["t"]
    seen = set()
    for r in data[start:onset + 1]:
        for k, v in o.readings(r).items():
            if k in table and k not in seen and v >= table[k]:
                seen.add(k)
                lags[k].append(t1 - r["t"])
rows = []
for k, v in lags.items():
    if len(v) == episodes and episodes:
        rows.append((max(v) - min(v), k, median(v), min(v), max(v)))
print(f"{episodes} capped episodes. Lag from a reading first crossing its lowest onset value to the cap, in seconds.")
print("  reading                     span  median    min    max")
for span, k, med, lo, hi in sorted(rows)[:15]:
    print(f"  {k:26} {span:5.1f}  {med:6.1f} {lo:6.1f} {hi:6.1f}")
want = ("fan target rpm", "smc TVS1", "hid hottest die", "smc TVDG", "smc TCMb")
for span, k, med, lo, hi in sorted(rows):
    if k in want:
        print(f"  rank {sorted(rows).index((span, k, med, lo, hi)) + 1:3d} of {len(rows)}: {k:20} span {span:5.1f} median {med:5.1f} min {lo:5.1f} max {hi:5.1f}")
print("uncapped episodes whose fan target crossed the threshold: (span of load s, crossing s, seconds above 50 W after crossing)")
for h in hot_uncapped:
    print("  ", h)
