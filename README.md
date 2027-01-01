# Two-dot flower reader and three-group positioning

## Three-group setup

Use the updated Python files with the Mega sketch in this repository. If the
installed sketch reports `READY NEED_ZERO GEAR 4 OUTPUT_STEPS 12800 BINS`, no
re-upload is needed. This version uses the 4:1 reducer, 3200 input pulses per
motor revolution and the existing speed and acceleration settings.

Each card has two large dot positions. The dots select one of three groups
after five matching frames. A card with no dots is not a group and never moves
the motor. Labels, printouts and 3D-printed 1010 caps made for the earlier
four-dot version no longer work with this reader. Print new labels.

The default angles 0, 120 and 240 assume evenly spaced bins. They have not been
measured on the hardware. Tune them with `--bin-angles`. Zero is the center of
the group 1 bin. Angles are clockwise, looking down at the bins.

| Left, right dot | Group | Clockwise angle | Default pulses |
|---|---|---|---|
| 10 (left only) | 1 | 0° | 0 |
| 01 (right only) | 2 | 120° | 4267 |
| 11 (both) | 3 | 240° | 8533 |
| 00 (none) | not a group | none | no move |

Clear cables and test empty first. Before zeroing, tap **]** to check direction.
If the outlet moves counterclockwise seen from above, restart with
`--reverse-bins`. The jog keys retain their original direction. Align group 1
with **[** and **]**, then press **z**. Check all three centers with cards
10, 01 and 11. Use **s** to stop and clear calibration.

To tune positions, restart with clockwise degrees measured from group 1. For
example, if group 2 lands 5° short clockwise, increase 120 to 125. Keep the
three angles in increasing order starting at zero and below 360. Repeat these
options on each run or edit DEFAULT_ANGLES in quadrant_control.py. Re-zero
after restarting. No new firmware upload is needed for angle changes.

```bash
python flower_reader.py --serial /dev/ttyACM0 --bin-angles 0 125 240
```

The Arduino tracks emitted pulses and picks the shortest move, at most 6400
pulses. An exactly 180° move uses the positive direction consistently. With the
default angles, group 1 → group 3 is −4267 pulses and group 3 → group 1 is
+4267 pulses. Each completed move normalizes the coordinate to 0–12799. One
output revolution is 12800 pulses; the driver still uses 3200 pulses per motor
revolution. Repeated detections of the reached group cause no further movement.
When a card becomes unreadable, an already accepted move finishes, and no new
target is guessed or sent. Nothing returns to zero automatically. The firmware
and serial protocol call the group number `q`.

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

At this configured motor speed, a 120° output move takes about **1.69 seconds** and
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
git switch codex/four-bin-sorter-v2
git pull --ff-only
source .venv/bin/activate
python -m pip install -r requirements.txt
```

In Arduino IDE, install **AccelStepper 1.64 by Mike McCauley** using Library
Manager. Open `firmware/quadrant_positioner/quadrant_positioner.ino`, select
**Arduino Mega or Mega 2560 / ATmega2560**, select its USB port, and upload.
Keep `positioning.h` in the same sketch folder. Close Serial Monitor before
starting Python: only one program should use the port.

The three-group change needs only the updated Python files. If the Mega already
runs the sketch that reports
`READY NEED_ZERO GEAR 4 OUTPUT_STEPS 12800 BINS`, do not re-upload. Otherwise
upload the sketch as above (including `positioning.h`). The scanner accepts only a matching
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
```

With no arguments the demo runs 10, 01, 11, 10. The second example runs:

```bash
python quadrant_control.py 11 10 01 11
```

It reports −4267, +4267, +4267 and +4266 pulses, respectively.
This is a protocol/position simulation, not evidence of mechanical accuracy.

To use the printed cards and webcam with a simulated motor:

```bash
python flower_reader.py --dry-run
```

The screen shows `SIM`, waits for `z` to establish a **simulated** zero, and then
shows the selected group and completion status. It never opens a serial port.
Running `python flower_reader.py` without options retains detection-only use.
`--source` still accepts a camera number, video file, or stream URL; for example
`python flower_reader.py --source 0 --dry-run`.

## Establish physical zero and run

1. Leave the wiring and TB6600 DIP switches as tested. Clear the rotation path
   for this first positioning test. Start the reader with your actual port:

   ```bash
   python flower_reader.py --source 2 --serial /dev/ttyACM0
   ```

