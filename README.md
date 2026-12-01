# On an M5 Ultra Mac Studio, macOS throttles the GPU about two minutes into heavy work. Holding the fans at maximum removes most or all of the throttling.

Late in a sustained run of prompts, prompt reading took **15.7% to 25.5% less time** with both fans held at 3,625 rpm, on the same Mac, model and prompts. That is 18.7% to 34.1% faster. On stock settings the fans stop at 2,500 rpm, 69.0% of what they can do.

This repository holds the evidence. To find out whether your own Mac is affected, give the read-only prompt in [CHECK_YOUR_MAC.md](CHECK_YOUR_MAC.md) to an AI coding assistant. One Mac Studio, M5 Ultra with an 80-core GPU and 512 GB, macOS 27.2.1 (26B131), 25 Nov to 1 Dec 2026.

![Prefill speed of the same 24 prompts on max fans and on stock fans](figures/prefill-speed-max-vs-stock.svg)

## What happens

ELI5: Ask the Mac for heavy GPU work and keep asking. For about two minutes it runs flat out. The fans speed up as it warms. When the fans reach the most macOS will let them do, macOS turns the GPU down instead, and keeps it down for as long as the work goes on.

![One throttled launch: GPU load, GPU power, hottest die, fan target and speed](figures/throttling-onset-24-requests.png)

[Watch the same run as a 12 s video](figures/throttling-onset-24-requests.mp4), played at 60 times speed. The numbers behind both are in [throttling-onset-24-requests-speed.json](figures/throttling-onset-24-requests-speed.json), and [the interactive version](figures/throttling-onset-24-requests-speed.html) shows them on hover once downloaded.

- **When.** Of 26 logged launches with more than 110 s of load, 22 were throttled. Throttling began a median 128.7 s after load began, range 109.7 to 180.7 s. No launch was throttled before 109.7 s. 16 further launches had under 66 s of load and none was throttled. 29 Nov 2026, stock fans. [onsets.json](data/tables/onsets.json)
- **Same prompt, two speeds.** One 4,096-token prompt took 4.500 s as the 6th request and 5.395 s as the 24th, in one run of 24 requests sent back to back. That is 19.9% longer, (5.395 − 4.500) ÷ 4.500. The reply was the same token for token. [requests.csv](data/launches/2026-11-29-0417-24x4K-stock/requests.csv)
- **Power.** In that run the GPU drew a median 237.1 W while reading prompts 1 to 9 and 133.8 W while reading prompts 20 to 24, over samples wholly inside prompt reading. `analysis/cap_report.py` prints both. [sensors.jsonl.gz](data/launches/2026-11-29-0417-24x4K-stock/sensors.jsonl.gz)
- **Prompt reading pays, replies mostly do not.** Reading a prompt draws about 230 W and hits the ceiling. Writing a reply draws about 105 W and mostly fits under it. In that run, reading fell to 83.4% of its first-pass speed and writing stayed within 2%. [chart data](figures/throttling-onset-24-requests-speed.json)
- **Why benchmarks miss it.** Short benchmarks finish before 110 s. In 103 runs of six prompts each, 26 had a slow sixth request, one had a slow fifth, and none had a slow request in positions one to four. A request counts as slow at more than 10% over the median of the run's first four. [slow_requests.json](data/tables/slow_requests.json)

## How we know it is macOS and the fans

ELI5: Apple does not document what makes macOS throttle the GPU. So we logged every sensor we could read and looked for a trip wire. A trip wire reads about the same value every time throttling starts, and never reaches that value in a run that does not throttle. The die temperature that most apps show failed both tests. A cool, undocumented sensor passed best. The fans gave the other clue. Throttling came a few seconds after the fans neared the most macOS allows, and holding them faster removed most or all of it.

