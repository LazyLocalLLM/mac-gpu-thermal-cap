"""Draw the three share cards the write-up uses, as SVG, from the files in data/. Python 3.9, standard library only.

  prefill-speed-max-vs-stock.svg    prefill speed of each prompt in the 24-prompt workload on 1 Dec 2026, stock fans
                                    against fans held at 3,625 rpm, labelled with the medians after 240 s
  sensor-ranges-at-throttling.svg   what three temperature readings showed when throttling began, all 39 times
  throttling-odds-by-sensor.svg     the share of runs throttled once a reading hit its earliest warning signal

The earliest warning signal of a reading is onset_min in data/tables/sensor_rank.csv, the coolest value at which any of
the 39 throttling starts began. All 39 throttled runs reached it. breaks counts the uncapped runs that reached it too,
out of 35 with 60 s or more of load. So the share of runs throttled once a reading hits it is 39 / (39 + breaks).

Usage: python3 analysis/cards.py [--data data] [--out figures] [--png]
--png also writes PNGs with Quick Look and sips, which macOS ships.
"""
import csv
import gzip
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape

W, H = 1600, 900
SURFACE, INK, INK_2, MUTED, TRACK = "#14161F", "#F4F4F6", "#C5C9D6", "#8A90A2", "#2B3040"
BRAND, GREY, HUE, ACCENT = "#F5D600", "#8E93A3", "#F5D600", "#42FCF9"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'
THROTTLED, UNTHROTTLED = 39, 35          # runs behind sensor_rank.csv, see data/README.md
STOCK, MAX = "2026-12-01-1501-24x4K-stock", "2026-12-01-1522-24x4K-max"
PROMPT_TOKENS, LATE_S = 4096, 240


def text(x, y, body, size, fill=INK, weight=400, anchor="start"):
    return '<text x="{:.1f}" y="{:.1f}" font-size="{}" font-weight="{}" fill="{}" text-anchor="{}">{}</text>'.format(
        x, y, size, weight, fill, anchor, escape(str(body)))


def frame(title, subtitle, body, footnote):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {0} {1}" width="{0}" height="{1}" '
             "font-family='{2}' role=\"img\">".format(W, H, FONT),
             "<title>{}</title>".format(escape(title)),
             '<rect width="{}" height="{}" fill="{}"/>'.format(W, H, SURFACE),
             '<rect width="{}" height="10" fill="{}"/>'.format(W, BRAND),
             text(70, 110, title, 56, INK, 650), text(70, 162, subtitle, 30, INK_2)]
    parts.extend(body)
    parts.append(text(70, H - 52, footnote, 23, MUTED))
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def number(value):
    """One decimal under 1,000, so every value on a card reads to the same precision."""
    return "{:,.0f}".format(value) if value >= 1000 else "{:.1f}".format(value)