2. After `READY`, the firmware will not accept group moves until zeroed.
   With the Flower reader window focused, use `[` and `]` for −160/+160-pulse
   calibration jogs (4.5° at the output, about 0.32 seconds each). Wait for each
   jog to finish before the next. Align the gearbox output/dome's reference
   mark with the physical group 1/0° mark. Do not
   force the energized shaft by hand. Alternatively, align while motor power is
   off, restore power, and verify the actual alignment before declaring zero.
3. Once aligned and stationary, press **z**. This declares the present physical
   position to be zero; it does not find or rotate to zero. Wait for
   `Zero calibrated; holding group 1`. Keep cards out of view during alignment;
   detections resume after five matching frames following `z`.
4. Present `10`: group 1, no move. Present `01`: group 2, +4267 pulses.
   Present `11`: group 3, +4266 more. Present `10`: group 1, +4267 more. A
   120° output move takes roughly 1.69 seconds. Wait for `Holding group n`
   after every move.
5. Keep the same card in view: the motor holds still. Remove the card: it
   holds the last target. Show a card with no dots: nothing moves. Try group 3
   → group 1 and group 1 → group 3: each travels 120°, in opposite directions.
6. **s** sends software STOP immediately, cancels the current command, and
   invalidates calibration. Re-align group 1 and press **z** before proceeding.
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
cards out of view and do not press `z` until group 1 is physically aligned. A jog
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

## Label cards

Each label is a 100 × 60 mm matte card: 2 mm black border inset 3 mm; two dot
positions centered at x=30 and x=70 mm, y=36 mm, each dot 24 mm across; a 6 mm
square orientation marker centered at (15,15) mm. A missing dot is left white.

| Card | Dots | Group |
|---|---|---|
| 10 | left | 1 |
| 01 | right | 2 |
| 11 | both | 3 |

Old four-dot cards and printouts are rejected or read as unclear. Do not use
them. For 12 mm labels, print
[`printouts/two_dot_3_groups_12mm_letter.pdf`](printouts/two_dot_3_groups_12mm_letter.pdf)
on US Letter at actual size (see
[`printouts/READ_ME_3_GROUPS.txt`](printouts/READ_ME_3_GROUPS.txt)). Keep the
complete black border and corner square visible. Aim for at least 150 pixels
across the black rectangle, use diffuse lighting, and hold steady for five
frames. The scanner uses the original camera resolution for decoding and
measures each dot against nearby paper. If the corrected view shows an orange
question mark, check focus or glare at that spot. Test the camera with
`python flower_reader.py --dry-run` before using the motor.

For full-size cards, one A4 landscape page with all three:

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

The Python tests cover the three group cards in four orientations, rejection of
blank and old four-dot cards, the real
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
simulated Arduino I/O. They check all 16 transitions between its four target slots, pulse counts and direction,
acceleration/deceleration, pulse timing, pin assignments/ENABLE LOW, invalid
commands, STOP, and the link watchdog. These simulations cannot verify the camera, motor load or physical alignment.
The firmware tests were written for four targets and are unchanged. Check the
card preview and bin centers on the actual hardware.

| File | Change |
|---|---|
| `flower_reader.py` | Optional serial/simulation integration, status overlay, and calibration/STOP keys. Local contrast, full-resolution sampling and small-label support. |
| `quadrant_control.py` | Nonblocking protocol client, mapping, timeout/fault handling, dry-run transport, camera-free demo. |
| `firmware/quadrant_positioner/quadrant_positioner.ino` | Mega/TB6600 firmware, calibrated motion, acceleration, command parser, watchdog. |
| `firmware/quadrant_positioner/positioning.h` | 4:1 motor/output pulse counts, bounded coordinates and shortest-path math. |
| `requirements.txt` | OpenCV, NumPy, and pyserial dependencies. |
| `printouts/two_dot_3_groups_12mm_letter.pdf`, `printouts/READ_ME_3_GROUPS.txt` | 12 mm labels for the three groups and print instructions. |
| `test_flower_reader.py` | Card/layout regression and camera-loop confirmation checks. |
| `test_quadrant_control.py` | Mapping, positioning, and controller/fault tests. |
| `test_serial_pty.py` | Real pyserial protocol and disconnect checks on virtual serial ports. |
| `tests/firmware/Arduino.h`, `tests/firmware/firmware_test.cpp` | Native firmware test harness. |
| `SERIAL_PROTOCOL.md` | Serial commands, acknowledgments, errors, and timing. |
| `README.md` | Installation, calibration, use, and testing guide. |

`Test.py` and the firmware are unchanged. No wiring, DIP switches, environment
settings, or other actuators are modified. The card layout and templates
changed; old printouts and models are kept in the repository.
