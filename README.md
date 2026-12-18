# Pico BOLT Unlock

A small tool that turns a **Raspberry Pi Pico** into a serial helper for
Broadcom **BOLT** bootloader set-top boxes. It interrupts the box's automatic
boot, drops it to the `BOLT>` prompt, and then becomes a **transparent serial
bridge** so you (or a follow-on program) can run BOLT commands. Every byte that
crosses the Pico is echoed to the Pico's USB serial console and logged to a file
on the Pico's flash.

It is written in **MicroPython** and runs on a bare Pico with nothing else
attached but three wires to the box's serial header.

> Prefer a browser? Open **`index.html`** — it has this guide plus the full
> source of `main.py` and `config.json` in copy-paste blocks. To check the
> download is intact, see [Verifying the download](#verifying-the-download).

> ⚠️ **This interacts with device firmware.** Reaching the bootloader is
> read-only and reversible, but the optional `apply` command writes persistent
> NVRAM. Read [What is tested / untested](#what-is-tested--untested) before you
> use it. No warranty — use at your own risk.

---

## What it does

1. You power-cycle the box. The Pico watches the serial console, interrupts the
   automatic startup, and sends the unlock sequence until it sees the `BOLT>`
   prompt.
2. Once `BOLT>` is reached it **goes transparent**: whatever you type on the
   Pico's USB serial goes straight to the box, and the box's replies come
   straight back. A next step — a person at a terminal, or an automated
   program on the PC — can now run any BOLT command (for example, to point the
   box at a new boot image).
3. Press **Ctrl-]** to leave transparent mode and return to the `pico>` console.

It does **nothing** to the box until you type a command. `detect` is read-only.

### Commands (type at the `pico>` prompt)

| Command  | What it does                                                            |
|----------|-------------------------------------------------------------------------|
| `unlock` | Reach `BOLT>`, then go transparent. **This is the main command.**       |
| `detect` | Reach `BOLT>` and print the box's identity. Changes nothing.            |
| `bridge` | Go transparent again (if you came back with Ctrl-]).                    |
| `apply`  | Write the NVRAM variables listed in `config.json` → `writes` (empty by default; backs up first, shows them, 5 s cancel, reads back). |
| `revert` | Restore the NVRAM values a previous `apply` backed up.                  |
| `log`    | Show the log file name and size.                                        |
| `show`   | Print the current settings.                                             |
| `save`   | Save settings to `config.json`.                                         |
| `help`   | List commands.                                                          |

## Output logging

Everything is echoed live to the Pico's **USB serial console** (what your
terminal shows). It is **also appended** to `session.log` on the Pico's flash
drive. After a run you can open the Pico's drive on your PC and copy
`session.log` off to keep a record or send it to someone for a bug report.

If the flash can't be written (rare), the serial echo still works — copy the
text from your terminal instead. Set `"logfile": ""` in `config.json` to turn
file logging off. See `sample-session.log` for an example of the output.

## Setup

See **[FLASH-AND-WIRE.md](FLASH-AND-WIRE.md)** for the full step-by-step:
flashing MicroPython, copying `main.py` + `config.json` to the Pico, and wiring
the three serial lines.

## Configuration (`config.json`)

| Key               | Meaning                                                                 |
|-------------------|-------------------------------------------------------------------------|
| `baud`            | Box serial speed. `115200` for the reference box.                       |
| `unlock_code`     | Key sequence sent to break into BOLT on the reference box. May differ on other boxes. |
| `prompt`          | The bootloader prompt string to wait for (`BOLT>`).                     |
| `triggers`        | Boot-log strings that tell the Pico the box is at the point to send the unlock code. |
| `reach_timeout_s` | How long to keep trying to reach the prompt.                            |
| `interrupt_s`     | Cancel window (seconds) before any NVRAM write.                         |
| `line_ending`     | Line ending sent after each bridged line: `CR`, `LF`, `CRLF`, `NONE`.   |
| `logfile`         | Log file name on the Pico flash. `""` disables file logging.            |
| `require_profile` | If `true`, `apply`/`revert` refuse to run on a box that doesn't match a known profile. |
| `writes`          | List of `[NAME, VALUE]` NVRAM pairs for `apply` (`VALUE: ""` = unset). Empty = write nothing. |

### Device profiles

`main.py` has a `PROFILES` list near the top. `apply`/`revert` only proceed on a
box that matches one (unless `require_profile` is `false`). The shipped profile
is the box this tool was developed against. Add your own board by copying the
entry and changing the `match` values (which are BOLT `printenv` variables). Run
`detect` first to see what your box reports.

### Using it for a "next step"

`unlock` leaves you at a live, transparent `BOLT>`. From there your own program
or terminal can issue any BOLT command. If your next step is to set persistent
NVRAM (for example a boot command that loads a new image), put those variables
in `config.json` → `writes` and use `apply` instead — it backs up the old
values, shows you exactly what it will write, gives a cancel window, and reads
back each one. `revert` undoes it from the backup.

## What is tested / untested

- **Reaching `BOLT>` and the transparent bridge** were exercised on one
  reference box (Broadcom BCM7252 / HYBROAD eMMC, BOLT 1.05). Reaching the
  prompt and reading identity (`detect`) are read-only.
- **`apply` (persistent NVRAM writes)** changes the box's boot configuration.
  It is reversible with `revert` *if the box stays reachable*, but a bad value
  can stop a box from booting normally until you fix it over serial. There is
  **no guarantee** for boxes other than the reference device.
- The `unlock_code`, `triggers`, and profile values are specific to the
  reference box. **They may be wrong for other hardware** even in the same
  family. Start with `detect`.
- LED behaviour, timing, and serial reliability can vary with wiring quality,
  cable length, and logic levels. If output is garbled, check the ground and
  the 3.3 V levels.
- This has **not** been tested across MicroPython versions beyond the one it was
  built on, nor on Pico clones.

Because of all this, the tool **shows you everything before it writes**, keeps a
log, and refuses unrecognised hardware by default. If something goes wrong,
grab `session.log` and the serial output and include them in any report.

## Verifying the download

The release ships `SHA256SUMS` (a SHA-256 for every file) and `RELEASE-ID.txt`
(a short id derived from those sums, e.g. `CA9B-AA5B-A0BC-BF04`). Check nothing
was altered:

```
# Linux / macOS, from inside this folder:
sha256sum -c SHA256SUMS

# Windows PowerShell (one file at a time):
Get-FileHash main.py -Algorithm SHA256
```

Compare the id in `RELEASE-ID.txt` with whoever gave you the release. Recompute
it with `sha256sum SHA256SUMS` (first 16 hex digits). If any sum or the id
differs, the files were changed — don't trust them.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
