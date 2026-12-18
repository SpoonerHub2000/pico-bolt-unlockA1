# main.py - Raspberry Pi Pico (MicroPython)
# Serial unlock tool for Broadcom BOLT bootloader set-top boxes.
#
# What it does:
#   The Pico sits on the box's serial console (UART), interrupts the automatic
#   boot, and drops the box to the BOLT> bootloader prompt. Once BOLT> is
#   reached it goes TRANSPARENT: everything you (or another program) type on the
#   Pico's USB serial is passed straight to the box, and everything the box says
#   is passed straight back. From there a next step can run any BOLT command.
#
#   Everything that crosses the Pico in either direction is echoed to the Pico's
#   USB serial console AND appended to a log file on the Pico's flash
#   (session.log by default), so you can verify what happened or send the log to
#   someone for a bug report. If the flash can't be written, the serial echo
#   still works.
#
# Boots to a `pico>` console and does NOTHING to the box until commanded.
# Commands:
#   unlock    reach BOLT> (interrupt the boot), then go transparent. No changes.
#   detect    read + show the box's identity, change nothing
#   apply     write the NVRAM variables listed in config.json "writes"
#             (backs up current values first, shows them, 5 s cancel window,
#              writes + reads back each). Empty by default = does nothing.
#   revert    restore NVRAM variables from the backup saved by a previous 'apply'
#   bridge    transparent terminal to the box (Ctrl-] returns to pico>)
#   log       show the log file name / size
#   show | save | help
#
# Serial: 115200 8N1, no flow control.  Wiring (3.3 V logic ONLY):
#   Pico GP0 (pin 1, TX) -> box serial RX
#   Pico GP1 (pin 2, RX) -> box serial TX
#   Pico GND (pin 3)     -> box GND
#   Never connect 5 V / VCC. TX/RX are crossed. If nothing appears, swap GP0<->GP1.
#
# SAFETY: 'apply' writes persistent NVRAM (setenv -p). It prints the exact lines
# first and gives a cancel window, backs up the old values, and reads back what
# it wrote. It refuses to change a box that does not match a known profile
# (unless require_profile is set false). See README.md for what is tested and
# what is not. This interacts with device firmware - use at your own risk.

from machine import UART, Pin
import time, sys, select, json

# ============================ settings / flash config ============================
DEFAULTS = {
    "baud":            115200,
    "unlock_code":     "28392221221",   # key sequence sent to break into BOLT on the reference box
    "prompt":          "BOLT>",
    "triggers":        ["Automatic startup canceled", "Auto startup canceled",
                        "Starting HYBROAD", "HYBROAD"],
    "reach_timeout_s": 180,
    "interrupt_s":     5,                # cancel window before any write
    "line_ending":     "CR",             # CR | LF | CRLF | NONE  (sent after each bridged line)
    "logfile":         "session.log",    # on the Pico's flash; "" disables file logging
    "require_profile": True,             # refuse 'apply'/'revert' on an unrecognised box
    # NVRAM writes for 'apply'. Each entry is [NAME, VALUE]; VALUE "" means unset.
    # Empty by default so a fresh install writes nothing. Fill this in for your
    # own next step. Example (writes a persistent USB-boot command):
    #   "writes": [["RUNLEVEL", "1"],
    #              ["STARTUP",  "waitusb -t=10 && batch -fatfs usbdisk0:key/boot.txt"]]
    "writes":          [],
    # backups filled in automatically by 'apply' so 'revert' can restore:
    "orig_values":     {},
}
CONFIG_FILE = "config.json"
ESCAPE = "\x1d"                    # Ctrl-]

# Known device profiles. 'apply'/'revert' only proceed on a match (unless
# require_profile is false). This is the box the tool was developed against;
# add your own board here. The match keys are BOLT 'printenv' variables.
PROFILES = [
    {
        "name":  "Broadcom BCM7252 HYBROAD eMMC box (reference device)",
        "match": {"BOARDNAME": "BCM97252S_HYBROAD_EMMC", "CHIP_FAMILY_ID": "74390011"},
        "expect": {"MEMORYSIZE": "3072"},        # soft check, warn only
    },
]
# =================================================================================

