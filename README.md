# Four-dot flower reader and quadrant positioning

## Four-bin setup

Use the updated Python files and upload the matching Mega sketch together.
This version uses the 4:1 reducer, 3200 input pulses per motor revolution and
the existing speed and acceleration settings. Keep the original printed cards.
The first two bits select the bin after five matching frames. All four still
identify the flower.

The angles are estimates from the photo, looking down at the bins with the
laptop on the left. Zero is the center of the upper-left opening. The actual
shaft center and camera perspective affect those angles.

| First bits | Bin | Flowers | Clockwise angle | Default pulses |
|---|---|---|---|---|
| 00 | Q1 upper left | 1–4 | 0° | 0 |
| 01 | Q2 upper right | 5–8 | 72° | 2560 |
| 10 | Q3 lower right | 9–12 | 180° | 6400 |
| 11 | Q4 lower left | 13–16 | 261° | 9280 |

Clear cables and test empty first. Before zeroing, tap **]** to check direction.
If the outlet moves counterclockwise seen from above, restart with
`--reverse-bins`. The jog keys retain their original direction. Align Q1
with **[** and **]**, then press **z**. Check all four centers with cards
0000, 0100, 1000, 1100. Use **s** to stop and clear calibration.

To tune positions, restart with clockwise degrees measured from Q1. For
example, if Q2 lands 5° short clockwise, increase 72 to 77. Keep the angles
in increasing order starting at zero and below 360. Repeat these options on
each run or edit DEFAULT_ANGLES in quadrant_control.py. Re-zero after restarting.
No new firmware upload is needed for angle changes.

```bash
python flower_reader.py --serial /dev/ttyACM0 --bin-angles 0 77 180 261
```

The Arduino tracks emitted pulses and picks the shortest move, at most 6400
pulses. An exactly 180° move uses the positive direction consistently. For
example, Q1 → Q4 is −3520 pulses and Q4 → Q1 is +3520 pulses. Each completed move
normalizes the coordinate to 0–12799. One output revolution is 12800 pulses;
the driver still uses 3200 pulses per motor revolution. Repeated detections of the reached quadrant,
including codes with different final two bits, cause no further movement.
When a card becomes unreadable, an already accepted move finishes, and no new
target is guessed or sent. Nothing returns to zero automatically.

## Existing hardware: retain it exactly

| TB6600 | Mega 2560 |
|---|---|
| PUL+ | D2 |
| PUL− | GND |
| DIR+ | D3 |
| DIR− | GND |
| ENA+ | D4 |
| ENA− | GND |

Retain your existing ENA−/DIR− jumper to Arduino GND, with PUL− connected to
another Arduino GND. All three negative signal terminals share Arduino ground. Keep the Mega
on laptop USB and the TB6600 on the separate 12.6 V supply. The 9 V battery is
unused. Keep the TB6600's tested 3200-pulse/revolution microstep setting. The
motor is the STEPPERONLINE NEMA 17 17HS19-2004S1 with the newly installed 4:1
gear reduction. There is no encoder or homing sensor. Pins, driver microstepping,
ENABLE logic and the tested motor pulse timing remain unchanged.

```cpp
const int STEP_PIN = 2;
const int DIR_PIN = 3;
const int ENA_PIN = 4;
const int STEPS_PER_REV = 3200;
const long GEAR_REDUCTION = 4L;
const long OUTPUT_STEPS_PER_REV = STEPS_PER_REV * GEAR_REDUCTION; // 12800
```

ENABLE stays **LOW**, including while stationary and after STOP, to preserve
the working hold setting. Normal motion uses AccelStepper acceleration and
deceleration, configured for 4000 pulses/s maximum and 6400 pulses/s² acceleration
(about 75 motor rpm, or 18.75 output rpm maximum). Each step has 10 µs of direction setup and a 10 µs
HIGH pulse. No other actuators are controlled.

