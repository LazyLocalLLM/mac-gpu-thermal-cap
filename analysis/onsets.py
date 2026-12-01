"""Find when the GPU thermal cap begins in sensor logs, and which reading best predicts it.

Input: any number of sensors.jsonl files written by tools/sensors. One file is treated as one load episode.
For each file it finds the start of GPU load and the first sample spent mostly under a thermal cap, then records
every temperature at that moment. Across files it ranks sensors by how tightly their reading clusters at onset
and by whether episodes that never capped stayed below that reading.

Usage:
  python3 analysis/onsets.py LOG [LOG ...] --out data/tables/onsets.json     per-episode rows and the sensor ranking
  python3 analysis/onsets.py LOG [LOG ...]                            table only
Standard library only.
"""
import gzip
import json
from pathlib import Path
from statistics import mean, median, pstdev
import sys

LOAD_W = 50.0        # GPU power that counts as load
LOOKBACK_S = 15.0    # a sensor's value "at onset" is its peak over this long before the first capped sample
TAUS = (30, 60, 120, 240, 480)   # time constants, in seconds, for the heat-soak model: GPU watts through a low-pass filter


def rows(path):
    out = []
    raw = Path(path).read_bytes()
    if str(path).endswith(".gz"):
        raw = gzip.decompress(raw)
    for line in raw.splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def capped(r):
    c = r.get("gpu_states", {}).get("GPU_CLTM")
    if not c:
        return None
    total = sum(c.values())
    return (total - c.get("NO_CLTM", 0)) / total if total else None


def watts(r):
    nj = r.get("energy", {}).get("GPU Energy [nJ]")
    return nj / 1e9 / r["dt"] if nj is not None and r.get("dt", 0) > 0 else None


def readings(r):
    """Every temperature in a row. HID die sensors repeat by name, so they are folded to the hottest of each name."""
    out = {}
    for k, v in r.get("temps", {}).items():
        name = "hid " + k.split("#")[0]
        if 0 < v < 150:
            out[name] = max(out.get(name, 0), v)
    dies = [v for k, v in out.items() if k.startswith("hid PMU tdie")]
    if dies:
        out["hid hottest die"] = max(dies)
    for k, v in r.get("smc", {}).items():
        if k[0] == "T" and isinstance(v, (int, float)) and 0 < v < 150:
            out["smc " + k] = v
    smc = r.get("smc", {})
    if "F0Tg" in smc:                                 # the fan controller's own output, read as one more candidate
        out["fan target rpm"] = max(smc[k] for k in ("F0Tg", "F1Tg") if k in smc)
        out["fan actual rpm"] = max(smc[k] for k in ("F0Ac", "F1Ac") if k in smc)
    return out


def soak(data, upto):
    """GPU power through first-order low-pass filters, read at row `upto`. A stand-in for a part that warms slowly."""
    x = {tau: 0.0 for tau in TAUS}
    peak = dict(x)
    for r in data[:upto + 1]:
        w = watts(r)
        if w is None:
            continue
        for tau in TAUS:
            x[tau] += (w - x[tau]) * min(1.0, r["dt"] / tau)
            peak[tau] = max(peak[tau], x[tau])
    return {f"model {tau} s filtered W": round(peak[tau], 2) for tau in TAUS}


def episode(path):
    data = rows(path)
    if len(data) < 20 or capped(data[0]) is None and all(capped(r) is None for r in data[:50]):
        return None                                   # no thermal-cap channel in this log
    start = next((i for i, r in enumerate(data) if (watts(r) or 0) > LOAD_W), None)
    if start is None:
        return None
    t0 = data[start]["t"]
    idle = [readings(r).get("hid hottest die") for r in data[max(0, start - 20):start]]
    idle = [v for v in idle if v]
    before = {}
    for r in data[:start + 1]:
        before.update(readings(r))                    # the last reading of each sensor before load
    ep = dict(log=str(path), start_epoch=t0, start_die_c=round(median(idle), 2) if idle else None, at_start=before,
              capped_before_load=any((capped(r) or 0) > 0.5 for r in data[:start]))
    onset = next((i for i in range(start, len(data)) if (capped(data[i]) or 0) > 0.5), None)
    end = onset if onset is not None else len(data) - 1
    span = data[start:end + 1]
    power = [(watts(r), r["dt"]) for r in span if watts(r) is not None]
    joules = sum(w * d for w, d in power)
    busy = sum(d for w, d in power if w > LOAD_W)
    peaks = {}
    for r in span:
        for k, v in readings(r).items():
            peaks[k] = max(peaks.get(k, 0), v)
    ep.update(capped=onset is not None, load_s=round(data[end]["t"] - t0, 1), busy_s=round(busy, 1),
              joules=round(joules), mean_w=round(joules / sum(d for _, d in power), 1) if power else None,
              pressure_max=max((r.get("pressure") or 0) for r in span), peak=dict(peaks, **soak(data, end)))
    if onset is None:
        return ep
    t1 = data[onset]["t"]
    recent = {}
    for r in data[start:onset + 1]:
        if r["t"] >= t1 - LOOKBACK_S:
            for k, v in readings(r).items():
                recent[k] = max(recent.get(k, 0), v)
    first_pressure = next((r["t"] for r in data[start:] if (r.get("pressure") or 0) >= 1), None)
    fans = next((r["smc"] for r in reversed(data[:onset + 1]) if "smc" in r and "F0Ac" in r["smc"]), {})
    cltm = data[onset]["gpu_states"]["GPU_CLTM"]
    later = [capped(r) for r in data[onset:] if capped(r) is not None]
    flips = sum(1 for a, b in zip(later, later[1:]) if (a > 0.5) != (b > 0.5))
    recent.update(soak(data, onset))
    ep.update(onset_s=round(t1 - t0, 1), at_onset=recent,
              first_cap_state=max((k for k, v in cltm.items() if k.startswith("P") and v > 0), key=lambda k: int(k[1:])),
              pressure_lead_s=round(t1 - first_pressure, 1) if first_pressure else None,
              fan_rpm_at_onset=fans.get("F0Ac"), fan_target_at_onset=fans.get("F0Tg"),
              capped_share_after=round(mean(1 if c > 0.5 else 0 for c in later), 3), cap_flips_after=flips)
    return ep


