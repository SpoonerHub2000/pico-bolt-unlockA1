# Flash and wire a Raspberry Pi Pico for BOLT Unlock

You need: a Raspberry Pi Pico (or Pico W), a USB cable, and three jumper wires
to the box's serial header. ~10 minutes.

> ⚠️ **3.3 V logic only.** The Pico's GPIO pins are 3.3 V. Most of these boxes
> use 3.3 V serial, but **confirm your box's serial voltage first.** Never
> connect the box's 5 V / VCC pin to the Pico. Connecting 5 V to a GPIO can
> destroy the Pico and possibly the box.

## 1. Flash MicroPython onto the Pico

1. Download the MicroPython UF2 for your board from the official site:
   <https://micropython.org/download/> → pick **Raspberry Pi Pico** (or
   **Pico W**). Save the `.uf2` file.
2. Hold the **BOOTSEL** button on the Pico and plug it into your PC while
   holding it. A drive called **RPI-RP2** appears. Release the button.
3. Drag the `.uf2` file onto the **RPI-RP2** drive. The Pico reboots into
   MicroPython. (The RPI-RP2 drive disappears — that's expected.)

## 2. Copy the tool onto the Pico

The Pico now presents a serial REPL, not a drive, so you copy files over the
serial connection with a tool like **Thonny** (easiest) or `mpremote`.

**With Thonny** (<https://thonny.org/>):
1. Open Thonny → bottom-right, pick the interpreter **MicroPython (Raspberry Pi
   Pico)**.
2. View → **Files**. In the "Raspberry Pi Pico" pane you'll see the device's
   filesystem.
3. On your PC, open `main.py` from this folder, then **File → Save as… →
   Raspberry Pi Pico**, name it `main.py`. Do the same for `config.json`.
4. Both files should now be listed on the Pico. `main.py` runs automatically on
   boot.

**With `mpremote`** (command line):
```
pip install mpremote
mpremote connect auto fs cp main.py :main.py
mpremote connect auto fs cp config.json :config.json
```

## 3. Wire the Pico to the box's serial console

Find the box's serial header (often a 3- or 4-pin header or pads on the board,
labelled GND / TX / RX, sometimes unlabelled). You may need to identify it with
a multimeter or from notes for your specific box.

Cross TX and RX:

| Pico pin (physical) | Pico signal | Connect to box |
|---------------------|-------------|----------------|
| Pin 1               | GP0 (TX)    | box serial **RX** |
| Pin 2               | GP1 (RX)    | box serial **TX** |
| Pin 3               | GND         | box **GND**       |

- **Do not** connect any VCC / 3.3 V / 5 V line. The Pico is powered by its own
  USB cable to your PC.
- If you see nothing or only garbage once connected, **swap GP0 and GP1** (TX/RX
  are easy to get backwards) and check the GND connection.

Serial settings are **115200 8N1, no flow control** by default (change `baud` in
`config.json` if your box differs).

## 4. Run it

1. Plug the Pico into your PC. Open a serial terminal to the Pico's USB serial
   port:
   - **Thonny**: its Shell pane is the console.
   - **Windows**: PuTTY / Tera Term on the Pico's COM port.
   - **macOS/Linux**: `screen /dev/tty.usbmodem* 115200` or `mpremote`.
2. You should see the `pico>` prompt and a `ready.` line. If not, press Enter.
3. Type `detect` and, when told, **power-cycle the box**. The Pico interrupts
   the boot and prints the box's identity. This changes nothing.
4. When you're ready to unlock, type `unlock` and power-cycle the box again. The
   Pico reaches `BOLT>` and goes transparent — you're now typing straight to the
   box. Press **Ctrl-]** to return to `pico>`.

## 5. Get the log

Everything is saved to `session.log` on the Pico. To copy it off: in Thonny's
Files pane, right-click `session.log` on the Pico → **Download**, or:
```
mpremote connect auto fs cp :session.log session.log
```
Send that file along with any bug report.

## Troubleshooting

- **No `pico>` prompt:** make sure MicroPython flashed (step 1) and you're
  connected to the Pico's serial port. Press Enter.
- **"TIMED OUT reaching BOLT>":** check wiring (swap GP0/GP1), ground, and that
  the box actually uses 115200 8N1. Confirm the box's serial voltage is 3.3 V.
- **Garbled text:** wrong baud, bad ground, or a logic-level mismatch.
- **"NO MATCHING PROFILE":** your box reports different identity values. Run
  `detect`, then add a profile in `main.py` (see README → Device profiles). You
  can still `unlock`/`bridge`; only `apply`/`revert` require a match (unless you
  set `require_profile` to `false`).