The 4000 pulse/s ceiling targets AccelStepper on a 16 MHz Mega. It is unverified under load. Check unloaded first and verify alignment after repeated moves. Reduce MAX_SPEED and ACCELERATION in both sketches and quadrant_control.py if steps are lost.

At this configured motor speed, a 90° output move takes about **1.43 seconds** and
a 180° move about **2.23 seconds**, plus loop timing overhead. The Python Q-command
completion limit is now 20 seconds; the 2-second ACK limit and 3-second live-link
checks are unchanged. The camera and STOP controls keep running during motion.
Manual zero refers to the **gearbox output/dome**, not just the motor shaft.
Verify physical output alignment after the first move; gear backlash or missed
steps cannot be measured without a sensor.

## Standalone one-direction motor test

For a temporary motor-only check, open
[`firmware/one_direction_test/one_direction_test.ino`](firmware/one_direction_test/one_direction_test.ino)
in Arduino IDE. It automatically repeats 12800-pulse output turns in one direction
(4 motor turns, about 3.83 seconds per output turn),
accelerating and decelerating on each turn. Pins remain D2/D3/D4 and ENABLE
LOW. See the [test instructions](firmware/one_direction_test/README.txt) for
uploading and Serial Monitor stop/restart controls. Quit the flower reader
before testing. Upload `quadrant_positioner.ino` again afterward to restore
scanner-controlled positioning, then manually calibrate zero.

## Install and upload

In your existing project directory on openSUSE, activate your existing virtual
environment (Python 3.13 is supported):

```bash
cd ~/di-blob-detection
git switch codex/quadrant-positioning
git pull --ff-only
source .venv/bin/activate
python -m pip install -r requirements.txt
```

In Arduino IDE, install **AccelStepper 1.64 by Mike McCauley** using Library
Manager. Open `firmware/quadrant_positioner/quadrant_positioner.ino`, select
**Arduino Mega or Mega 2560 / ATmega2560**, select its USB port, and upload.
Keep `positioning.h` in the same sketch folder. Close Serial Monitor before
starting Python: only one program should use the port.

For this gearbox update, **update the Python files AND re-upload the new sketch**
(including the updated `positioning.h`). Boot must report
`READY NEED_ZERO GEAR 4 OUTPUT_STEPS 12800 BINS`. The scanner accepts only a matching
gear handshake; the old ungeared sketch and the standalone rotation test cannot
enable scanner-controlled movement.

Find your port:

```bash
python -m serial.tools.list_ports -v
```

Use the listed device, typically `/dev/ttyACM0`, or its stable
`/dev/serial/by-id/...` path. If permission is denied, check your openSUSE serial
device permissions/group membership. Do not run the entire reader as root.

## Start with simulation

No camera, Arduino, or pyserial is needed for the accelerated-time command demo:

```bash
python quadrant_control.py
python quadrant_control.py 1111 0011 1010 0101
```

The second example reports −3520, +3520, +6400, and −3840 pulses, respectively.
This is a protocol/position simulation, not evidence of mechanical accuracy.

To use the same printed cards and webcam with a simulated motor:

```bash
python flower_reader.py --dry-run
```

The screen shows `SIM`, waits for `z` to establish a **simulated** zero, and then
shows the selected quadrant and completion status. It never opens a serial port.
Running `python flower_reader.py` without options retains detection-only use.
`--source` still accepts a camera number, video file, or stream URL; for example
`python flower_reader.py --source 0 --dry-run`.

## Establish physical zero and run

1. Leave the wiring and TB6600 DIP switches as tested. Clear the rotation path
   for this first positioning test. Start the reader with your actual port:

   ```bash
   python flower_reader.py --source 2 --serial /dev/ttyACM0
   ```

