# wkey-test

**Measure how long a laptop key stays electrically pressed after you physically release it.**

If your W key makes your character keep running for a second or four after
you let go, this tool turns that from "it feels laggy" into a number you can
show a repair shop.

Windows only. Python 3.8+. No dependencies, no install.

---

## The problem

On a number of gaming laptops — commonly Acer Nitro / Predator, commonly the
W key — a key keeps reporting as **held** for 1–4 seconds after your finger
leaves it. It gets worse the longer you hold the key, and worse over a long
session.

Search the forums and you will find the same report going back years, always
with the same replies: *clean it*, *reinstall the driver*, *use a USB
keyboard*. Nobody posts numbers, so nobody can tell a worn keyboard from a
software problem, and nobody can prove anything to support.

That is what this fixes.

---

## Why software "fixes" for this do not work

This is the part that took the longest to learn, so here it is up front.

Every way Windows can tell you about a key — Raw Input, `WH_KEYBOARD_LL`
hooks, `GetAsyncKeyState` — is fed by **one** source: the keyboard
controller. They are not three independent witnesses, they are one witness
quoted three times.

When the key fails, the controller sends **nothing**. No repeats, no release.
Measured, not assumed: during a stall, Raw Input receives zero events for
that key while other keys keep arriving normally.

So no program — in Python, in C, or in a kernel driver — can know your finger
left the key. That information does not exist anywhere in the system. Any
tool promising to "fix" this is guessing, and this is why they all fail.

What *is* possible is detecting the failure and reacting to it. That needs a
measurement first, which is what this repository is.

---

## How the measurement works

While you hold a key, the keyboard emits autorepeat — the **pulse** —
typically ~30 events per second. That pulse is a live readout of the key's
electrical state.

There are **two different failure modes**, and they look opposite in the data:

| | What you see | What actually happened |
|---|---|---|
| **A. Late release** | pulse stops, release event arrives N ms later | contact opened, the report was delayed |
| **B. Contact stays closed** | pulse keeps running past your release, then stops and the release arrives instantly | the dome never sprang back |

Mode B is the trap. If you only measure the gap between the last pulse and
the release event, mode B looks **perfectly healthy** — that gap is ~15 ms
while the key was actually stuck for three seconds. An earlier version of
this tool reported exactly that and called a broken key clean.

The fix is to get the one piece of information the computer cannot have:
**when your finger actually left the key.** So the tool asks you to supply
it — you tap **Right Shift** at the instant you release. The gap between your
mark and the release event is the real stick time, and it catches both modes.

Your reaction time (~150–250 ms) works in your favour here: it makes the
measurement *understate* the problem rather than exaggerate it.

---

## Usage

```
python wkey_test.py          test the W key
python wkey_test.py A        test some other letter
```

Then, 5–6 times:

1. Hold the key until the bar fills (~20 seconds)
2. **Release it and tap Right Shift at the same instant**
3. Wait 2 seconds
4. Repeat

Press **F10** for the report.

The tool prints a copy-pasteable summary block at the end.

### Reading the pulse bar

```
pulse: ####################_
```

`#` full rate · `-` half · `.` barely · `_` **silence — the keyboard stopped
reporting while the key was held**

A healthy key is solid `#` for the whole hold.

---

## Safety

This tool **only reads**. It does not send keystrokes, does not write to the
registry, does not install drivers or services, and does not require
administrator rights. It cannot damage your system, your keyboard, or your
game account.

It uses `RegisterRawInputDevices` with `RIDEV_INPUTSINK` — a standard,
documented Windows API for reading input, the same one used by
remapping and accessibility software.

## Privacy

Only the key under test plus Right Shift / Right Ctrl / F10 are examined.
Every other keystroke is discarded the moment it is seen and is never
counted, stored, or written anywhere. Nothing leaves your machine. The tool
writes no files unless you redirect its output yourself.

---

## What has been established so far

From one affected machine (Acer Nitro ANV15-41, RTX 4060, Windows 11,
BIOS 1.20), across several hundred measured holds:

- **It is not Windows.** Sticky Keys and Filter Keys off, no Scancode Map
  remap, keyboard stack contains only `kbdclass` — no third-party filter
  drivers.
- **It is not the keyboard controller.** During a stall on W, other keys
  still register normally. The controller is alive; one key goes silent.
- **It is not the other keys.** A, S, D and 13 others tested under identical
  conditions: zero failures. Only W.
- **It is not purely thermal.** Stalls occur at 52 °C GPU with no game
  running. Heat may worsen it; it is not required to trigger it.
- **Worst measured stick: ~4 seconds.** Typical: 1–3 seconds.
- **Gently lifting the keycap** (without cleaning) reduced sticking roughly
  tenfold, temporarily. That points at debris, or a rubber dome that no
  longer springs back quickly.

Conclusion: a mechanical contact fault in the individual key.

---

## Known limits

- **USB keyboards may not be measurable this way.** On the affected laptop
  the autorepeat is generated by the keyboard hardware — proven, because the
  repeats stopped while Windows still believed the key was down. On many USB
  keyboards Windows generates the repeats instead, in which case the pulse
  would continue during a stall and this method would not detect it. Run the
  tool on a known-good key first to see whether the pulse behaves sanely on
  your hardware.
- **The mark is mandatory.** Holds without a Right Shift tap are excluded
  from the numbers, because mode B cannot be measured without it.
- **One machine's findings.** The "what has been established" section above
  is from a single laptop. That is exactly why data from other people is
  useful.

---

## Contributing data

If you have a laptop with a sticky key, run the tool and open an issue with
the copy-paste block it prints, plus:

- laptop model
- BIOS version (`msinfo32` → BIOS Version/Date)
- whether a game was running

Several people with matching numbers on the same model turns "bad luck" into
"defect", which is the difference between being told to clean your keyboard
and getting the keyboard replaced.

---

## License

MIT. Do whatever you want with it.
