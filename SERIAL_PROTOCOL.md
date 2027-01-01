# Positioning serial protocol, version 3 (4:1 output gearing)

USB serial, **115200 baud, 8N1**, ASCII lines ending in LF (`\n`). CR is ignored.
Commands are case-sensitive. Maximum input is 47 characters before LF; longer
or nonprintable lines are discarded as a whole. Numbers are decimal. IDs are
1–999999 and correlate ACK and completion; ID 0 is reserved for parser errors.
The client sends only one command at a time, except STOP can preempt any command.
There is no automatic retry or persistent command-ID cache.

Boot/reset always emits `READY NEED_ZERO GEAR 4 OUTPUT_STEPS 12800 BINS`.
The host requires this exact configured handshake before zero, jog or target
commands. The old `READY NEED_ZERO` handshake and mismatched gear settings do
not arm the client; update Python and re-upload the Arduino sketch together.
No absolute quadrant move is accepted
until manual zero is established. No previous calibration is restored from disk
or EEPROM. All positions below are pulse coordinates relative to declared zero.
Before this exact READY handshake, Python ignores and logs stale/startup lines,
including non-ASCII bytes, without accepting acknowledgments or allowing jog,
zero, or target commands. Its six-second boot timeout still applies. After READY,
malformed replies cause a link fault. Use `--serial-debug` on `flower_reader.py`
to show full RX/TX data in the terminal; faults always log their complete reason.
Only leading NUL padding (`\x00`) on the initial READY line is removed before
matching it. Thus `\x00\x00READY NEED_ZERO GEAR 4 OUTPUT_STEPS 12800 BINS\r\n` is accepted, even across separate
USB reads. Embedded/trailing NULs and arbitrary text prefixes are not accepted;
after the initial handshake no NUL stripping is performed on any reply.

| Host command | Arduino response | Behavior |
|---|---|---|
| `PING` | `PONG` | Link heartbeat; no movement. |
| `ZERO id` | `ACK id`, then `DONE id ZERO POS 0` | While idle, declare current physical position group 1/zero; no pulses. |
| `JOG id pulses` | `ACK id`, then `DONE id JOG POS p` | Before calibration only; nonzero −3200..3200 motor pulses relative motion, with acceleration. GUI uses ±160 (4.5 output degrees). Jog completion does not calibrate. |
| `Q id q p` | `ACK id`, then `DONE id Q q POS p` | After calibration only; q is the group. The host sends 1..3 (the firmware also accepts 4); shortest path to absolute pulse p in 0..12799. Only q=1 may use zero and q=1 must use zero. Default targets for groups 1/2/3 are 0/4267/8533. |
| `STOP id` | `ACK id`, then `DONE id STOP NEED_ZERO` | Immediate pulse stop, even during motion; retains ENABLE LOW, cancels prior command, invalidates zero. |

ACK means accepted; DONE means the requested pulse movement finished. If already
at the requested position, both replies are sent without any pulses. An interrupted
command gets no DONE; the STOP response supersedes it. No targets are queued in
the Arduino. Additional Q/ZERO/JOG commands during motion return `ERR id BUSY`.

Typical exchange (each displayed line ends in LF):

```text
Arduino -> READY NEED_ZERO GEAR 4 OUTPUT_STEPS 12800 BINS
Host    -> ZERO 1
Arduino -> ACK 1
Arduino -> DONE 1 ZERO POS 0
Host    -> Q 2 3 8533
Arduino -> ACK 2
Host    -> PING
Arduino -> PONG
Arduino -> DONE 2 Q 3 POS 8533
```

That group 1 → group 3 move emits **4267 pulses in the negative direction**. Normal positioning accelerates/decelerates; an exact half turn
chooses the positive direction. Position is normalized to 0..12799 on completion,
including jogs, but a jog coordinate is never considered a calibrated position.
`POS` is the software pulse count, not a sensor/encoder measurement.
The driver stays at 3200 pulses per motor revolution. With 4 motor turns per
output turn, the output requires 12800 pulses/revolution (about 4267 pulses/120°).
The default angles 0/120/240 assume even bin spacing; tune them with
`--bin-angles`. The wire format did not change, so a Mega already running the
`BINS` sketch needs no re-upload.
Motor speed/acceleration remain 4000 pulses/s and 6400 pulses/s²: approximately
1.69 seconds per 120° move and 2.23 seconds per half turn.

Rejected commands emit `ERR id reason`, without ACK or command-induced movement:

| Reason | Meaning |
|---|---|
| `BAD_COMMAND` | Unknown command, invalid ID, invalid number, or wrong argument count. |
| `RANGE` | Invalid group number or target coordinate, or jog outside allowed nonzero ±3200 pulses. |
| `LINE_TOO_LONG` | Whole oversized/nonprintable line discarded (ID 0). |
| `BUSY` | Motion active; only STOP/PING can interrupt/interact with it. |
| `NEED_ZERO` | Absolute group command before calibration. |
| `ALREADY_ZEROED` | Jog requested after calibration; STOP first to re-align. |

The Python controller sends a heartbeat every 0.5 seconds without blocking the
camera loop. During motion, the Arduino requires valid contact within 3000 ms;
on timeout it immediately stops pulses, invalidates calibration, and emits
`FAULT LINK_TIMEOUT NEED_ZERO`. It never resumes that movement automatically.

Python waits up to 6 seconds for the matching boot handshake and 2 seconds for
a command ACK. After ACK, Q completion has a 20-second limit from transmission,
derived from the longest shortest-path move (2.23 seconds) plus timing margin.
Other commands retain the 20-second completion limit. Live heartbeat replies
are required throughout; extending the motion limit does not relax link checks. A silent
Arduino for more than 3 seconds also faults the client. Each timeout, serial
failure, malformed reply, ERR, wrong completion position, or FAULT causes a
best-effort STOP and disarms the client. Restart it and manually zero again.
An unexpected READY clears outstanding work and calibration immediately.
STALE ACK/DONE IDs after STOP are ignored; physical state is never inferred from
an old completion. No automatic reconnect or command replay is performed.

Only a five-frame-confirmed reading of 10, 01 or 11 can request group 1, 2 or 3.
A reading of 00 (no dots) is not a group. While a
command is outstanding, the Python application retains the latest confirmed
reading, discards it if it becomes unreadable/unconfirmed, and sends it after
completion only when its group differs from the reached group. The Arduino
receives just the group number and target. When
software STOP is used, the frame-confirmation history is also cleared.
