"""Rebuild data/tables/launches.csv from the launch folders in data/launches. Standard library only.

For each launch, over the stretch from the first measured request to the last reply (the warm-up row is left out):
  capped        share of that time under the macOS thermal cap (IOReport GPU_CLTM)
  onset_s       seconds from the first measured request to the first capped sample
  deepest       lowest cap step that held 1% of the time or more
  closing_4k_s  median engine prefill of the last six 4,096-token prompts
  long_tps      input tokens per second of each prompt over 8,192 tokens
  fan_mean_rpm, fan_at_max_share, die_max_c, tvs1_max_c, tvdg_max_c, gpu_w, decode_tps, outputs_matched

Usage: python3 analysis/summarise.py [data/launches] [--out data/tables/launches.csv] [--print]
"""
import csv
import gzip
import json
from pathlib import Path
import statistics
import sys

FIELDS = ["label", "workload", "fans", "wired_limit_mb", "seconds", "capped", "onset_s", "deepest", "pressure_max", "die_max_c",
          "tvs1_max_c", "tvdg_max_c", "fan_mean_rpm", "fan_at_max_share", "gpu_w", "first_4k_s", "closing_4k_s", "long_tps",
          "decode_tps", "outputs_matched"]


def sensors(path):
    out = []
    with gzip.open(path, "rt", errors="replace") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("dt") and r.get("gpu_states"):
                out.append(r)
    return out


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def summarise(folder):
    folder = Path(folder)
    meta = json.load(open(folder / "launch.json"))
    with open(folder / "requests.csv") as f:
        reqs = [r for r in csv.DictReader(f)][1:]                     # the first row is the warm-up
    for r in reqs:
        for k in ("input_tokens", "t_start", "t_end", "engine_prefill_s", "decode_tps"):
            r[k] = num(r[k])
    t0, t1 = reqs[0]["t_start"], reqs[-1]["t_end"]
    rows = [s for s in sensors(folder / "sensors.jsonl.gz") if t0 <= s["t"] <= t1]
    label = folder.name
    parts = label.split("-")
    out = dict(label=label, workload=parts[-2], fans=parts[-1], wired_limit_mb=meta.get("wired_limit_mb"), seconds=t1 - t0)
    cltm = [s for s in rows if s["gpu_states"].get("GPU_CLTM")]
    if cltm:
        cap = lambda s: 1 - s["gpu_states"]["GPU_CLTM"].get("NO_CLTM", 0) / (sum(s["gpu_states"]["GPU_CLTM"].values()) or 1)
        states = {}
        for s in cltm:
            for k, v in s["gpu_states"]["GPU_CLTM"].items():
                states[k] = states.get(k, 0) + v
        total = sum(states.values()) or 1
        steps = [k for k, v in states.items() if k.startswith("P") and v / total >= 0.01]
        out.update(capped=sum(cap(s) * s["dt"] for s in cltm) / (t1 - t0), onset_s=next((s["t"] - t0 for s in cltm if cap(s) > 0), None),
                   deepest=min(steps, key=lambda k: int(k[1:])) if steps else None, pressure_max=max(s.get("pressure", 0) for s in rows))
    smc = [s["smc"] for s in rows if "smc" in s]
    dies = [max(v for k, v in s["temps"].items() if "tdie" in k) for s in rows if any("tdie" in k for k in s.get("temps", {}))]
    if smc:
        targets = [s.get("F0Tg", 0) for s in smc]
        out.update(fan_mean_rpm=statistics.mean(s.get("F0Ac", 0) for s in smc), fan_at_max_share=sum(t >= 3620 for t in targets) / len(targets),
                   tvs1_max_c=max(s.get("TVS1", 0) for s in smc), tvdg_max_c=max(s.get("TVDG", 0) for s in smc))
    if dies:
        out["die_max_c"] = max(dies)
    joules = sum(s.get("energy", {}).get("GPU Energy [nJ]", 0) for s in rows) / 1e9
    if joules:
        out["gpu_w"] = joules / (t1 - t0)
    four = [r for r in reqs if r["input_tokens"] == 4096]
    checked = [r for r in reqs if r.get("output_matches_baseline") in ("True", "False")]
    out.update(first_4k_s=statistics.median(r["engine_prefill_s"] for r in four[:4]) if len(four) >= 4 else None,
               closing_4k_s=statistics.median(r["engine_prefill_s"] for r in four[-6:]),
               long_tps=";".join(f"{r['input_tokens'] / r['engine_prefill_s']:.1f}" for r in reqs if r["input_tokens"] > 8192),
               decode_tps=statistics.median(r["decode_tps"] for r in reqs if r["decode_tps"]),
               outputs_matched=f"{sum(r['output_matches_baseline'] == 'True' for r in checked)}/{len(checked)}")
    return out


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    base = Path(args[0]) if args and Path(args[0]).is_dir() else Path(__file__).resolve().parent.parent / "data/launches"
    out_path = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
    table = [summarise(d) for d in sorted(base.iterdir()) if (d / "launch.json").exists()]
    if out_path:
        with open(out_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            for r in table:
                w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
        print(f"wrote {len(table)} launches to {out_path}")
    if "--print" in sys.argv or not out_path:
        print(f"{'launch':30} {'capped':>7} {'onset s':>8} {'deepest':>7} {'closing 4K s':>12} {'fan mean':>8} {'die max':>7} {'TVS1 max':>8}")
        for r in table:
            c = r.get("capped")
            print(f"{r['label']:30} {('%.1f%%' % (100 * c)) if c is not None else 'n/a':>7} {('%.1f' % r['onset_s']) if r.get('onset_s') is not None else '-':>8} "
                  f"{r.get('deepest') or '-':>7} {r['closing_4k_s']:12.3f} {r.get('fan_mean_rpm', 0):8.0f} {r.get('die_max_c', 0):7.1f} {r.get('tvs1_max_c', 0):8.1f}")