- **macOS names it.** The IOReport channel Apple calls "CLTM-induced GPU Performance States" (`GPU_CLTM`) reads `NO_CLTM` until throttling begins, then names the step the GPU is held to. The top step is P13. Throttled runs were held as low as P7 for 1% of the time or more, and touched P3.
- **The GPU never asked to slow down.** Its own request channel (`BSTGPUPH`) read P13 in 602 of 602 busy samples of the run above, before and during throttling. The slowdown came from macOS overruling it.
- **Two tests for a trip wire.** 513 temperature readings were scored over 90 sensor logs. 39 runs throttled after a clean start and 35 ran 60 s or more without throttling. A reading's range is what it showed in the 15 s before each of the 39 starts. A false alarm is an unthrottled run that reached the bottom of that range. [sensor_rank.csv](data/tables/sensor_rank.csv)
- **The hottest die sensor fails both.** It read anywhere from 74.3 to 96.0 °C when throttling began. 26 of the 35 unthrottled runs passed 74.3 °C, and one reached 89.8 °C. The 14 HID die sensors ranked #165 to #302 of 513, and the hottest of them at each moment ranked #303.
- **`TVS1` passes best.** It read 48.0 to 51.1 °C all 39 times throttling began, and ranked #1. 8 of the 35 unthrottled runs reached 48.0 °C, all on stock fans and each ending within about two minutes of load. None did with the fans forced faster. What `TVS1` measures is not documented. It may only rise alongside whatever macOS acts on, so this shows it is the best warning, not that it causes throttling.
- **The earliest warning signal.** That is the coolest reading at which any throttling began. Once `TVS1` reached its signal of 48.0 °C, 39 of 47 runs were throttled, 83.0%. For the hottest die sensor at 74.3 °C it was 39 of 65, 60.0%. `TVDG` reached its signal of 80.4 °C in all 74 runs, so its 39 of 74, 52.7%, is no better than knowing nothing. `TVS1`'s 83.0% is a floor, because its 8 misses were short runs.
- **The hottest sensors are hidden.** SMC sensors such as `TVDG` read about 10 °C above the die sensors most apps show, 98.8 against 88.6 °C in the run above.
- **The fans were the other clue.** In a separate timing test over 495 readings on 29 Nov 2026, the fan target was first. Throttling came a median 5.6 s after the fan target first reached 2,365 rpm, range 0.8 to 20.7 s, in 22 of 22 throttled launches. [lag_rank.txt](data/tables/lag_rank.txt)
- **Crossing that line did not always mean throttling.** Four unthrottled launches also crossed 2,365 rpm, and their load ended 0 to 3.3 s later. The fans report their speed only every 2 s in these logs, so lags under 2 s are approximate.
- **The fans stop at 69.0% of their speed.** macOS never asked for more than 2,500 rpm in any stock run here. The fans report a maximum of 3,625 rpm, and 2,500 ÷ 3,625 = 69.0%.
- **No High Power Mode here.** Apple says High Power Mode lets the fans run faster and lists the Mac Studio introduced in 2026. This Mac offers only Low Power Mode, checked on macOS 27.2.1 on 29 Nov 2026. [Apple Support 101613](https://support.apple.com/101613)

![What three sensors read each time throttling began](figures/sensor-ranges-at-throttling.svg)

![Share of runs throttled once each sensor hit its earliest warning signal](figures/throttling-odds-by-sensor.svg)

## Max fans against stock fans

ELI5: If macOS throttles the GPU because the fans stop at 2,500 rpm, let the fans go higher. We held both fans at 3,625 rpm with a private tool while the work ran, and handed them back to macOS afterwards. On a cool night throttling disappeared. On a warmer afternoon it nearly disappeared.

- **We do not ship the fan tool.** Writing fan settings needs administrator rights, and a mistake there could harm a Mac. This repository gives the evidence and a read-only way to check your own Mac.

| Workload | Day | Throttled, stock fans | Throttled, max fans | Late 4K prompt, stock (s) | Late 4K prompt, max (s) |
|---|---|---:|---:|---:|---:|
| 24 prompts of 4,096 tokens | 30 Nov, night | 27.3% | 0.0% | 5.3375 | 4.4983 |
| Mixed, 15,360 and 64,512 tokens, then 4,096 | 30 Nov, night | 59.9% | 0.0% | 5.4437 | 4.4941 |
| One 261,120-token prompt, then 4,096 | 30 Nov, night | 54.9% | 0.0% | 5.4027 | 4.4954 |
| 24 prompts of 4,096 tokens | 1 Dec, afternoon | 41.2% | 0.0% | 5.4182 | 4.5020 |
| Mixed, 15,360 and 64,512 tokens, then 4,096 | 1 Dec, afternoon | 75.3% | 5.0% | 6.1691 | 4.5987 |
| One 261,120-token prompt, then 4,096 | 1 Dec, afternoon | 79.4% | 1.1% | 6.1105 | 4.6031 |

- **Throttled time.** 27.3% to 79.4% on stock fans, 0.0% to 5.0% on max fans. [launches.csv](data/tables/launches.csv)
- **Late prompts.** 15.7% to 25.5% less time on max fans, from (5.3375 − 4.4983) ÷ 5.3375 = 15.7% to (6.1691 − 4.5987) ÷ 6.1691 = 25.5%. In tokens a second that is 18.7% to 34.1% more, from 5.3375 ÷ 4.4983 = 1.187 to 6.1691 ÷ 4.5987 = 1.341. "Late 4K prompt" is the median of the last six 4,096-token prompts in a run.
- **Long prompt.** The 261,120-token prompt read 3.6% faster at night, 498.8 against 481.6 tokens a second, and 7.2% faster in the afternoon, 492.6 against 459.6.
- **The pass rule was written before the night test.** Five checks. The fans held their forced speed, at most 1.0% of samples were throttled, thermal pressure stayed at 0, late prompts ran within 3.0% of early ones, and replies did not change. All five passed in all three workloads.
- **Max fans were not always enough.** In the afternoon, two runs at max fans were still throttled late and lightly, 5.0% of the time from 378.0 s and 1.1% from 611.1 s. The night before, the same workloads had none. The afternoon runs were warmer from the start, used a different GPU memory setting (`iogpu.wired_limit_mb` 480000 against 0) and ran nine in a row. We have not separated those three.
- **Replies were unchanged** in every run with a baseline to compare against.
- **One run per cell.** Each row is one run on each side, with no repeats.

## Which setups are affected

ELI5: Throttling takes watts away from the GPU, and prompt speed falls in step. So it matters most for software that drives the GPU hard for minutes at a time. The same model can be affected on one engine and not on another.

![Prefill speed with the fans held faster and on stock settings, six setups](figures/prefill-fans-by-setup.png)

The chart shows median prompt speed for prompts of 3,299 to 5,463 tokens that began 240 s or more into a run. Its labels say "capped", which means throttled. [prefill_fans_by_setup.csv](data/tables/prefill_fans_by_setup.csv)

The table below covers every prompt size that began that late, so its GPU power differs a little from the chart's. Prompts that began 240 s or more into a run, stock fans against forced fans, same prompts. [model_gains_late.csv](data/tables/model_gains_late.csv)

| Setup | GPU power wanted (W) | GPU power kept on stock fans (W) | Prompt speed lost on stock fans |
|---|---:|---:|---:|
| Full GLM-5.3 4-bit, a tuned TensorFold-based engine | 223.9 to 229.2 | 126.2 to 137.3 | 15.6% to 17.8% |
| Qwen3.8 27B 4-bit, TensorFold | 211.8 | 150.0 | 8.7% |
| Full Hy4 oQ4h, oMLX 0.8.4 | 156.1 | 112.7 | 8.6% |
| DeepSeek V4.1 Flash, TensorFold 1.3.4 | 178.0 to 180.9 | 171.5 to 174.5 | 1.5% to 2.4% |
| GLM-5.3 Flash 4-bit, TensorFold 1.3.7 | 148.5 to 149.1 | 144.7 to 148.5 | none |
| Full GLM-5.3 4-bit, oMLX 0.8.3 | 128.2 | 129.7 | none |

- **Qwen3.8 Flash Next, TensorFold** is the seventh setup. Its runs ended before 240 s, so it has no row here. It lost 1.0% at most at any prompt size.
- **One rule fits all seven setups.** Prompt speed lost is 0.38 times the share of GPU power lost, correlation 0.98, over the 24 groups of prompts that were throttled 5% of the time or more. [model_gains_by_size.csv](data/tables/model_gains_by_size.csv)
- **It is the engine.** The same GLM-5.3 weights want 227 W on the tuned engine and 128 W on oMLX 0.8.3. Only the first is held back. The two runs also differ in test harness and window size.
- **Busy is not the same as working hard.** During 500K-token prompts, DeepSeek V4.1 Flash drew 177.0 W at 99.7% GPU busy and GLM-5.3 Flash drew 153.3 W at 99.8%. The tuned GLM-5.3 engine drew 228.3 W with the fans held faster, at 98.0% to 99.6% busy. The gap is 228.3 − 177.0 = 51.3 W to 228.3 − 153.3 = 75.0 W. Whether faster kernels could use it is not known. [model_gains_by_size.csv](data/tables/model_gains_by_size.csv), [prefill_fans_by_setup.csv](data/tables/prefill_fans_by_setup.csv), [gpu_utilisation.csv](data/tables/gpu_utilisation.csv)
- **Not a clean line.** Hy4 lost 8.6% at 156.1 W while DeepSeek lost 2.4% at 180.9 W. We cannot explain that gap yet.

## Check your own Mac

ELI5: Paste one prompt into an AI coding assistant. It writes a small read-only logger and shows you the source first. Run it during your usual heavy GPU work, and it tells you whether macOS throttled your GPU, when, and what the fans were doing. The prompt forbids passwords and any change to your Mac. Your assistant writes the code, so read it first.

- **The prompt** is in [CHECK_YOUR_MAC.md](CHECK_YOUR_MAC.md). It forbids `sudo`, fan writes and every AppleSMC command except the three reads. Its verdict CAPPED means throttled.
- **Read the source it shows you** before you build it.
- **Give it time.** Throttling needs about two minutes of continuous heavy work, and the checker calls anything under 240 s too short.
- **Please share your summary block**, especially from other Macs. Every result here is from one machine.

**The logger behind these logs.** [tools/sensors.c](tools/sensors.c) recorded every log in [data/launches](data/launches). It only reads. IOReport GPU states and energy, macOS thermal pressure and the HID die sensors twice a second, and every SMC temperature and the fans every 2 s. `make` builds it with the Xcode command line tools. `python3 analysis/cap_report.py LOG` reads any of its logs.

## What we do not know

- **What `TVS1` measures**, and whether it causes throttling or only tracks it.
- **Why two afternoon runs were throttled at max fans** and the night runs were not. Room temperature was never measured.
- **The quietest fan speed that prevents throttling** for each setup.
- **Other Macs and other macOS versions.**
- **Hours of load.** The longest run with forced fans was 642 s.
- **Whether off-the-shelf fan apps** give the same result.
- **Why a light load does not trip it.** A synthetic compute load at 132 W pushed the fan target past 2,365 rpm for 47 s and was never throttled, with the die at 62 °C or below. So the fan limit alone is not enough. Heat from heavy, memory-bound work seems to matter too. That log is not shipped.
- **Which reading drives the fans.** No single one of 523 readings explains the fan target. [fan_curve.json](data/tables/fan_curve.json)

## Evidence for engineers

ELI5: We found what comes just before macOS throttles the GPU, not what makes it throttle. This section lists every run and table we have, so the next engineer, at Apple or anywhere, can start where we stopped. The engine and prompts are private, so the runs cannot be repeated exactly. Any heavy GPU work held for a few minutes should show the same behaviour.

**The 19 runs in data/launches**

| Run | Workload | Fans | Throttled | Throttling began (s) | `iogpu.wired_limit_mb` | Note |
|---|---|---|---:|---:|---:|---|
| [2026-11-29-0237-24x4K-stock](data/launches/2026-11-29-0237-24x4K-stock) | 24 prompts of 4,096 tokens | stock | not logged | not logged | not recorded | First run. The logger did not read `GPU_CLTM` yet. Late prompts still slowed from 4.494 to 5.425 s. |
| [2026-11-29-0417-24x4K-stock](data/launches/2026-11-29-0417-24x4K-stock) | 24 prompts of 4,096 tokens | stock | 23.5% | 141.9 | not recorded | The run in the one-run chart and video. |
| [2026-11-29-0500-mixed-stock](data/launches/2026-11-29-0500-mixed-stock) | Mixed | stock | 63.5% | 152.1 | not recorded |  |
| [2026-11-29-1001-long-stock](data/launches/2026-11-29-1001-long-stock) | One 261,120-token prompt | stock | 78.8% | 114.2 | 0 |  |
| [2026-11-30-2246-24x4K-max](data/launches/2026-11-30-2246-24x4K-max) | 24 prompts of 4,096 tokens | max | 0.0% | none | 0 |  |
| [2026-11-30-2256-mixed-max](data/launches/2026-11-30-2256-mixed-max) | Mixed | max | 0.0% | none | 0 |  |
| [2026-11-30-2311-long-max](data/launches/2026-11-30-2311-long-max) | One 261,120-token prompt | max | 0.0% | none | 0 |  |
| [2026-11-30-2328-24x4K-stock](data/launches/2026-11-30-2328-24x4K-stock) | 24 prompts of 4,096 tokens | stock | 27.3% | 126.2 | 0 |  |
| [2026-11-30-2340-mixed-stock](data/launches/2026-11-30-2340-mixed-stock) | Mixed | stock | 59.9% | 120.9 | 0 |  |
| [2026-11-30-2354-long-stock](data/launches/2026-11-30-2354-long-stock) | One 261,120-token prompt | stock | 54.9% | 123.7 | 0 |  |
| [2026-12-01-1501-24x4K-stock](data/launches/2026-12-01-1501-24x4K-stock) | 24 prompts of 4,096 tokens | stock | 41.2% | 112.6 | 480,000 |  |
| [2026-12-01-1511-24x4K-adapt](data/launches/2026-12-01-1511-24x4K-adapt) | 24 prompts of 4,096 tokens | fan curve, not covered here | 0.0% | none | 480,000 |  |
| [2026-12-01-1522-24x4K-max](data/launches/2026-12-01-1522-24x4K-max) | 24 prompts of 4,096 tokens | max | 0.0% | none | 480,000 |  |
| [2026-12-01-1534-mixed-adapt](data/launches/2026-12-01-1534-mixed-adapt) | Mixed | fan curve, not covered here | 4.4% | 411.9 | 480,000 |  |
| [2026-12-01-1550-mixed-max](data/launches/2026-12-01-1550-mixed-max) | Mixed | max | 5.0% | 378.0 | 480,000 | Throttled late despite max fans. |
| [2026-12-01-1606-mixed-stock](data/launches/2026-12-01-1606-mixed-stock) | Mixed | stock | 75.3% | 114.9 | 480,000 | Held as low as P7. |
| [2026-12-01-1622-long-max](data/launches/2026-12-01-1622-long-max) | One 261,120-token prompt | max | 1.1% | 611.1 | 480,000 | Throttled late despite max fans. |
| [2026-12-01-1639-long-stock](data/launches/2026-12-01-1639-long-stock) | One 261,120-token prompt | stock | 79.4% | 113.5 | 480,000 |  |
| [2026-12-01-1656-long-adapt](data/launches/2026-12-01-1656-long-adapt) | One 261,120-token prompt | fan curve, not covered here | 0.0% | none | 480,000 |  |

- **Each folder** holds the sensor log as recorded (gzipped JSON lines), the request timings with reply text removed, and a short `launch.json`. The first request of each run is a warm-up and is left out of every statistic. Column guides are in [data/README.md](data/README.md). The data says "capped" after the channel's own name, and this write-up says throttled.
- **Workloads.** The 24-prompt runs send 24 prompts of 4,096 tokens back to back with 512-token replies. Mixed is four 15,360-token and two 64,512-token prompts, then nine of 4,096 tokens. The long runs read one 261,120-token prompt in a 262,144-token window, then six of 4,096 tokens.
- **Fan-curve runs.** The three runs marked "fan curve" used a private fan setting this write-up does not cover. They are kept so the data is complete.

**What each log records**

- **Throttling.** IOReport `GPU_CLTM` ("CLTM-induced GPU Performance States"), the time spent at each step, with `NO_CLTM` when not throttled. Twice a second.
- **What the GPU asked for and what it got.** `BSTGPUPH` and `GPUPH`, the time spent at each step. Twice a second.
- **GPU power.** IOReport "GPU Energy" over each sample. Twice a second.
- **Thermal pressure.** macOS's own level, 0 to 2. Twice a second.
- **Temperatures.** 93 HID sensors twice a second. Every SMC float key starting with T every 2 s, including the undocumented `TVS1` and `TVDG`.
- **Fans and power keys.** Every SMC float key starting with F or P every 2 s, including fan actual and target speeds, the 3,625 rpm maximum, and the undocumented `PD0R`.
- **Requests.** The engine's prompt-reading time, time to first token, decode speed, and whether each reply matched a frozen baseline token for token.

**Derived tables in data/tables**

- **[launches.csv](data/tables/launches.csv)** has one row per run above.
- **[onsets.json](data/tables/onsets.json)** gives when throttling began in 42 stock-fan runs on 29 Nov 2026, and every reading at that moment.
- **[sensor_rank.csv](data/tables/sensor_rank.csv)** scores 513 temperature readings as trip wires over 90 logs, with each one's earliest warning signal.
- **[lag_rank.txt](data/tables/lag_rank.txt)** ranks 495 readings by how steadily throttling followed them. The fan target came first.
- **[fan_curve.json](data/tables/fan_curve.json)** shows that no single reading of 523 explains the fan target.
- **[model_gains_late.csv](data/tables/model_gains_late.csv)** and **[model_gains_by_size.csv](data/tables/model_gains_by_size.csv)** compare the same prompts on stock and forced fans across seven setups, with GPU watts and busy share.
- **[prefill_fans_by_setup.csv](data/tables/prefill_fans_by_setup.csv)** is the data behind the six-setup chart.
- **[gpu_utilisation.csv](data/tables/gpu_utilisation.csv)** is the GPU driver's own busy percentage for the 1 Dec runs.
- **[slow_requests.json](data/tables/slow_requests.json)** is the slow-sixth-request scan over 126 runs.

**Tools in this repository**

- **[tools/sensors.c](tools/sensors.c)** is the read-only logger that wrote every log. `make` builds it.
- **[analysis/cap_report.py](analysis/cap_report.py)** reads one log and reports whether and when the GPU was throttled, how deep, GPU power before and after, and the fans.
- **[analysis/summarise.py](analysis/summarise.py)** rebuilds launches.csv from data/launches.
- **[analysis/onset_figure.py](analysis/onset_figure.py)** and **[analysis/cards.py](analysis/cards.py)** draw the throttling-onset figure and the three charts from the shipped data.
- **[analysis/onsets.py](analysis/onsets.py)**, **[analysis/lag_rank.py](analysis/lag_rank.py)** and **[analysis/fan_curve.py](analysis/fan_curve.py)** made onsets.json, lag_rank.txt and fan_curve.json. They need the raw logs, and most of those are not shipped.

**Limits**

- **Not shipped.** The raw logs behind onsets.json, the two rankings and the model tables, apart from the 19 runs above. The derived tables are here in full.
- **One machine.** Mac Studio (Mac17,15), M5 Ultra, 80-core GPU, 512 GB, macOS 27.2.1 (26B131). Greedy decoding, one request at a time, no cached tokens.
- **Start temperature.** Every run except the first, on 29 Nov at 02:37, waited until the hottest die sensor read 42 °C or below before its first request. The model load then warmed the chip, so the onset table records 44.3 to 45.1 °C at the first loaded sample for most runs.
- **The engine and prompts are not public.** The tuned GLM-5.3 engine is our own build, and the prompts are code excerpts. Others can study the logs, not rerun the workload. The open questions are under [What we do not know](#what-we-do-not-know).

## Licence

Apache-2.0. See [LICENSE](LICENSE).
