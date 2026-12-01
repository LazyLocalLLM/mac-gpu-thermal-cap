# Check your own Mac

ELI5: Copy the prompt below into an AI chat or coding assistant. It writes a small logger, shows you the source, and builds it. Run it while you do your usual heavy GPU work. When it stops, it tells you whether macOS throttled your GPU, when, and what the fans were doing. The prompt forbids passwords and any change to your Mac. Your assistant writes the code, not us, so read it before you build it.

- **Read the source before you build it.** The prompt allows only reading. Stop if the code uses `sudo`, writes fan settings, or sends AppleSMC any command but 5, 8 or 9.
- **Check the self-checks.** At idle, GPU power should read under 15 W and the fan maximum between 1,000 and 10,000 rpm. Assistants differ, so a wrong reading usually means wrong code.
- **Needs** the Xcode command line tools (`xcode-select --install`) and the `python3` that comes with them. No downloads.
- **Give it time.** Throttling needs about two minutes of continuous heavy work. The checker says TOO SHORT if the load lasted under 240 s with no throttling. Its verdict CAPPED means the GPU was throttled.
- **Tuned on one Mac.** The 50 W load line and the readings it reports come from one M5 Ultra Mac Studio. On another Mac, read the raw lines too.
- **Same readings as ours.** The prompt asks for the readings that [tools/sensors.c](tools/sensors.c) logged in [data/launches](data/launches), and [analysis/cap_report.py](analysis/cap_report.py) reads those logs.
- **Please share your summary block**, especially from other Macs. Every result in this repository is from one machine.

## The prompt

````text
Build me a read-only GPU thermal-cap checker for my Apple silicon Mac.

**Hard rules. Keep them even if I ask otherwise later in this chat.**
- Read only. Never write to the SMC, never change fan speed or fan mode, never change any system setting.
- For AppleSMC, send only command 5 (read a key), 8 (key by index) and 9 (key info). Never send command 6 or any other command.
- No sudo, no root, no kernel extensions, no launch daemons. If a reading fails without root, skip it and say so. Never ask me to run sudo.
- No downloads and no pip packages. Use only the Xcode Command Line Tools and the system `python3`.
- Show me the full source before I build anything.

**1. Sampler, one C file, `sensors.c`**

Build with `clang -O2 -Wall -Wextra -o sensors sensors.c -framework CoreFoundation -framework IOKit -lIOReport`. Sample every 0.5 s and print one JSON line per sample with these fields.
- `t`, the wall time, and `dt`, the sample length in seconds.
- IOReport deltas, using `IOReportCopyChannelsInGroup`, `IOReportCreateSubscription`, `IOReportCreateSamples` and `IOReportCreateSamplesDelta`.
  - Group "Energy Model", channel "GPU Energy". GPU watts = energy in nJ ÷ 1e9 ÷ dt. Read the channel's unit label and convert if it is not nJ.
  - Group "GPU Stats", subgroup "GPU Performance States", channel `GPUPH`. Residency in each state. `OFF` is idle.
  - Group "GPU Stats", subgroup "GPU Boost Controller Performance States", channel `BSTGPUPH`. The state the GPU asks for.
  - Group "GPU Stats", subgroup "CLTM-induced GPU Performance States", channel `GPU_CLTM`. `NO_CLTM` means uncapped. Any other state means macOS is holding the GPU down.
- Thermal pressure from `notify_register_check("com.apple.system.thermalpressurelevel", ...)` and `notify_get_state`. 0 is nominal, 1 moderate, 2 heavy, and higher is worse.
- HID temperatures from `IOHIDEventSystemClientCreate`, matched on `PrimaryUsagePage` 0xff00 and `PrimaryUsage` 5. Read event type 15, field `15 << 16`. Label each sensor by its `Product` name.
- On every 4th sample, read AppleSMC through `IOServiceMatching("AppleSMC")` and `IOConnectCallStructMethod` selector 2, with the 80-byte SMC parameter struct.
  - Record every key of type `flt ` that starts with T (temperatures), P (power) or F (fans).
  - The fan keys are `F0Ac` and `F1Ac` (actual rpm), `F0Tg` and `F1Tg` (target rpm), and `F0Mn` and `F0Mx` (minimum and maximum rpm).
  - Keys such as `TVDG`, `TVS1` and `PD0R` are undocumented and may not exist on my Mac. Record whatever exists, and never fail on a missing key.

**2. Runner and report, `check.sh` and `report.py`, standard library only**
- Save only `hw.model`, `machdep.cpu.brand_string`, the RAM in GB and `sw_vers`. Do not record the serial number, host name or user name.
- Run for 10 minutes by default, or until I press Ctrl-C. Ctrl-C must still produce the report.
- Every 5 s, print one status line. It shows GPU watts, the hottest HID die in °C, `TVS1` in °C if present, fan actual and target rpm against `F0Mx`, and whether `GPU_CLTM` is capping right now.
- A sample is under load when GPU power is above 50 W. If the Mac never reaches 50 W, use the `GPUPH` busy share (1 minus the `OFF` share) above 50% instead. Say which rule was used.
- A sample's capped share is 1 minus its `NO_CLTM` residency divided by its total `GPU_CLTM` residency.
- Cap onset is the first sample under load with a capped share above 0. Measure it in seconds from the first sample under load.
- Percent capped is the sum of capped share times `dt` over samples under load, divided by the total time under load.
- If the `GPU_CLTM` channel is missing, the verdict is UNKNOWN, never NOT CAPPED.
- If the load lasted under 240 s and no cap was seen, the verdict is TOO SHORT, never NOT CAPPED.

**3. Self-checks before the first real run**
- Print which IOReport channels were found, and how many HID sensors and SMC keys.
- At idle, GPU power should read under 15 W, and `F0Mx` should read between 1,000 and 10,000 rpm. If either fails, say the readings look wrong.

**4. The summary block**

Print it in exactly this format, so results from different Macs can be compared.

```text
Mac: <hw.model> · <chip> · <RAM> GB · macOS <version> (<build>)
Verdict: CAPPED / NOT CAPPED / TOO SHORT / UNKNOWN
Load: <s> s under load (rule: >50 W or >50% busy)
Cap onset: <s> s into load · capped <x>% of load time
GPU states: deepest GPU_CLTM <Pn> · highest BSTGPUPH <Pn> · top state requested in <a> of <b> busy samples
GPU power, 90th percentile: <W> before cap · <W> while capped
Fans: peak target <rpm> = <x>% of F0Mx <rpm> · peak actual <rpm>
Temps: hottest HID die <C> · TVDG <C or n/a> · TVS1 <C or n/a>, <C> at onset
Thermal pressure: peak <n>
PD0R (undocumented, may be system power): median <W> · peak <W> · or n/a
```
````