cfg = dict(DEFAULTS)
def load_config():
    try:
        with open(CONFIG_FILE) as f:
            for k, v in json.load(f).items():
                cfg[k] = v
        return True
    except Exception:
        return False

def save_config():
    try:
        with open(CONFIG_FILE, "w") as f:
            json.dump(cfg, f)
        return True
    except Exception as e:
        log("could not save config: %s" % e); return False

loaded = load_config()
uart = UART(0, baudrate=cfg["baud"], bits=8, parity=None, stop=1, tx=Pin(0), rx=Pin(1), rxbuf=8192)
try:
    led = Pin("LED", Pin.OUT)
except Exception:
    led = Pin(25, Pin.OUT)
out = sys.stdout
poll = select.poll(); poll.register(sys.stdin, select.POLLIN)

# ---- logging: tee everything to USB serial AND (if possible) to a flash file ----
logf = None
LOG_OK = False
_last_flush = time.ticks_ms()
def _open_log():
    global logf, LOG_OK
    name = cfg.get("logfile", "")
    if not name:
        logf = None; LOG_OK = False; return
    try:
        logf = open(name, "a")
        logf.write("\r\n==== session start ====\r\n"); logf.flush()
        LOG_OK = True
    except Exception:
        logf = None; LOG_OK = False
def _tee(s):
    global _last_flush
    if logf is not None:
        try:
            logf.write(s)
            if time.ticks_diff(time.ticks_ms(), _last_flush) > 1000:
                logf.flush(); _last_flush = time.ticks_ms()
        except Exception:
            pass
_open_log()

def w(s):            # write to console + log
    out.write(s); _tee(s)
def log(m):
    w("\r\n[pico] " + m + "\r\n")
    if logf is not None:
        try: logf.flush()
        except Exception: pass
def echo(d):         # box -> console + log
    w(d.decode("ascii", "replace"))
def getch(): return sys.stdin.read(1) if poll.poll(0) else None
def drain():
    while uart.any(): echo(uart.read())
def ending(): return {"CR": b"\r", "LF": b"\n", "CRLF": b"\r\n", "NONE": b""}.get(cfg["line_ending"], b"\r")

def read_line(p="pico> "):
    w("\r\n" + p); line = ""
    while True:
        drain()
        c = getch()
        if c is None: time.sleep_ms(5); continue
        if c in ("\r", "\n"): w("\r\n"); return line.strip()
        if c in ("\x7f", "\x08"):
            if line: line = line[:-1]; w("\x08 \x08")
        else: line += c; w(c)

# ---- BOLT send + collect one command's output up to the next prompt ----
def send_collect(cmd, timeout_s=12):
    time.sleep_ms(120); drain()
    uart.write(cmd.encode("ascii", "replace") + b"\r")
    prompt = cfg["prompt"].encode("ascii")
    start = time.ticks_ms(); buf = b""; tail = b""
    while time.ticks_diff(time.ticks_ms(), start) < timeout_s * 1000:
        if uart.any():
            c = uart.read(); echo(c); buf += c; tail = (tail + c)[-64:]
            if prompt in tail: break
        else: time.sleep_ms(5)
    return buf.decode("ascii", "replace")

def env_value(name):
    """Return the value of a BOLT env var, or '' if empty/unset."""
    txt = send_collect("printenv %s" % name)
    tag = name + " ="
    for ln in txt.splitlines():
        if tag in ln:
            return ln.split("=", 1)[1].strip()
    return ""