def rank(eps):
    """Sensors ordered by how tightly their reading clusters at onset. A good trigger also sits above every uncapped peak."""
    hit = [e for e in eps if e["capped"] and not e["capped_before_load"]]
    clean = [e for e in eps if not e["capped"]]
    table = []
    for key in sorted({k for e in hit for k in e["at_onset"]}):
        vals = [e["at_onset"][key] for e in hit if key in e["at_onset"]]
        if len(vals) < max(3, 0.8 * len(hit)):
            continue
        under = [e["peak"][key] for e in clean if key in e["peak"]]
        rest = [e["at_start"][key] for e in hit if key in e.get("at_start", {})]
        rise = median(vals) - median(rest) if rest else median(vals)
        if rise < 10:
            continue                                  # a sensor that barely moves under load cannot be the trigger
        table.append(dict(sensor=key, n=len(vals), median_c=round(median(vals), 2), min_c=round(min(vals), 2),
                          max_c=round(max(vals), 2), sd_c=round(pstdev(vals), 2), rise_c=round(rise, 1),
                          sd_over_rise=round(pstdev(vals) / rise, 4),
                          hottest_uncapped_peak_c=round(max(under), 2) if under else None,
                          uncapped_episodes_above_min=sum(1 for v in under if v >= min(vals))))
    return sorted(table, key=lambda r: (r["uncapped_episodes_above_min"], r["sd_over_rise"]))


def spread(vals):
    return f"median {median(vals):.1f}, range {min(vals):.1f} to {max(vals):.1f}, sd/median {pstdev(vals) / median(vals):.1%}"


if __name__ == "__main__":
    args = [a for i, a in enumerate(sys.argv[1:], 1) if not a.startswith("--") and sys.argv[i - 1] not in ("--out", "--top")]
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
    eps = [e for e in (episode(p) for p in args) if e]
    hit = [e for e in eps if e["capped"] and not e["capped_before_load"]]
    clean = [e for e in eps if not e["capped"]]
    print(f"{len(args)} logs, {len(eps)} with a cap channel and GPU load, {len(hit)} capped from a clean start, "
          f"{len(clean)} never capped, {len(eps) - len(hit) - len(clean)} already capped before load")
    if hit:
        print("\nat onset, across capped episodes")
        print("  seconds since load began   ", spread([e["onset_s"] for e in hit]))
        print("  seconds above 50 W         ", spread([e["busy_s"] for e in hit]))
        print("  GPU kJ since load began    ", spread([e["joules"] / 1e3 for e in hit]))
        print("  mean GPU W before onset    ", spread([e["mean_w"] for e in hit]))
        print("  start die C                ", spread([e["start_die_c"] for e in hit if e["start_die_c"]]))
        lead = [e["pressure_lead_s"] for e in hit if e["pressure_lead_s"] is not None]
        if lead:
            print("  s from pressure 1 to cap   ", f"median {median(lead):.1f}, range {min(lead):.1f} to {max(lead):.1f}")
    table = rank(eps)
    print("\nbest predictors of onset: fewest uncapped episodes above the lowest onset reading, then tightest spread")
    print("readings that rise at least 10 under load. Peak over the 15 s before the first capped sample.")
    print("  reading                      n  median    min    max     sd   rise  sd/rise  hottest uncapped  uncapped above min")
    for r in table[:int(sys.argv[sys.argv.index("--top") + 1]) if "--top" in sys.argv else 25]:
        print(f"  {r['sensor']:26} {r['n']:3d}  {r['median_c']:6.1f} {r['min_c']:6.1f} {r['max_c']:6.1f} {r['sd_c']:6.2f} {r['rise_c']:6.1f}  "
              f"{r['sd_over_rise']:7.1%}  {r['hottest_uncapped_peak_c'] if r['hottest_uncapped_peak_c'] is not None else '-':>16}  {r['uncapped_episodes_above_min']:>6}")
    if out:
        for e in eps:
            e["log"] = Path(e["log"]).parent.name + "/" + Path(e["log"]).name     # no absolute paths in shared data
        Path(out).write_text(json.dumps(dict(load_w=LOAD_W, lookback_s=LOOKBACK_S, episodes=eps, sensors=table), indent=1))
        print("\nwrote", out)