def load_launch(folder):
    """[(seconds since the first measured prompt, prefill tok/s, time to first token)] and the throttling start or None."""
    with open(folder / "requests.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["prompt"] == "-1", "expected the warm-up first in " + folder.name
    rows = rows[1:]
    assert all(int(r["input_tokens"]) == PROMPT_TOKENS and int(r["cached_tokens"]) == 0 for r in rows), folder.name
    assert all(r["output_matches_baseline"] == "True" for r in rows), folder.name
    t0 = float(rows[0]["t_start"])
    points = [(float(r["t_start"]) - t0, PROMPT_TOKENS / float(r["engine_prefill_s"]), float(r["ttft_s"])) for r in rows]
    onset = None
    with gzip.open(folder / "sensors.jsonl.gz", "rt") as f:
        for line in f:
            try:
                s = json.loads(line)
            except ValueError:
                continue
            c = s.get("gpu_states", {}).get("GPU_CLTM")
            if c and s["t"] > t0 and sum(c.values()) != c.get("NO_CLTM", 0):
                onset = s["t"] - t0
                break
    return points, onset


def prefill_card(data):
    stock, onset = load_launch(data / "launches" / STOCK)
    full, full_onset = load_launch(data / "launches" / MAX)
    assert onset is not None and full_onset is None, "expected throttling on stock fans and none on max fans"
    with open(data / "tables" / "launches.csv", newline="") as f:
        share = {r["label"]: float(r["capped"]) for r in csv.DictReader(f) if r["label"] in (STOCK, MAX)}
    late = lambda pts: [p for p in pts if p[0] >= LATE_S]  # noqa: E731
    stock_tps, full_tps = (statistics.median(p[1] for p in late(x)) for x in (stock, full))
    stock_ttft, full_ttft = (statistics.median(p[2] for p in late(x)) for x in (stock, full))
    gain = full_tps / stock_tps - 1

    left, right, top, bottom, lo, hi, t_max = 170, 1190, 270, 760, 600, 1000, 380
    x = lambda t: left + t / t_max * (right - left)  # noqa: E731
    y = lambda v: top + (hi - v) / (hi - lo) * (bottom - top)  # noqa: E731
    assert all(lo < p[1] < hi and p[0] < t_max for p in stock + full)
    body = [text(70, 228, "Prefill speed, tok/s", 24, MUTED)]
    for v in range(lo, hi + 1, 100):
        body.append('<line x1="{}" x2="{}" y1="{:.1f}" y2="{:.1f}" stroke="{}" stroke-width="2"/>'.format(
            left, right, y(v), y(v), TRACK))
        body.append(text(left - 18, y(v) + 8, "{:,}".format(v), 24, MUTED, 400, "end"))
    for minute in range(7):
        body.append(text(x(minute * 60), bottom + 42, "0" if minute == 0 else "{} min".format(minute), 24, MUTED, 400,
                         "middle"))
    minutes, seconds = divmod(round(onset), 60)
    body.append('<line x1="{0:.1f}" x2="{0:.1f}" y1="{1}" y2="{2}" stroke="{3}" stroke-width="2" '
                'stroke-dasharray="8 8"/>'.format(x(onset), top, bottom, MUTED))
    body.append(text(x(onset) + 14, top + 30, "macOS starts throttling the GPU, {} min {} s".format(minutes, seconds),
                     26, INK_2))
    for pts, colour, dash in ((stock, GREY, ' stroke-dasharray="16 10"'), (full, HUE, "")):
        path = " ".join("{:.1f},{:.1f}".format(x(t), y(s)) for t, s, _ in pts)
        body.append('<polyline points="{}" fill="none" stroke="{}" stroke-width="5" stroke-linejoin="round" '
                    'stroke-linecap="round"{}/>'.format(path, colour, dash))
        body.extend('<circle cx="{:.1f}" cy="{:.1f}" r="7" fill="{}" stroke="{}" stroke-width="3"/>'.format(
            x(t), y(s), colour, SURFACE) for t, s, _ in pts)
    ends = []
    for name, pts, tps, ttft in (("Max fans", full, full_tps, full_ttft), ("Stock fans", stock, stock_tps, stock_ttft)):
        end = y(pts[-1][1])
        ends.append(end)
        body.append(text(right + 28, end - 22, name, 30, INK, 650))
        body.append(text(right + 28, end + 18, "{} tok/s".format(number(tps)), 34, INK, 650))
        body.append(text(right + 28, end + 50, "{:.1f} s to first token".format(ttft), 24, INK_2))
    body.append(text(right + 28, (ends[0] + ends[1]) / 2 + 14, "+{:.1f}% faster".format(gain * 100), 40, ACCENT, 650))
    svg = frame("GLM-5.3 prefill speed, max fans vs stock fans",
                "Same 24 prompts of 4,096 tokens, back to back on a Mac Studio M5 Ultra. Higher is better.", body,
                "1 Dec 2026 · GLM-5.3 4-bit · GPU throttled {:.1f}% on stock fans, {:.1f}% on max · labels are medians "
                "after 4 min".format(share[STOCK] * 100, share[MAX] * 100))
    return svg, ["stock fans: throttled from {:.1f} s, {:.1f} tok/s and {:.3f} s to first token after 240 s".format(
                     onset, stock_tps, stock_ttft),
                 "max fans: never throttled, {:.1f} tok/s and {:.3f} s to first token after 240 s, {:+.1%}".format(
                     full_tps, full_ttft, gain)]


def sensor_rows(data):
    with open(data / "tables" / "sensor_rank.csv", newline="") as f:
        table = list(csv.DictReader(f))
    assert len(table) == 513, len(table)
    return {r["reading"]: r for r in table}, table


def ranges_card(data):
    found, table = sensor_rows(data)
    rows = (("hid hottest die", "Hottest die sensor", "the kind most temperature apps show", GREY),
            ("smc TVDG", "TVDG", "hidden SMC sensor, reads hottest", GREY),
            ("smc TVS1", "TVS1", "hidden SMC sensor, undocumented", HUE))
    assert found["smc TVS1"]["rank"] == "1"
    left, right, lo, hi, side, top, band, thick = 540, 1110, 40, 110, 1240, 300, 150, 44
    x = lambda c: left + (c - lo) / (hi - lo) * (right - left)  # noqa: E731
    bottom = top + band * len(rows) - 40
    body = [text(left, 250, "Reading when throttling started, °C", 24, MUTED), text(side, 250, "Rank as a clue", 24, MUTED)]
    for c in range(lo, hi + 1, 10):
        body.append('<line x1="{0:.1f}" x2="{0:.1f}" y1="{1}" y2="{2}" stroke="{3}" stroke-width="2"/>'.format(
            x(c), top - 20, bottom, TRACK))
        body.append(text(x(c), bottom + 38, str(c), 24, MUTED, 400, "middle"))
    lines = []
    for i, (key, name, note, fill) in enumerate(rows):
        r = found[key]
        low, high, point, mid = float(r["onset_min"]), float(r["onset_max"]), fill == HUE, top + i * band + thick / 2
        body.append(text(70, mid - 2, name, 32, INK, 650))
        body.append(text(70, mid + 32, note, 22, INK_2))
        body.append('<rect x="{:.1f}" y="{:.1f}" width="{:.1f}" height="{}" rx="8" fill="{}"/>'.format(
            x(low), mid - thick / 2, x(high) - x(low), thick, fill))
        body.append(text(x(low) - 12, mid + 9, "{:.1f}".format(low), 26, INK_2, 400, "end"))
        body.append(text(x(high) + 12, mid + 9, "{:.1f}".format(high), 26, INK if point else INK_2, 650 if point else 400))
        body.append(text(side, mid - 2, "#{} of {}".format(r["rank"], len(table)), 32, ACCENT if point else INK, 650))
        body.append(text(side, mid + 32, "{} false alarms".format(r["breaks"]), 22, INK_2))
        lines.append("{}: {:.1f} to {:.1f} °C, rank {}, {} false alarms".format(name, low, high, r["rank"], r["breaks"]))
    svg = frame("The best throttling clue is a cool, hidden sensor",
                "What each sensor read when macOS started throttling the GPU, all {} times.".format(THROTTLED), body,
                "90 sensor logs · false alarm = a run that hit the earliest warning signal and never throttled")
    return svg, lines


def odds_card(data):
    found, table = sensor_rows(data)
    picks = (("smc TVS1", "TVS1", "hidden SMC sensor"), ("smc TrDd", "TrDd", "hidden SMC, runner-up"),
             ("hid PMU tdie13", "PMU tdie13", "best of 14 die sensors"), ("hid hottest die", "Hottest die", "hottest of 14 dies"),
             ("smc TVDG", "TVDG", "hidden SMC, reads hottest"))
    assert found["smc TVS1"]["rank"] == "1" and found["smc TrDd"]["rank"] == "2"
    dies = [r for r in table if r["reading"].startswith("hid PMU tdie")]
    assert len(dies) == 14 and min(dies, key=lambda r: int(r["rank"]))["reading"] == "hid PMU tdie13"
    bars = []
    for key, name, note in picks:
        r = found[key]
        breaks = int(r["breaks"])
        assert 0 <= breaks <= UNTHROTTLED
        bars.append(dict(name=name, note=note, level=float(r["onset_min"]), rank=int(r["rank"]), breaks=breaks,
                         chance=THROTTLED / (THROTTLED + breaks)))
    bars.sort(key=lambda b: (-b["chance"], b["rank"]))
    base = THROTTLED / (THROTTLED + UNTHROTTLED)
    left, right, top, bottom, width = 150, 1530, 280, 690, 150
    y = lambda p: bottom - p * (bottom - top)  # noqa: E731
    slot = (right - left) / len(bars)
    body = [text(70, 228, "Chance of GPU throttling", 24, MUTED)]
    for p in (0, 0.25, 0.5, 0.75, 1):
        body.append('<line x1="{}" x2="{}" y1="{:.1f}" y2="{:.1f}" stroke="{}" stroke-width="2"/>'.format(
            left, right, y(p), y(p), TRACK))
        body.append(text(left - 18, y(p) + 8, "{:.0f}%".format(p * 100), 24, MUTED, 400, "end"))
    lines = []
    for i, b in enumerate(bars):
        point, cx = i == 0, left + slot * i + slot / 2
        x0, top_y, r = cx - width / 2, y(b["chance"]), 8
        body.append('<path d="M{0:.1f},{1:.1f} V{2:.1f} A{3},{3} 0 0 1 {4:.1f},{5:.1f} H{6:.1f} A{3},{3} 0 0 1 {7:.1f},{2:.1f} '
                    'V{1:.1f} Z" fill="{8}"/>'.format(x0, bottom, top_y + r, r, x0 + r, top_y, x0 + width - r, x0 + width,
                                                       HUE if point else GREY))
        body.append(text(cx, top_y - 16, "{:.1f}%".format(b["chance"] * 100), 34 if point else 30, INK if point else INK_2,
                         650 if point else 400, "middle"))
        body.append(text(cx, bottom + 40, b["name"], 28, INK, 650, "middle"))
        body.append(text(cx, bottom + 70, "warns at {:.1f} °C".format(b["level"]), 22, INK_2, 400, "middle"))
        body.append(text(cx, bottom + 98, b["note"], 22, MUTED, 400, "middle"))
        lines.append("{}: {} of {} runs that reached {:.1f} °C were throttled, {:.1f}%".format(
            b["name"], THROTTLED, THROTTLED + b["breaks"], b["level"], b["chance"] * 100))
    body.append('<line x1="{}" x2="{}" y1="{:.1f}" y2="{:.1f}" stroke="{}" stroke-width="3" stroke-dasharray="12 8"/>'.format(
        left, right, y(base), y(base), INK_2))
    body.append('<line x1="{}" x2="{}" y1="221" y2="221" stroke="{}" stroke-width="3" stroke-dasharray="12 8"/>'.format(
        right - 356, right - 306, INK_2))
    body.append(text(right, 228, "all {} runs, no sensor: {:.1f}%".format(THROTTLED + UNTHROTTLED, base * 100), 24, INK_2,
                     400, "end"))
    svg = frame("Which sensor best predicts GPU throttling?",
                "Share of runs throttled once a sensor hit its earliest warning signal.", body,
                "Earliest warning signal = coolest reading at which any of {} throttling events began · {} runs, one M5 "
                "Ultra".format(THROTTLED, THROTTLED + UNTHROTTLED))
    return svg, lines + ["all runs: {} of {} throttled, {:.1f}%".format(THROTTLED, THROTTLED + UNTHROTTLED, base * 100)]


def to_png(svg_path, png_path):
    """Quick Look draws a square thumbnail, so the card is centred on a square first and cropped back with sips."""
    with tempfile.TemporaryDirectory() as tmp:
        svg = Path(svg_path).read_text(encoding="utf-8")
        inner = svg[svg.index("<svg"):].replace("<svg ", '<svg x="0" y="{}" '.format((W - H) // 2), 1)
        square = Path(tmp) / "card.svg"
        square.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {0} {0}" width="{0}" height="{0}">'
                          '<rect width="{0}" height="{0}" fill="{1}"/>{2}</svg>\n'.format(W, SURFACE, inner), encoding="utf-8")
        subprocess.run(["qlmanage", "-t", "-s", str(W), "-o", tmp, str(square)], check=True, capture_output=True, timeout=120)
        subprocess.run(["sips", "-c", str(H), str(W), str(Path(tmp) / "card.svg.png"), "--out", str(png_path)], check=True,
                       capture_output=True, timeout=120)


def main():
    args = sys.argv[1:]
    data = Path(args[args.index("--data") + 1]) if "--data" in args else Path(__file__).resolve().parent.parent / "data"
    out = Path(args[args.index("--out") + 1]) if "--out" in args else Path(__file__).resolve().parent.parent / "figures"
    out.mkdir(parents=True, exist_ok=True)
    for name, build in (("prefill-speed-max-vs-stock", prefill_card), ("sensor-ranges-at-throttling", ranges_card),
                        ("throttling-odds-by-sensor", odds_card)):
        svg, lines = build(data)
        (out / (name + ".svg")).write_text(svg, encoding="utf-8")
        if "--png" in args:
            if not (shutil.which("qlmanage") and shutil.which("sips")):
                raise SystemExit("--png needs qlmanage and sips, which only macOS has")
            to_png(out / (name + ".svg"), out / (name + ".png"))
        print(name)
        for line in lines:
            print("  " + line)


if __name__ == "__main__":
    main()
