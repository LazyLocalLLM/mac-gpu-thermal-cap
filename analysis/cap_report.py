"""Was the GPU capped by macOS thermal management during this log? Read-only, standard library only.

Reads a log written by tools/sensors (JSON lines, or .gz) and prints:
  - how long the GPU was under load, and whether and when macOS capped it (IOReport channel GPU_CLTM)
  - how deep the cap went, the GPU's own request (BSTGPUPH), and macOS thermal pressure
  - GPU power before and after the cap began
  - the fans: highest target, whether they reached the stock ceiling, and whether anything held them in manual mode
  - temperatures: the hottest die sensor, the hidden SMC sensors TVDG and TVS1

With --requests CSV (columns t_start and engine_prefill_s, as in data/launches/*/requests.csv), it also prints each
request's prefill time, GPU power and capped share.

Usage: python3 analysis/cap_report.py LOG [--requests CSV]
"""
import csv
import gzip
import json
import statistics
import sys

LOAD_W = 50          # GPU watts above which the GPU counts as under load
STOCK_CEILING = 2365  # rpm. Values in this file are from one M5 Ultra Mac Studio. On it macOS never asked for more than 2,500 rpm,
                      # and the cap followed the fan target reaching 2,365 rpm or more. Other Macs may differ.


def rows(path):
    opener = gzip.open if path.endswith(".gz") else open
    out = []
    with opener(path, "rt", errors="replace") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("dt"):
                out.append(r)
    return out


def watts(r):
    e = r.get("energy", {}).get("GPU Energy [nJ]")
    return None if e is None else e / 1e9 / r["dt"]


def capped(r):
    c = r.get("gpu_states", {}).get("GPU_CLTM")
    return None if not c else 1 - c.get("NO_CLTM", 0) / (sum(c.values()) or 1)


def share(r, channel, state):
    c = r.get("gpu_states", {}).get(channel)
    return None if not c else c.get(state, 0) / (sum(c.values()) or 1)


def die(r):
    vals = [v for k, v in r.get("temps", {}).items() if "tdie" in k]
    return max(vals) if vals else None


