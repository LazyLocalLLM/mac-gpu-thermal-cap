"""Draw one launch as stacked panels on one time axis: load, GPU power, hottest die sensor, fan target and,
with --samples, how fast prompts were read and replies written.

Shaded bands are two-second bins in which the GPU was capped for half the time or more. The dashed line is the first
capped sample. The fan panel carries the stock ceiling and the hardware maximum as dotted lines.

The speed panel is indexed, because prompt reading runs near 900 tokens a second and writing near 45. Each request is
compared with the first pass of the same prompt: 100 means as fast as when the Mac was cool. Reading speed is input
tokens over the engine's prefill seconds. Writing speed is the request's own decode figure.

Writes NAME.json (the plotted numbers), NAME.svg (static, for a README) and NAME.html (the same chart with hover).

Usage: python3 analysis/onset_figure.py SENSORS.jsonl --t0 EPOCH --out figures/NAME [--subtitle TEXT] [--span 300]
           [--samples SAMPLES.jsonl|requests.csv --prompt-key rep|prompt --prompts 6 --skip 1]
  --t0          epoch second to call time zero, normally the start of the first measured request
  --samples     one JSON row a request with t_start, t_end, engine_prefill_s, input_tokens and decode_tps
  --prompt-key  the field that names the prompt, so a request is compared with the same prompt's first pass
  --prompts     how many requests make the first pass
  --skip        leading rows to leave out, such as a warm-up
Standard library only.
"""
import csv
import gzip
import json
from pathlib import Path
import statistics
import sys

BIN = 2
BLUE, ORANGE = "#2a78d6", "#eb6834"
INK, MUTED, GRID, SURFACE = "#52514e", "#898781", "#e1e0d9", "#fcfcfb"
# title, [(key, colour, dash, label)], low, high, step, height, unit
PANELS = [("Load, GPU busy (%)", [("busy", BLUE, "", "")], 0, 100, 50, 90, "% busy"),
          ("GPU power (W)", [("watts", BLUE, "", "")], 0, 250, 50, 140, "W"),
          ("Hottest die sensor (°C)", [("die", BLUE, "", "")], 40, 90, 10, 140, "°C"),
          ("Fan target (rpm)", [("fan", BLUE, "", "")], 1000, 3750, 500, 160, "rpm")]
SPEED = ("Speed against the first pass of the same prompt (%)",
         [("read", BLUE, "", "reading the prompt (prefill)"), ("write", ORANGE, "6 4", "writing the reply (decode)")],
         70, 110, 10, 150, "%")
FAN_LINES = ((2500, "stock ceiling, 2,500 rpm"), (3625, "fan maximum, 3,625 rpm"))


def lines(path):
    if str(path).endswith(".csv"):                       # requests.csv from data/launches
        with open(path) as f:
            for r in csv.DictReader(f):
                yield {k: (float(v) if k not in ("output_matches_baseline",) and v not in ("", None) and v.replace(".", "", 1).replace("-", "", 1).replace("e", "", 1).isdigit() else v)
                       for k, v in r.items()}
        return
    opener = gzip.open if str(path).endswith(".gz") else open
    for line in opener(path, "rt", errors="replace"):
        try:
            yield json.loads(line)
        except ValueError:
            continue