# ---- reach the BOLT prompt (interrupt the automatic boot) ----
def reach_bolt():
    prompt = cfg["prompt"].encode("ascii")
    trigs = [t.encode("ascii") for t in cfg["triggers"]]
    log("power on / reset the box now - reaching %s (up to %ds)" % (cfg["prompt"], cfg["reach_timeout_s"]))
    buf = b""; triggered = False
    deadline = time.ticks_add(time.ticks_ms(), cfg["reach_timeout_s"] * 1000)
    last = time.ticks_ms(); blink = 0
    while time.ticks_diff(deadline, time.ticks_ms()) > 0:
        if getch() == ESCAPE: log("aborted"); return False
        if uart.any():
            c = uart.read(); echo(c); buf = (buf + c)[-8192:]
            if prompt in buf: log("reached %s" % cfg["prompt"]); return True
        uart.write(b"\x03"); blink += 1; led.value((blink >> 2) & 1)
        if not triggered and any(t in buf for t in trigs):
            triggered = True; log("boot trigger seen - sending unlock code")
        if triggered and time.ticks_diff(time.ticks_ms(), last) > 1500:
            last = time.ticks_ms()
            for ch in cfg["unlock_code"]:
                uart.write(ch.encode()); time.sleep_ms(10)
            uart.write(b"\r")
        time.sleep_ms(30)
    log("TIMED OUT reaching %s - check wiring / swap GP0<->GP1 / 3.3 V" % cfg["prompt"]); return False

# ---- detect + verify the device against the profiles ----
def detect():
    log("reading device identity...")
    ident = {}
    for v in ("BOARDNAME", "CHIP_FAMILY_ID", "BOLT_VERSION", "MEMORYSIZE",
              "KERNEL", "ROOTFS", "RUNLEVEL", "STARTUP"):
        ident[v] = env_value(v)
    for p in PROFILES:
        if all(ident.get(k, "") == val for k, val in p["match"].items()):
            for k, val in p.get("expect", {}).items():
                if ident.get(k, "") != val:
                    log("note: %s is %r, expected %r (continuing)" % (k, ident.get(k, ""), val))
            log("matched profile: %s" % p["name"])
            return p, ident
    log("NO MATCHING PROFILE - this device is not recognised.")
    log("  read: BOARDNAME=%r CHIP_FAMILY_ID=%r BOLT=%r" %
        (ident.get("BOARDNAME"), ident.get("CHIP_FAMILY_ID"), ident.get("BOLT_VERSION")))
    return None, ident

def cancel_window():
    secs = cfg["interrupt_s"]
    log("press any key within %ds to CANCEL and drop to console (otherwise proceeding)..." % secs)
    end = time.ticks_add(time.ticks_ms(), secs * 1000)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        if getch() is not None:
            return False
        led.toggle(); time.sleep_ms(120)
    led.on()
    return True

def write_verify(name, value):
    cmd = 'setenv -p %s "%s"' % (name, value) if value != "" else 'unsetenv %s' % name
    log("writing: " + cmd)
    send_collect(cmd)
    got = env_value(name)
    ok = (got == value)
    log("readback %s = %r  (%s)" % (name, got, "OK" if ok else "MISMATCH"))
    return ok

# ---- unlock: reach BOLT>, then go transparent (no changes) ----
def unlock():
    if not reach_bolt():
        return
    log("BOLT prompt is live. Going transparent - the next step can run commands.")
    led.on()
    bridge()