def report(path, requests=None):
    data = rows(path)
    if not data:
        sys.exit("no samples in " + path)
    if all(capped(r) is None for r in data):
        print("This log has no GPU_CLTM channel, so it cannot say whether the GPU was capped. Was it written by tools/sensors?")
        print("No verdict.")
        return
    start = next((i for i, r in enumerate(data) if (watts(r) or 0) > LOAD_W), None)
    if start is None:
        print(f"The GPU never drew more than {LOAD_W} W in {data[-1]['t'] - data[0]['t']:.0f} s of log. Nothing to judge.")
        return
    t0 = data[start]["t"] - data[start]["dt"]
    reqs = []
    if requests:
        with open(requests) as f:
            reqs = [r for r in csv.DictReader(f) if r.get("t_start") and r.get("engine_prefill_s")]
    loaded = data[start:]
    last_busy = max(i for i, r in enumerate(loaded) if (watts(r) or 0) > LOAD_W)
    loaded = loaded[:last_busy + 1]
    span = loaded[-1]["t"] - t0
    busy_s = sum(r["dt"] for r in loaded if (watts(r) or 0) > LOAD_W)
    cap_s = sum((capped(r) or 0) * r["dt"] for r in loaded)
    first = next((r for r in loaded if (capped(r) or 0) > 0), None)
    states = {}
    for r in loaded:
        for k, v in r.get("gpu_states", {}).get("GPU_CLTM", {}).items():
            states[k] = states.get(k, 0) + v
    total = sum(states.values()) or 1
    steps = sorted((k for k, v in states.items() if k.startswith("P") and v / total >= 0.01), key=lambda k: int(k[1:]))
    smc = [r["smc"] for r in loaded if "smc" in r]
    fan_target = max((s.get("F0Tg", 0) for s in smc), default=None)
    # The sensor log does not record the fan mode. macOS never asked for more than 2,500 rpm on this Mac, so a higher
    # target means a fan tool was setting the fans.
    manual = fan_target is not None and fan_target > 2550
    busy = [r for r in loaded if (watts(r) or 0) > LOAD_W]
    boost = [share(r, "BSTGPUPH", "P13") for r in busy if share(r, "BSTGPUPH", "P13") is not None]

    print(f"Log: {len(data)} samples, {data[-1]['t'] - data[0]['t']:.0f} s. GPU under load for {span:.0f} s, busy for {busy_s:.0f} s of that.")
    if first is None:
        print(f"NOT CAPPED. macOS did not cap the GPU in {span:.0f} s of load.")
        if span < 110:
            print("  The load was shorter than 110 s. In our logs the cap never began before 109.7 s, so this does not rule it out.")
    else:
        print(f"CAPPED. macOS began capping the GPU {first['t'] - t0:.1f} s into the load, and capped it for {cap_s / span:.1%} of the time under load.")
        if len(reqs) > 1:
            print(f"  Measured from the first request after the warm-up, the cap began at {first['t'] - float(reqs[1]['t_start']):.1f} s.")
        seen = sorted((k for k, v in states.items() if k.startswith("P") and v > 0), key=lambda k: int(k[1:]))
        print(f"  Deepest cap step held 1% of the time or more: {steps[0] if steps else 'none'}. Deepest step seen at all: {seen[0] if seen else 'none'}."
              " The top step on an M5 Ultra is P13. Lower numbers are deeper cuts.")
        if boost:
            print(f"  The GPU itself asked for its top step (BSTGPUPH P13) in {sum(b > 0.5 for b in boost)} of {len(boost)} busy samples.")
        before = sorted(watts(r) for r in busy if r["t"] < first["t"] and watts(r) is not None)
        after = sorted(watts(r) for r in busy if r["t"] >= first["t"] and (capped(r) or 0) > 0.5 and watts(r) is not None)
        if len(before) >= 10 and len(after) >= 10:
            p90 = lambda v: v[int(0.9 * (len(v) - 1))]
            print(f"  Peak GPU power, the 90th percentile of busy samples: {p90(before):.1f} W before the cap, {p90(after):.1f} W in capped samples.")
    pressures = [r["pressure"] for r in loaded if "pressure" in r]
    if pressures:
        print(f"Thermal pressure peaked at {max(pressures)} (0 nominal, 1 moderate, 2 heavy).")
    if fan_target is not None:
        note = "above the stock ceiling, so a fan tool was setting them" if manual else "set by macOS"
        print(f"Fans: highest target {fan_target:.0f} rpm, {note}.", end=" ")
        if not manual and fan_target >= STOCK_CEILING:
            print("They reached the stock ceiling, which is when the cap appears in our logs.")
        elif not manual:
            print("They did not reach the stock ceiling.")
        else:
            print()
    hot = [die(r) for r in loaded if die(r) is not None]
    tvdg = [s["TVDG"] for s in smc if "TVDG" in s]
    tvs1 = [s["TVS1"] for s in smc if "TVS1" in s]
    if hot:
        print(f"Hottest die sensor peaked at {max(hot):.1f} C.", end=" ")
    if tvdg:
        print(f"SMC TVDG peaked at {max(tvdg):.1f} C.", end=" ")
    if tvs1:
        print(f"SMC TVS1 peaked at {max(tvs1):.1f} C. In our logs the cap began with TVS1 at 48.0 to 51.1 C.")
    else:
        print()
    if reqs:
        print("request  input  prefill s  GPU W  capped")
        inside = []
        for i, q in enumerate(reqs):
            a = float(q["t_start"])
            b = a + float(q["engine_prefill_s"])
            joules = seconds = cap = 0.0
            for r in data:
                overlap = min(b, r["t"]) - max(a, r["t"] - r["dt"])
                if overlap <= 0:
                    continue
                joules += overlap / r["dt"] * (r.get("energy", {}).get("GPU Energy [nJ]", 0) / 1e9)
                seconds += overlap
                cap += overlap * (capped(r) or 0)
            if seconds:
                print(f"{i:7d} {q.get('input_tokens', ''):>6} {float(q['engine_prefill_s']):10.3f} {joules / seconds:6.1f} {cap / seconds:7.0%}")
            inside.append([watts(r) for r in data if a <= r["t"] - r["dt"] and r["t"] <= b and watts(r) is not None])
        if len(inside) >= 15:
            early = [w for ws in inside[1:10] for w in ws]
            late = [w for ws in inside[-5:] for w in ws]
            if early and late:
                print(f"Median GPU power in samples wholly inside prefill: requests 1 to 9 {statistics.median(early):.1f} W, "
                      f"last 5 requests {statistics.median(late):.1f} W.")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0)
    req = sys.argv[sys.argv.index("--requests") + 1] if "--requests" in sys.argv else None
    report(sys.argv[1], req)
