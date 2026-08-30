# -*- coding: utf-8 -*-
"""
wkey-test 1.0 -- measure how long a laptop key stays electrically pressed
after you physically release it.

WHY THIS EXISTS
  Some laptop keys (classically W on gaming laptops) keep reporting as held
  for seconds after you let go. Games keep moving your character. Most
  advice is "just clean it". This tool replaces guessing with a number.

WHAT IT DOES
  Reads keyboard events through Raw Input, which sits below any low-level
  hooks. It ONLY READS. It never sends keystrokes, never writes to the
  registry, never installs anything, and does not need admin rights.
  It cannot break your system or your keyboard.

HOW IT MEASURES
  While you hold a key, the keyboard emits autorepeat ("the pulse"),
  typically ~30 per second. Two different failures look completely
  different in the data, and you need both to be caught:

    1. Contact opens, but the release event is late.
       -> pulse stops, release arrives N ms later.

    2. Contact STAYS CLOSED (dome does not spring back).
       -> pulse keeps running after your finger left, then stops and the
          release arrives immediately.

  Case 2 looks perfectly healthy if you only measure the gap between the
  last pulse and the release. That is why this tool asks YOU to mark the
  moment your finger leaves the key: press RIGHT SHIFT as you release.
  The gap between your mark and the release event is the real stick time.

USAGE
  python wkey_test.py            test the W key
  python wkey_test.py A          test some other key (single letter)

  Hold the key ~20 seconds, then release it AND TAP RIGHT SHIFT at the
  same moment. Repeat 5-6 times. Press F10 for the report.

PRIVACY
  Only the tested key plus Right Shift / Right Ctrl / F10 are looked at.
  Every other keystroke is discarded immediately and never stored.
  Nothing is sent anywhere. Nothing is written to disk unless you ask.
"""
import ctypes
import ctypes.wintypes as wt
import shutil
import subprocess
import sys
import threading
import time

VERSION = "1.0"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
LRESULT = ctypes.c_ssize_t

WM_INPUT, WM_QUIT = 0x00FF, 0x0012
HWND_MESSAGE = -3
RID_INPUT = 0x10000003
RIDI_DEVICENAME = 0x20000007
RIDEV_INPUTSINK = 0x00000100
RIM_TYPEKEYBOARD = 1
RI_KEY_BREAK = 0x01
RI_KEY_E0 = 0x02

VK_F10 = 0x79
MARKER_VKS = {0xA1, 0xA3}          # right shift, right ctrl
MODIFIER_VKS = {0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x14}

TARGET_S = 20                      # suggested hold length
STICK_THRESHOLD_MS = 150           # above this we call it a stick


# ------------------------------------------------------------------ structs
class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wt.USHORT), ("usUsage", wt.USHORT),
                ("dwFlags", wt.DWORD), ("hwndTarget", wt.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", wt.DWORD), ("dwSize", wt.DWORD),
                ("hDevice", wt.HANDLE), ("wParam", wt.WPARAM)]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [("MakeCode", wt.USHORT), ("Flags", wt.USHORT),
                ("Reserved", wt.USHORT), ("VKey", wt.USHORT),
                ("Message", wt.UINT), ("ExtraInformation", wt.ULONG)]


class RAWMOUSE(ctypes.Structure):
    _fields_ = [("usFlags", wt.USHORT), ("ulButtons", wt.ULONG),
                ("ulRawButtons", wt.ULONG), ("lLastX", wt.LONG),
                ("lLastY", wt.LONG), ("ulExtraInformation", wt.ULONG)]


class _RIU(ctypes.Union):
    _fields_ = [("mouse", RAWMOUSE), ("keyboard", RAWKEYBOARD)]


class RAWINPUT(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("data", _RIU)]


WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, ctypes.c_uint,
                             wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HANDLE),
                ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR)]


user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterClassW.restype = wt.ATOM
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, wt.HWND, wt.HMENU,
                                   wt.HINSTANCE, wt.LPVOID]
user32.CreateWindowExW.restype = wt.HWND
user32.DefWindowProcW.argtypes = [wt.HWND, ctypes.c_uint, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE),
                                           wt.UINT, wt.UINT]
user32.RegisterRawInputDevices.restype = wt.BOOL
user32.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, wt.LPVOID,
                                   ctypes.POINTER(wt.UINT), wt.UINT]
user32.GetRawInputData.restype = wt.UINT
user32.GetRawInputDeviceInfoW.argtypes = [wt.HANDLE, wt.UINT, wt.LPVOID,
                                          ctypes.POINTER(wt.UINT)]