def series(path, t0, span):
    bins, smc, onset = {}, {}, None
    for s in lines(path):
        cltm = s.get("gpu_states", {}).get("GPU_CLTM")
        if not s.get("dt") or not cltm:
            continue
        smc = s.get("smc", smc)
        t = s["t"] - t0
        capped = 1 - cltm.get("NO_CLTM", 0) / (sum(cltm.values()) or 1)
        if onset is None and t > 0 and capped > 0:
            onset = t
        if not -16 <= t <= span:
            continue
        state = s["gpu_states"]["GPUPH"]
        b = bins.setdefault(int(t // BIN) * BIN, dict(j=0.0, dt=0.0, cap=0.0, busy=0.0, die=[], fan=[]))
        b["j"] += s.get("energy", {}).get("GPU Energy [nJ]", 0) / 1e9
        b["dt"] += s["dt"]
        b["cap"] += capped * s["dt"]
        b["busy"] += (1 - state.get("OFF", 0) / (sum(state.values()) or 1)) * s["dt"]
        b["die"].append(max(v for k, v in s["temps"].items() if "tdie" in k))
        if "F0Tg" in smc:
            b["fan"].append(smc["F0Tg"])
    rows = [dict(t=k, watts=round(b["j"] / b["dt"]), die=round(max(b["die"]), 1),
                 fan=round(statistics.mean(b["fan"])) if b["fan"] else None, busy=round(100 * b["busy"] / b["dt"]),
                 capped=round(100 * b["cap"] / b["dt"])) for k, b in sorted(bins.items())]
    crossing = next((r["t"] for r in rows if r["t"] >= 0 and (r["fan"] or 0) >= 2365), None)
    return dict(bin_s=BIN, cap_onset_s=round(onset, 1) if onset is not None else None, fan_2365_rpm_s=crossing, rows=rows)


def speeds(path, t0, key, prompts, skip):
    reqs = [r for r in lines(path) if r.get("t_start") and r.get("engine_prefill_s") and r.get("decode_tps")][skip:]
    first = {r[key]: r for r in reqs[:prompts]}
    out = []
    for r in reqs:
        base = first[r[key]]
        read, write = r["input_tokens"] / r["engine_prefill_s"], r["decode_tps"]
        out.append(dict(start=round(r["t_start"] - t0, 1), end=round(r["t_end"] - t0, 1), read_tps=round(read, 1),
                        write_tps=round(write, 1),
                        read=round(100 * read / (base["input_tokens"] / base["engine_prefill_s"]), 1),
                        write=round(100 * write / base["decode_tps"], 1)))
    return out


def svg(data, subtitle, panels):
    rows, onset = data["rows"], data["cap_onset_s"]
    width, left, right = 900, 64, 24
    t_min, t_max = rows[0]["t"], rows[-1]["t"] + BIN
    x = lambda t: left + (t - t_min) / (t_max - t_min) * (width - left - right)
    out, top = [], 96
    for title, lines_, lo, hi, step, height, _ in panels:
        y = lambda v, top=top, lo=lo, hi=hi, height=height: top + height - (min(max(v, lo), hi) - lo) / (hi - lo) * height
        out.append(f'<text x="{left}" y="{top - 8}" font-size="13" fill="{INK}">{title}</text>')
        legend_x = left + 7.2 * len(title) + 18
        for key, colour, dash, label in lines_:
            if label:
                out.append(f'<line x1="{legend_x}" x2="{legend_x + 22}" y1="{top - 12}" y2="{top - 12}" stroke="{colour}" stroke-width="2" stroke-dasharray="{dash}"/>')
                out.append(f'<text x="{legend_x + 28}" y="{top - 8}" font-size="12" fill="{INK}">{label}</text>')
                legend_x += 40 + 6.6 * len(label)
        for r in rows:
            if r["capped"] >= 50:
                out.append(f'<rect x="{x(r["t"]):.1f}" y="{top}" width="{x(r["t"] + BIN) - x(r["t"]):.1f}" height="{height}" fill="#0b0b0b" opacity="0.08"/>')
        v = lo
        while v <= hi:
            out.append(f'<line x1="{left}" x2="{width - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{GRID}" stroke-width="1"/>')
            out.append(f'<text x="{left - 8}" y="{y(v) + 4:.1f}" font-size="11" fill="{MUTED}" text-anchor="end">{v:,}</text>')
            v += step
        for key, colour, dash, label in lines_:
            if key == "fan":
                for value, text in FAN_LINES:
                    below = value > 3000          # the top label would collide with the panel title, so it sits under its line
                    out.append(f'<line x1="{left}" x2="{width - right}" y1="{y(value):.1f}" y2="{y(value):.1f}" stroke="{INK}" stroke-width="1.5" stroke-dasharray="2 3"/>')
                    out.append(f'<text x="{left + 6}" y="{y(value) + (14 if below else -5):.1f}" font-size="11" fill="{INK}">{text}</text>')
            if key in ("read", "write"):          # one flat step a request, from its start to its end
                points = " ".join(f"{x(q['start']):.1f},{y(q[key]):.1f} {x(min(q['end'], t_max)):.1f},{y(q[key]):.1f}"
                                  for q in data["requests"] if q["start"] < t_max)
            else:
                points = " ".join(f"{x(r['t'] + BIN / 2):.1f},{y(r[key]):.1f}" for r in rows if r[key] is not None)
            out.append(f'<polyline points="{points}" fill="none" stroke="{colour}" stroke-width="2" stroke-linejoin="round" '
                       f'stroke-linecap="round" stroke-dasharray="{dash}"/>')
        if onset is not None:
            out.append(f'<line x1="{x(onset):.1f}" x2="{x(onset):.1f}" y1="{top}" y2="{top + height}" stroke="{INK}" stroke-width="1.5" stroke-dasharray="5 4"/>')
            if lines_[0][0] == "busy":
                out.append(f'<text x="{x(onset) - 6:.1f}" y="{top + height / 2 + 4:.1f}" font-size="12" fill="{INK}" text-anchor="end">throttling begins, {onset:.1f} s</text>')
        bottom = top + height
        top = bottom + 36
    tick = 0
    while tick <= t_max:
        out.append(f'<text x="{x(tick):.1f}" y="{bottom + 16}" font-size="11" fill="{MUTED}" text-anchor="middle">{tick}</text>')
        tick += 20
    out.append(f'<text x="{(left + width - right) / 2:.1f}" y="{bottom + 36}" font-size="12" fill="{MUTED}" text-anchor="middle">Seconds since the first request</text>')
    total = bottom + 50
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {total}" width="{width}" height="{total}" '
            f'font-family="-apple-system, Helvetica, Arial, sans-serif" role="img">'
            f'<title>Load, GPU power, die temperature, fan target and speed around the start of GPU throttling</title>'
            f'<rect width="{width}" height="{total}" fill="{SURFACE}"/>'
            f'<text x="{left}" y="26" font-size="16" font-weight="500" fill="#0b0b0b">One throttled launch: load, GPU power, die temperature, fan target and speed</text>'
            f'<text x="{left}" y="44" font-size="12" fill="{INK}">{subtitle}</text>'
            f'<text x="{left}" y="60" font-size="12" fill="{INK}">Two-second averages. Shaded: GPU throttled. Dashed: throttling begins.</text>')
    return head + "".join(out) + "</svg>"


HTML = """<!doctype html><meta charset="utf-8"><title>GPU throttling onset</title>
<body style="margin:24px auto;max-width:900px;font-family:-apple-system,Helvetica,Arial,sans-serif;background:#fcfcfb;color:#0b0b0b">
<h1 style="font-size:16px;font-weight:500;margin:0 0 4px">One throttled launch: load, GPU power, die temperature, fan target and speed</h1>
<p style="font-size:12px;color:#52514e;margin:0 0 12px">__SUBTITLE__ Two-second averages. Shaded: GPU throttled. Dashed line: throttling begins. Dotted lines: fan limits.</p>
<div id="panels"></div>
<p style="font-size:12px;color:#898781;text-align:center">Seconds since the first request</p>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>
<script>
const D=__DATA__, P=__PANELS__, ROWS=D.rows, REQ=D.requests||[], ONSET=D.cap_onset_s, B=D.bin_s, END=ROWS[ROWS.length-1].t+B;
const marks={id:'marks',beforeDatasetsDraw(c){const{ctx,chartArea:a,scales:{x,y}}=c;ctx.save();ctx.fillStyle='rgba(11,11,11,0.08)';
ROWS.forEach(r=>{if(r.capped>=50){const p=x.getPixelForValue(r.t);ctx.fillRect(p,a.top,x.getPixelForValue(r.t+B)-p,a.bottom-a.top);}});
ctx.strokeStyle='#52514e';ctx.lineWidth=1.5;ctx.setLineDash([2,3]);(c.options.plugins.marks.h||[]).forEach(v=>{const q=y.getPixelForValue(v);ctx.beginPath();ctx.moveTo(a.left,q);ctx.lineTo(a.right,q);ctx.stroke();});
if(ONSET!==null){ctx.setLineDash([5,4]);const p=x.getPixelForValue(ONSET);ctx.beginPath();ctx.moveTo(p,a.top);ctx.lineTo(p,a.bottom);ctx.stroke();}ctx.restore();}};
P.forEach((p,i)=>{const [title,lines,lo,hi,step,height,unit]=p;const box=document.getElementById('panels');
const legend=lines.filter(l=>l[3]).map(l=>'<span style="margin-left:14px"><span style="display:inline-block;width:22px;border-top:2px '+(l[2]?'dashed':'solid')+' '+l[1]+';vertical-align:middle"></span> '+l[3]+'</span>').join('');
box.insertAdjacentHTML('beforeend','<div style="font-size:13px;color:#52514e;margin:10px 0 2px">'+title+legend+'</div><div style="position:relative;height:'+height+'px"><canvas id="c'+i+'" role="img" aria-label="'+title+' over time"></canvas></div>');
const sets=lines.map(l=>{const key=l[0],req=key==='read'||key==='write';
const pts=req?REQ.filter(q=>q.start<END).flatMap(q=>[{x:q.start,y:q[key],abs:q[key+'_tps']},{x:Math.min(q.end,END),y:q[key],abs:q[key+'_tps']}]):ROWS.filter(r=>r[key]!==null).map(r=>({x:r.t+B/2,y:r[key],capped:r.capped}));
return {label:l[3]||title,data:pts,borderColor:l[1],borderDash:l[2]?l[2].split(' ').map(Number):[],borderWidth:2,pointRadius:0,pointHoverRadius:4,tension:0};});
new Chart(document.getElementById('c'+i),{type:'line',data:{datasets:sets},
options:{responsive:true,maintainAspectRatio:false,animation:false,interaction:{mode:'nearest',axis:'x',intersect:false},plugins:{legend:{display:false},marks:{h:lines[0][0]==='fan'?[2500,3625]:[]},
tooltip:{displayColors:lines.length>1,callbacks:{title:t=>Math.round(t[0].parsed.x)+' s',label:t=>(lines.length>1?t.dataset.label+': ':'')+t.parsed.y.toLocaleString()+' '+unit+(t.raw.abs?', '+t.raw.abs+' tokens/s':'')+(t.raw.capped>=50?', throttled':'')}}},
scales:{x:{type:'linear',min:ROWS[0].t,max:END,grid:{display:false},ticks:{display:i===P.length-1,stepSize:20,color:'#898781',font:{size:11}}},
y:{min:lo,max:hi,grid:{color:'#e1e0d9'},border:{display:false},ticks:{stepSize:step,color:'#898781',font:{size:11}},afterFit:s=>{s.width=56;}}}},plugins:[marks]});});
</script></body>
"""

if __name__ == "__main__":
    args = sys.argv[1:]
    take = lambda flag, default=None: args[args.index(flag) + 1] if flag in args else default
    out = Path(take("--out"))
    subtitle = take("--subtitle", "")
    t0 = float(take("--t0"))
    data = series(args[0], t0, float(take("--span", "284")))
    data["subtitle"] = subtitle
    panels = list(PANELS)
    if take("--samples"):
        data["requests"] = speeds(take("--samples"), t0, take("--prompt-key", "rep"), int(take("--prompts", "6")), int(take("--skip", "1")))
        panels.append(SPEED)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(data, separators=(",", ":")))
    out.with_suffix(".svg").write_text(svg(data, subtitle, panels))
    out.with_suffix(".html").write_text(HTML.replace("__SUBTITLE__", subtitle).replace("__DATA__", json.dumps(data, separators=(",", ":")))
                                        .replace("__PANELS__", json.dumps(panels)))
    print(f"cap onset {data['cap_onset_s']} s, fan target at 2,365 rpm or more from {data['fan_2365_rpm_s']} s, {len(data['rows'])} bins, "
          f"{len(data.get('requests', []))} requests")
    print("wrote", out.with_suffix(".json"), out.with_suffix(".svg"), out.with_suffix(".html"))