2. After `READY`, the firmware will not accept quadrant moves until zeroed.
   With the Flower reader window focused, use `[` and `]` for −160/+160-pulse
   calibration jogs (4.5° at the output, about 0.32 seconds each). Wait for each
   jog to finish before the next. Align the gearbox output/dome's reference
   mark with the physical Q1/0° mark. Do not
   force the energized shaft by hand. Alternatively, align while motor power is
   off, restore power, and verify the actual alignment before declaring zero.
3. Once aligned and stationary, press **z**. This declares the present physical
   position to be zero; it does not find or rotate to zero. Wait for
   `Zero calibrated; holding Q1`. Keep cards out of view during alignment;
   detections resume after five matching frames following `z`.
4. Present `0011` (Flower 4): Q1, no move. Present `0101` (Flower 6): Q2,
   +2560 pulses. Present `1010` (Flower 11): Q3, +3840 more. Present `1111`
   (Flower 16): Q4, +2880 more. A normal 90° output move takes roughly 1.43 seconds.
   Wait for `Holding Qn` after every move.
5. Keep the same card in view: the motor holds still. Switch `1111` to `1100`:
   it still holds Q4 because the quadrant bits are unchanged. Remove the card:
   it holds the last target. Try Q4 → Q1 and Q1 → Q4: each travels 99°, in opposite directions.
6. **s** sends software STOP immediately, cancels the current command, and
   invalidates calibration. Re-align Q1 and press **z** before proceeding.
   Jogging is available only before calibration; press `s` to re-enter alignment.
   **q**, Esc, closing a window, a camera failure, or Ctrl+C also sends a
   best-effort STOP on exit.

Positive rotation uses DIR HIGH. Use `--reverse-bins` if **]** moves
counterclockwise. Confirm the direction with the mechanism unloaded.

STOP is an immediate pulse stop, so it can lose steps; it intentionally requires
new calibration. It retains holding torque and is not a power-isolating hardware
emergency stop. If application heartbeats cease during a move, the firmware
stops within about three seconds and requires zero again. USB errors, missing
ACK/DONE, malformed responses, and unexpected resets invalidate the Python
controller's calibration; it does not blindly retry motion. After a link fault,
restart the reader and manually zero again. Following power loss, a reset,
a stall, or external shaft movement, never reuse the old software position.
Without an encoder the firmware can acknowledge pulse completion, but cannot
detect mechanical missed steps; confirm the marks locally under the actual load.

### Jogging disabled or “Malformed reply”

A motor link fault disables the jog keys. Before checking motor wiring, confirm
that `quadrant_positioner.ino` was successfully uploaded to the Mega; the old
continuous-rotation test sketch cannot speak this protocol. Close Serial Monitor
and other serial tools, quit the reader, then start the updated reader with:

```bash
python flower_reader.py --serial /dev/ttyACM0 --serial-debug
```

Use your actual port. The terminal prints the complete received/transmitted
serial bytes, including escaped nonprintable characters. Wait for
`READY NEED_ZERO GEAR 4 OUTPUT_STEPS 12800 BINS` and the alignment prompt
before pressing `[` or `]`; keep
cards out of view and do not press `z` until Q1 is physically aligned. A jog
should produce `JOG id 160` (or −160), `ACK id`, and `DONE id JOG POS p` in the log.

The client now ignores stale startup lines until the exact READY handshake,
without enabling any movement or accepting old acknowledgments. If READY never
arrives within six seconds, the terminal reports the received startup data and
asks you to check the uploaded sketch and the port. Unexpected/corrupt replies
after READY still stop and disarm the client. A short camera-overlay message
points to the terminal for the full fault; restart and recalibrate after fixing
the cause. If it still fails, use the terminal's complete RX/error lines to
distinguish an old sketch, incorrect port, or corrupted serial data.
Leading NUL bytes (`\x00`) attached to the initial configured READY line are
discarded before checking that handshake, including when received in separate
USB reads. Embedded/trailing NULs and other prefixes are not accepted. Replies
after the handshake are never cleaned this way and still fault on corruption.

## Existing cards

