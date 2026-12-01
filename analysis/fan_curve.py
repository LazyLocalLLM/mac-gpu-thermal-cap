"""Which reading does the fan controller follow?

The fan target is the one output of macOS's thermal controller that can be read directly. If the controller
turns one reading into a fan speed, that reading should predict the target with a single curve.

For every temperature, over all samples where the fan target is between its floor and its ceiling:
  static    how well the reading alone predicts the target (error left after the best 25-step curve)
  lagged    the same, after passing the reading through a low-pass filter of 10 to 120 s
  slope     how well the reading predicts how fast the target is changing, in rpm per second.
            A controller that integrates its error would show up here and not in the static fit.
The error is the root mean square miss in rpm. Lower is better. The spread of the target itself is printed for scale.

Usage: python3 analysis/fan_curve.py LOG [LOG ...] [--out data/tables/fan_curve.json]
Standard library only.
"""
import json
from pathlib import Path
import sys

import onsets as o

FLOOR, CEILING = 1050, 2450      # rpm. Outside this the target is pinned and says nothing about its input
TAUS = (0, 10, 20, 40, 80, 120)  # seconds. 0 is the raw reading
BINS = 25


def rmse_after_curve(pairs):
    """Sort by the reading, cut into equal-count steps, predict each step's mean target, return the miss in rpm.

    Samples with the same reading always share a step. Otherwise a reading that never moves would be sorted by
    the target itself and look like a perfect predictor.
    """
    pairs.sort(key=lambda p: p[0])
    n = len(pairs)
    steps, first = {}, 0
    for i, (x, y) in enumerate(pairs):
        if i and x != pairs[i - 1][0]:
            first = i
        steps.setdefault(first * BINS // n, []).append(y)
    miss = 0.0
    for part in steps.values():
        mean = sum(part) / len(part)
        miss += sum((y - mean) ** 2 for y in part)
    return (miss / n) ** 0.5


if __name__ == "__main__":
    args = [a for i, a in enumerate(sys.argv[1:], 1) if not a.startswith("--") and sys.argv[i - 1] != "--out"]
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
    series = {}                  # (reading, tau) -> list of (value, fan target)
    slopes = {}                  # reading -> list of (value, change in fan target per second)
    targets, rates = [], []
    logs = 0
    for path in args:
        data = [r for r in o.rows(path) if "smc" in r and "F0Tg" in r["smc"]]
        if len(data) < 30:
            continue
        logs += 1
        state, last_t, last_y = {}, None, None
        for r in data:
            vals = o.readings(r)
            y = vals.pop("fan target rpm")
            vals.pop("fan actual rpm", None)
            dt = r["t"] - last_t if last_t else 0.0
            live = FLOOR <= y <= CEILING
            if live:
                targets.append(y)
            if live and last_y is not None and 0 < dt < 5 and FLOOR <= last_y <= CEILING:
                rate = (y - last_y) / dt
                rates.append(rate)
                for k, v in vals.items():
                    slopes.setdefault(k, []).append((v, rate))
            last_t, last_y = r["t"], y
            for k, v in vals.items():
                for tau in TAUS:
                    key = (k, tau)
                    if tau == 0:
                        x = v
                    else:
                        prev = state.get(key, v)
                        x = prev + (v - prev) * min(1.0, dt / tau)
                        state[key] = x
                    if live:
                        series.setdefault(key, []).append((x, y))
    n = len(targets)
    mean = sum(targets) / n
    scale = (sum((y - mean) ** 2 for y in targets) / n) ** 0.5
    table = []
    for (k, tau), pairs in series.items():
        if len(pairs) >= 0.95 * n:
            table.append(dict(reading=k, filter_s=tau, rmse_rpm=round(rmse_after_curve(pairs), 1)))
    table.sort(key=lambda r: r["rmse_rpm"])
    print(f"{logs} logs, {n} samples with the fan target between {FLOOR} and {CEILING} rpm. Target spread {scale:.1f} rpm.")
    print("best 20, any filter")
    for r in table[:20]:
        print(f"  {r['reading']:22} filter {r['filter_s']:3d} s  miss {r['rmse_rpm']:6.1f} rpm  ({r['rmse_rpm'] / scale:5.1%} of spread)")
    print("best 10 with no filter")
    for r in [r for r in table if r["filter_s"] == 0][:10]:
        print(f"  {r['reading']:22} miss {r['rmse_rpm']:6.1f} rpm  ({r['rmse_rpm'] / scale:5.1%} of spread)")
    for want in ("hid hottest die", "smc TVDG", "smc TCMb", "smc TVS1", "smc TF4p"):
        best = min((r for r in table if r["reading"] == want), key=lambda r: r["rmse_rpm"], default=None)
        if best:
            print(f"  {want:22} best at filter {best['filter_s']:3d} s  miss {best['rmse_rpm']:6.1f} rpm, rank {table.index(best) + 1} of {len(table)}")
    m = len(rates)
    rate_mean = sum(rates) / m
    rate_scale = (sum((y - rate_mean) ** 2 for y in rates) / m) ** 0.5
    slope_table = sorted((dict(reading=k, rmse_rpm_per_s=round(rmse_after_curve(v), 2)) for k, v in slopes.items()
                          if len(v) >= 0.95 * m), key=lambda r: r["rmse_rpm_per_s"])
    print(f"slope fit, {m} steps. The target changes by {rate_scale:.2f} rpm/s (rms).")
    for r in slope_table[:10]:
        print(f"  {r['reading']:22} miss {r['rmse_rpm_per_s']:6.2f} rpm/s  ({r['rmse_rpm_per_s'] / rate_scale:5.1%} of spread)")
    if out:
        Path(out).write_text(json.dumps(dict(floor_rpm=FLOOR, ceiling_rpm=CEILING, samples=n, logs=logs,
                                             target_spread_rpm=round(scale, 1), ranking=table[:200],
                                             slope_spread_rpm_per_s=round(rate_scale, 2), slope_ranking=slope_table[:100]), indent=1))
        print("wrote", out)