user32.GetRawInputDeviceInfoW.restype = wt.UINT
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND,
                               ctypes.c_uint, ctypes.c_uint]
user32.PostThreadMessageW.argtypes = [wt.DWORD, ctypes.c_uint,
                                      wt.WPARAM, wt.LPARAM]
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetModuleHandleW.restype = wt.HMODULE
kernel32.GetCurrentThreadId.restype = wt.DWORD


def term_width():
    try:
        return max(40, shutil.get_terminal_size((80, 25)).columns - 1)
    except Exception:
        return 79


def gpu_temp():
    """GPU temperature via nvidia-smi. Optional -- absence is fine."""
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=8,
            encoding="utf-8", errors="replace")
        out = (r.stdout or "").strip().splitlines()
        if out and out[0].strip().isdigit():
            return int(out[0].strip())
    except Exception:
        pass
    return None


def normalize(vk, flags, makecode):
    e0 = bool(flags & RI_KEY_E0)
    if vk == 0x10:
        return 0xA1 if makecode == 0x36 else 0xA0
    if vk == 0x11:
        return 0xA3 if e0 else 0xA2
    if vk == 0x12:
        return 0xA5 if e0 else 0xA4
    return vk


class Test:
    def __init__(self, target_vk, target_name):
        self.vk = target_vk
        self.name = target_name
        self.t0 = time.perf_counter()
        self.stop = threading.Event()
        self.main_tid = kernel32.GetCurrentThreadId()
        self.lock = threading.Lock()

        self.down = False
        self.press_t = None
        self.last_pulse = None
        self.repeats = 0
        self.buckets = {}
        self.marker_t = None
        self.holds = []
        self.temps = []
        self.gpu = gpu_temp()
        self.device = None
        self._last_line = ""

    def t(self):
        return time.perf_counter() - self.t0

    def log(self, msg):
        sys.stdout.write("\r" + " " * term_width() + "\r")
        sys.stdout.flush()
        self._last_line = ""
        print(msg)

    def device_name(self, h):
        if self.device:
            return
        try:
            size = wt.UINT(0)
            user32.GetRawInputDeviceInfoW(h, RIDI_DEVICENAME, None,
                                          ctypes.byref(size))
            if size.value:
                buf = ctypes.create_unicode_buffer(size.value + 1)
                if user32.GetRawInputDeviceInfoW(
                        h, RIDI_DEVICENAME, buf,
                        ctypes.byref(size)) != 0xFFFFFFFF:
                    self.device = buf.value
        except Exception:
            pass

    # ---------------------------------------------------------- raw input
    def on_raw(self, lparam):
        size = wt.UINT(0)
        h = ctypes.cast(lparam, wt.HANDLE)
        user32.GetRawInputData(h, RID_INPUT, None, ctypes.byref(size),
                               ctypes.sizeof(RAWINPUTHEADER))
        if not size.value:
            return
        buf = ctypes.create_string_buffer(size.value)
        got = user32.GetRawInputData(h, RID_INPUT, buf, ctypes.byref(size),
                                     ctypes.sizeof(RAWINPUTHEADER))
        if got in (0, 0xFFFFFFFF):
            return
        ri = ctypes.cast(buf, ctypes.POINTER(RAWINPUT)).contents
        if ri.header.dwType != RIM_TYPEKEYBOARD:
            return
        kb = ri.data.keyboard
        if kb.VKey in (0, 0xFF):
            return

        vk = normalize(kb.VKey, kb.Flags, kb.MakeCode)
        is_break = bool(kb.Flags & RI_KEY_BREAK)
        now = time.perf_counter()

        if vk == VK_F10 and not is_break:
            self.stop.set()
            user32.PostThreadMessageW(self.main_tid, WM_QUIT, 0, 0)
            return

        if vk in MARKER_VKS and not is_break:
            with self.lock:
                if self.down:
                    self.marker_t = now
                    ok = True
                else:
                    ok = False
            if ok:
                self.log(f"  mark accepted for {self.name}")
            else:
                self.log("  MARK WASTED -- the key was not held at that "
                         "moment.")
                self.log("     You pressed Right Shift AFTER the key had "
                         "already come back up.")
                self.log("     Tap it at the exact instant your finger "
                         "leaves the key.")
            return

        if vk != self.vk:
            return                      # every other key is discarded

        self.device_name(ri.header.hDevice)

        with self.lock:
            if is_break:
                if self.down:
                    self._close(now)
                self.down = False
            else:
                if not self.down:
                    self.down = True
                    self.press_t = now
                    self.repeats = 0
                    self.buckets = {}
                    self.marker_t = None
                else:
                    self.repeats += 1
                    sec = int(now - self.press_t)
                    self.buckets[sec] = self.buckets.get(sec, 0) + 1
                self.last_pulse = now

    def _close(self, now):
        held = now - self.press_t
        tail_ms = (now - self.last_pulse) * 1000
        stick_ms = ((now - self.marker_t) * 1000
                    if self.marker_t is not None else None)
        rate = self.repeats / held if held > 0 else 0
        temp = self.gpu
        if temp is not None:
            self.temps.append(temp)

        rec = {"held": held, "repeats": self.repeats, "rate": rate,
               "tail_ms": tail_ms, "stick_ms": stick_ms,
               "buckets": dict(self.buckets), "temp": temp}
        self.holds.append(rec)

        if held < 1.0:
            return                      # ignore accidental taps

        if stick_ms is None:
            verdict = "NOT MEASURED (no mark)"
        elif stick_ms <= STICK_THRESHOLD_MS:
            verdict = f"clean ({max(0, stick_ms):.0f} ms)"
        else:
            verdict = f"STUCK {stick_ms:.0f} ms"

        self.log(f"  #{len(self.holds):<2} held {held:6.2f} s | "
                 f"{self.repeats:>4} repeats ({rate:4.1f}/s) | {verdict}")
        self.log(f"      pulse: {self._pulse_bar(rec)}")

    @staticmethod
    def _pulse_bar(rec):
        secs = int(rec["held"]) + 1
        out = []
        for s in range(secs):
            n = rec["buckets"].get(s, 0)
            out.append("_" if n == 0 else "." if n < 10
                       else "-" if n < 20 else "#")
        return "".join(out)

    # ---------------------------------------------------------- live line
    def live(self):
        last_temp = 0.0
        while not self.stop.is_set():
            now = time.perf_counter()
            if now - last_temp > 3:
                self.gpu = gpu_temp()
                last_temp = now
            with self.lock:
                if self.down and self.press_t:
                    el = now - self.press_t
                    filled = int(min(el, TARGET_S) / TARGET_S * 20)
                    bar = "#" * filled + "." * (20 - filled)
                    rate = self.repeats / el if el > 0.6 else 0
                    hint = "  RELEASE + RIGHT SHIFT" if el >= TARGET_S else ""
                    gt = f"  GPU {self.gpu}C" if self.gpu else ""
                    line = (f"  [{self.name}] {el:5.1f}s/{TARGET_S} [{bar}] "
                            f"{rate:4.1f}/s{gt}{hint}")
                else:
                    gt = f"GPU {self.gpu}C | " if self.gpu else ""
                    line = (f"  waiting | {gt}holds: {len(self.holds)}")
            if line != self._last_line:
                w = term_width()
                sys.stdout.write("\r" + line.ljust(w)[:w])
                sys.stdout.flush()
                self._last_line = line
            time.sleep(0.1)

    # ---------------------------------------------------------- report
    def report(self):
        good = [h for h in self.holds if h["held"] >= 1.0]
        print("\n\n" + "=" * 74)
        print(f"  RESULT  --  wkey-test {VERSION}, key {self.name}")
        print("=" * 74)

        if not good:
            print("  No holds recorded. Hold the key ~20 s, then release it")
            print("  and tap Right Shift at the same moment.")
            return

        measured = [h for h in good if h["stick_ms"] is not None]
        unmeasured = len(good) - len(measured)

        print(f"  {'#':<3} {'held s':>8} {'repeats':>8} {'rate/s':>7} "
              f"{'stick ms':>9}  pulse")
        print("  " + "-" * 68)
        for i, h in enumerate(good, 1):
            st = ("  n/a" if h["stick_ms"] is None
                  else f"{max(0, h['stick_ms']):.0f}")
            print(f"  {i:<3} {h['held']:>8.2f} {h['repeats']:>8} "
                  f"{h['rate']:>7.1f} {st:>9}  {self._pulse_bar(h)[:30]}")

        if unmeasured:
            print(f"\n  {unmeasured} hold(s) had no mark and are excluded "
                  f"from the numbers below.")

        if not measured:
            print("\n  Nothing measurable. You must tap RIGHT SHIFT at the")
            print("  exact moment you release the key, otherwise the stick")
            print("  time cannot be known -- see the note at the top.")
            return

        sticks = [h["stick_ms"] for h in measured
                  if h["stick_ms"] > STICK_THRESHOLD_MS]
        vals = sorted(max(0, h["stick_ms"]) for h in measured)
        rate_pct = len(sticks) / len(measured) * 100

        print(f"\n  Holds measured : {len(measured)}")
        print(f"  Sticks detected: {len(sticks)} ({rate_pct:.0f}%)")
        print(f"  Max stick      : {vals[-1]:.0f} ms")
        print(f"  Median         : {vals[len(vals)//2]:.0f} ms")
        if self.temps:
            print(f"  GPU temp range : {min(self.temps)}-{max(self.temps)} C")
        if self.device:
            print(f"  Device         : {self.device}")

        print("\n" + "-" * 74)
        print("  COPY THE BLOCK BELOW INTO YOUR REPLY")
        print("-" * 74)
        temp_s = (f"{min(self.temps)}-{max(self.temps)} C"
                  if self.temps else "n/a")
        print(f"""
Laptop model : <fill in, e.g. Acer Nitro ANV15-41>
BIOS version : <fill in, see msinfo32>
Key tested   : {self.name}
Holds        : {len(measured)}
Sticks       : {len(sticks)} ({rate_pct:.0f}%)
Max stick    : {vals[-1]:.0f} ms
Median stick : {vals[len(vals)//2]:.0f} ms
GPU temp     : {temp_s}
Tool         : wkey-test {VERSION}
""")
        print("-" * 74)

        print("\n  HOW TO READ THIS")
        if rate_pct == 0:
            print("  No sticking. Your key releases normally.")
        elif vals[-1] > 1000:
            print("  Your key stays electrically pressed for over a second")
            print("  after you let go. That is a hardware fault, not a")
            print("  software setting. Worth an RMA -- show these numbers.")
        else:
            print("  Mild sticking. Noticeable in games, usually not while")
            print("  typing. Cleaning under the keycap sometimes helps.")
        print()