For the miniature 12 mm labels, keep the complete black border and corner square
visible. Aim for at least 150 pixels across the black rectangle, use diffuse
lighting, and hold steady for five frames. The scanner uses the original camera
resolution for decoding and measures each dot against nearby paper. If the
corrected view shows an orange question mark, check focus or glare at that spot.
Test the camera with `python flower_reader.py --dry-run` before using the motor.


Continue using your current 100 × 60 mm matte cards: 2 mm black border inset
3 mm; four 8 mm dots centered at x=20/40/60/80 mm, y=35 mm; a 6 mm square
orientation marker centered at (15,15) mm. Zeros are empty white positions.
The existing template command remains available if replacements are needed:

```bash
python flower_reader.py --print-cards flower_cards.html
```

Print at 100% actual size with browser headers/footers disabled. Show the whole
border and marker in diffuse light. Orange `?` regions remain unreadable and
cannot request a new target.

## Tests and changed files

```bash
python -m unittest discover -v
```

The Python tests cover the existing 16 cards in four orientations, the real
camera loop's five-consecutive-frame gate, all mappings and shortest paths,
deduplication, ACK/DONE, calibration, STOP, resets, invalid results, timeouts,
and disconnections. Four tests use real pyserial with Linux virtual serial ports
(skipped when pyserial or POSIX PTYs are unavailable).
Startup-noise recovery, old-firmware diagnosis, jog acknowledgments, and serial
diagnostic logging are also covered; malformed replies after READY still disarm.
The geared tests verify custom bin spacing, motion within the
20-second timeout, final position validation, and refusal of mismatched firmware.

For the native firmware tests, point `ACCELSTEPPER_SRC` to the installed
AccelStepper 1.64 library's `src` directory (which contains `AccelStepper.cpp`):

```bash
mkdir -p work
ACCELSTEPPER_SRC=/path/to/AccelStepper/src
g++ -std=c++11 -Wall -Wextra -DARDUINO=10819 -I tests/firmware -I "$ACCELSTEPPER_SRC" tests/firmware/firmware_test.cpp "$ACCELSTEPPER_SRC/AccelStepper.cpp" -o work/firmware_test
work/firmware_test
```

These tests execute the actual sketch with the actual acceleration library and
simulated Arduino I/O. They check all 16 transitions, pulse counts and direction,
acceleration/deceleration, pulse timing, pin assignments/ENABLE LOW, invalid
commands, STOP, and the link watchdog. These simulations cannot verify the camera, motor load or physical alignment.
Check the card preview and bin centers on the actual hardware.

| File | Change |
|---|---|
| `flower_reader.py` | Optional serial/simulation integration, status overlay, and calibration/STOP keys. Local contrast, full-resolution sampling and small-label support. |
| `quadrant_control.py` | Nonblocking protocol client, mapping, timeout/fault handling, dry-run transport, camera-free demo. |
| `firmware/quadrant_positioner/quadrant_positioner.ino` | Mega/TB6600 firmware, calibrated motion, acceleration, command parser, watchdog. |
| `firmware/quadrant_positioner/positioning.h` | 4:1 motor/output pulse counts, bounded coordinates and shortest-path math. |
| `requirements.txt` | OpenCV, NumPy, and pyserial dependencies. |
| `test_flower_reader.py` | Card/layout regression and camera-loop confirmation checks. |
| `test_quadrant_control.py` | Mapping, positioning, and controller/fault tests. |
| `test_serial_pty.py` | Real pyserial protocol and disconnect checks on virtual serial ports. |
| `tests/firmware/Arduino.h`, `tests/firmware/firmware_test.cpp` | Native firmware test harness. |
| `SERIAL_PROTOCOL.md` | Serial commands, acknowledgments, errors, and timing. |
| `README.md` | Installation, calibration, use, and testing guide. |

`Test.py` is unchanged. No wiring, card templates/layout, DIP switches,
environment settings, or other actuators are modified.