# ---- apply: write the NVRAM variables configured in cfg["writes"] ----
def apply():
    writes = cfg.get("writes", [])
    if not writes:
        log("nothing to write: cfg['writes'] is empty. Edit config.json to add [NAME, VALUE] pairs.")
        return
    if not reach_bolt():
        return
    prof, ident = detect()
    if prof is None and cfg.get("require_profile", True):
        log("unrecognised box and require_profile is true - refusing to write. Going transparent.")
        bridge(); return
    # back up current values once, so 'revert' can restore
    backup = {}
    for item in writes:
        name = item[0]
        backup[name] = ident.get(name, env_value(name))
    cfg["orig_values"] = backup
    save_config()
    log("backed up current values (saved to flash for 'revert'): %r" % backup)
    # show exactly what will be written
    w("\r\n  about to write (persistent NVRAM):\r\n")
    for item in writes:
        name = item[0]; value = item[1] if len(item) > 1 else ""
        if value == "":
            w("    unsetenv %s\r\n" % name)
        else:
            w('    setenv -p %s "%s"\r\n' % (name, value))
    if not cancel_window():
        log("cancelled - no changes made"); bridge(); return
    # write + verify each, stop on the first mismatch
    for item in writes:
        name = item[0]; value = item[1] if len(item) > 1 else ""
        if not write_verify(name, value):
            log("readback failed on %s - stopping, no further changes. Do not power off; use 'revert'." % name)
            bridge(); return
    log("all values written and read back OK.")
    bridge()

def revert():
    backup = cfg.get("orig_values", {})
    if not backup:
        log("no saved backup to revert to. 'revert' only restores values that a previous 'apply' saved.")
        return
    if not reach_bolt():
        return
    detect()
    w("\r\n  about to restore (persistent NVRAM):\r\n")
    for name, value in backup.items():
        if value == "":
            w("    unsetenv %s\r\n" % name)
        else:
            w('    setenv -p %s "%s"\r\n' % (name, value))
    if not cancel_window():
        log("cancelled"); bridge(); return
    for name, value in backup.items():
        write_verify(name, value)
    log("revert done.")
    bridge()

def bridge():
    log("transparent - type to the box; Ctrl-] returns to pico>")
    line = ""
    while True:
        if uart.any(): echo(uart.read())
        c = getch()
        if c is None: time.sleep_ms(3); continue
        if c == ESCAPE: w("\r\n"); log("left transparent mode"); return
        if c in ("\r", "\n"): uart.write(line.encode("ascii", "replace") + ending()); line = ""
        elif c in ("\x7f", "\x08"): line = line[:-1]
        else: line += c

HELP = "commands: unlock | detect | apply | revert | bridge | log | show | save | help"
def show_config():
    w("\r\n--- settings ---\r\n")
    for k in ("baud", "prompt", "unlock_code", "interrupt_s", "line_ending",
              "logfile", "require_profile"):
        w("  %-14s = %s\r\n" % (k, cfg[k]))
    w("  triggers      = %s\r\n" % ", ".join(cfg["triggers"]))
    w("  writes        = %s\r\n" % cfg.get("writes", []))
    w("  orig_values   = %s\r\n" % cfg.get("orig_values", {}))

def show_log():
    name = cfg.get("logfile", "")
    if not name:
        log("file logging disabled (logfile is empty). Serial echo only."); return
    if not LOG_OK:
        log("could not open %s on flash - serial echo only (copy from the screen for a report)." % name); return
    try:
        import os
        sz = os.stat(name)[6]
        log("logging to %s on the Pico drive (%d bytes). Copy it off to share / file a bug." % (name, sz))
    except Exception:
        log("logging to %s on the Pico drive. Copy it off to share / file a bug." % name)

def console():
    log("ready. " + HELP)
    if loaded: log("settings loaded from flash")
    show_log()
    while True:
        cmd = read_line()
        if not cmd: continue
        n = cmd.split(" ", 1)[0].lower()
        if   n == "help":    log(HELP)
        elif n == "show":    show_config()
        elif n == "log":     show_log()
        elif n == "detect":
            if reach_bolt(): detect(); bridge()
        elif n == "unlock" or n == "open": unlock()
        elif n == "apply" or n == "usbboot": apply()
        elif n == "revert":  revert()
        elif n == "bridge":  bridge()
        elif n == "save":    log("saved" if save_config() else "save failed")
        else:                log("unknown. " + HELP)

# ============================ main ============================
time.sleep_ms(200); drain()
console()