def main():
    arg = (sys.argv[1] if len(sys.argv) > 1 else "W").upper()
    if len(arg) != 1 or not ("A" <= arg <= "Z"):
        print("Usage: python wkey_test.py [letter]   e.g. python wkey_test.py W")
        return
    test = Test(ord(arg), arg)

    print("=" * 74)
    print(f"  wkey-test {VERSION}  --  how long does '{arg}' stay pressed "
          f"after you release it?")
    print("=" * 74)
    print("  This tool only READS keyboard events. It never sends keys,")
    print("  never writes to the registry, needs no admin rights, and")
    print("  cannot damage anything.")
    print()
    print("  WHAT TO DO, 5-6 times:")
    print(f"    1. Hold {arg} until the bar fills (~{TARGET_S} seconds)")
    print(f"    2. Release {arg} AND TAP RIGHT SHIFT at the same instant")
    print("    3. Wait 2 seconds, repeat")
    print("    4. Press F10 for the report")
    print()
    print("  The Right Shift tap is what makes the measurement possible.")
    print("  Without it the tool cannot know when your finger left the key.")
    print()
    print(f"  Letters will fill this window. That is expected.")
    print("-" * 74)

    hinst = kernel32.GetModuleHandleW(None)

    def _wndproc(hwnd, msg, wparam, lparam):
        if msg == WM_INPUT:
            try:
                test.on_raw(lparam)
            except Exception as e:
                print(f"  [raw error] {e}")
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    proc = WNDPROC(_wndproc)
    cls = WNDCLASSW()
    cls.lpfnWndProc = proc
    cls.hInstance = hinst
    cls.lpszClassName = "WKeyTestWnd"
    if not user32.RegisterClassW(ctypes.byref(cls)):
        err = ctypes.get_last_error()
        if err != 1410:
            print(f"RegisterClass failed: {err}")
            return

    hwnd = user32.CreateWindowExW(0, "WKeyTestWnd", "", 0, 0, 0, 0, 0,
                                  wt.HWND(HWND_MESSAGE), None, hinst, None)
    if not hwnd:
        print(f"CreateWindow failed: {ctypes.get_last_error()}")
        return

    rid = RAWINPUTDEVICE(0x01, 0x06, RIDEV_INPUTSINK, hwnd)
    if not user32.RegisterRawInputDevices(ctypes.byref(rid), 1,
                                          ctypes.sizeof(RAWINPUTDEVICE)):
        print(f"RegisterRawInputDevices failed: {ctypes.get_last_error()}")
        return

    threading.Thread(target=test.live, daemon=True).start()
    print("\n  Ready. Start holding.\n")

    msg = wt.MSG()
    try:
        while not test.stop.is_set():
            r = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r in (0, -1):
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
    except KeyboardInterrupt:
        pass
    finally:
        test.stop.set()
        time.sleep(0.05)
        test.report()


if __name__ == "__main__":
    main()
