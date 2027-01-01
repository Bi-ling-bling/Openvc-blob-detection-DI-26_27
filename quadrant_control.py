"""Nonblocking quadrant protocol client; no OpenCV or serial dependency at import."""
from __future__ import annotations

from dataclasses import dataclass
from collections import deque
import logging
import math
import time

STEPS_PER_REV = 3200
GEAR_REDUCTION = 4  # Motor revolutions per output revolution.
OUTPUT_STEPS_PER_REV = STEPS_PER_REV * GEAR_REDUCTION
STEPS_PER_QUADRANT = OUTPUT_STEPS_PER_REV // 4
JOG_PULSES = 40 * GEAR_REDUCTION  # 4.5 output degrees.
MAX_SPEED = 4000.0
ACCELERATION = 6400.0
READY_LINE = f"READY NEED_ZERO GEAR {GEAR_REDUCTION} OUTPUT_STEPS {OUTPUT_STEPS_PER_REV} BINS"
LOGGER = logging.getLogger(__name__)


def motion_duration(pulses: int) -> float:
    """Ideal accelerated motor travel time, in seconds, at the configured speed."""
    distance = abs(pulses)
    ramp_distance = MAX_SPEED ** 2 / ACCELERATION
    return (2 * math.sqrt(distance / ACCELERATION) if distance < ramp_distance
            else distance / MAX_SPEED + MAX_SPEED / ACCELERATION)


# Worst shortest path is half an output turn. Allow timing overhead, while
# still requiring ACK in 2 seconds and live heartbeat replies every 3 seconds.
MOVE_TIMEOUT = max(20, math.ceil(1.25 * motion_duration(OUTPUT_STEPS_PER_REV // 2) + 5))


GROUPS = {"10": 1, "01": 2, "11": 3}


def group_for_bits(bits: str) -> int:
    """Bits are the left and right dots; "00" (no dots) is not a group."""
    if not isinstance(bits, str) or bits not in GROUPS:
        raise ValueError("Expected 10, 01 or 11")
    return GROUPS[bits]


BIN_NAMES = ("start position", "second position", "third position")
DEFAULT_ANGLES = (0, 120, 240)  # Assumed even spacing; tune with --bin-angles.


def bin_positions(angles=DEFAULT_ANGLES, reverse=False):
    """Clockwise degrees from the manually aligned group 1 bin."""
    if (len(angles) != 3 or angles[0] != 0 or
            not 0 < angles[1] < angles[2] < 360):
        raise ValueError("Use 0 followed by two increasing angles below 360")
    positions = tuple(round(a * OUTPUT_STEPS_PER_REV / 360) for a in angles)
    if len(set(positions)) < 3 or positions[-1] >= OUTPUT_STEPS_PER_REV:
        raise ValueError("Bin positions must differ by at least one motor pulse")
    return tuple((-p if reverse else p) % OUTPUT_STEPS_PER_REV for p in positions)


def shortest_delta(position: int, quadrant: int, positions=bin_positions()) -> int:
    if quadrant not in (1, 2, 3):
        raise ValueError("Group must be 1..3")
    delta = (positions[quadrant - 1] - position) % OUTPUT_STEPS_PER_REV
    return delta - OUTPUT_STEPS_PER_REV if delta > OUTPUT_STEPS_PER_REV // 2 else delta


@dataclass
class Pending:
    token: int
    command: str
    argument: int | None
    sent: float
    acknowledged: bool = False


class QuadrantController:
    """Call poll() every camera frame. All reads/writes use nonblocking transport.

    Only a DONE reply establishes a reached quadrant. No automatic command
    retries, reconnects, or restoration of calibration after resets/faults.
    """

    def __init__(self, transport, clock=time.monotonic, *, positions=bin_positions()):
        self.positions = positions
        self.transport = transport
        self.clock = clock
        self.ready = False
        self.calibrated = False
        self.failed = False
        self.pending: Pending | None = None
        self.bits: str | None = None
        self.reached: int | None = None
        self.message = "Waiting for Arduino boot; then align zero and press z"
        self._buffer = bytearray()
        self._token = 0
        self._opened = clock()
        self._heartbeat = clock()
        self._last_reply = clock()
        self.reset_count = 0
        self.fault_reason: str | None = None
        self._startup_samples = deque(maxlen=3)

    def observe(self, bits: str | None):
        """Pass only a five-frame confirmed code, or None when unconfirmed."""
        if bits is not None:
            try:
                group_for_bits(bits)
            except ValueError:
                bits = None
        self.bits = bits

    def _write(self, line: str):
        LOGGER.debug("Arduino TX: %r", line)
        data = (line + "\n").encode("ascii")
        if self.transport.write(data) != len(data):
            raise OSError("Incomplete serial write")

    def _command(self, command: str, argument: int | None = None):
        self._token = self._token % 999999 + 1
        self.pending = Pending(self._token, command, argument, self.clock())
        line = f"{command} {self._token}"
        if argument is not None:
            line += f" {argument}"
        if command == "Q":
            line += f" {self.positions[argument - 1]}"
        self._write(line)
        self.message = f"Waiting: {command}" + (f" {argument}" if argument is not None else "")

    def zero(self):
        if self.ready and not self.failed and self.pending is None:
            # Require a fresh five-frame confirmation following calibration.
            self.bits = None
            self.calibrated = False
            self.reached = None
            try:
                self._command("ZERO")
            except (OSError, ValueError) as exc:
                self._fail(str(exc))

    def jog(self, pulses: int):
        if (self.ready and not self.failed and not self.calibrated
                and self.pending is None and pulses in (-JOG_PULSES, JOG_PULSES)):
            try:
                self._command("JOG", pulses)
            except (OSError, ValueError) as exc:
                self._fail(str(exc))

    def stop(self):
        """Preempt any motion immediately; manual zero is required afterwards."""
        self.calibrated = False
        self.bits = None
        self.reached = None
        if self.ready and not self.failed:
            try:
                self._command("STOP")
            except (OSError, ValueError) as exc:
                self._fail(str(exc))

    def _fail(self, reason: str):
        # Best effort STOP. Firmware also times out if heartbeats cease in motion.
        try:
            self._token = self._token % 999999 + 1
            self._write(f"STOP {self._token}")
        except (OSError, ValueError):
            pass
        self.failed = True
        self.calibrated = False
        self.ready = False
        self.pending = None
        self.bits = None
        self.reached = None
        self.fault_reason = reason
        self.message = "Motor link fault; see terminal. Restart and zero again"
        LOGGER.error("Motor link fault: %s", reason)

    def _receive_bytes(self, raw: bytes):
        LOGGER.debug("Arduino RX: %r", raw)
        # Opening a Mega's USB port may expose stale bytes/startup chatter.
        # USB startup NUL bytes may share the first line with READY. Remove
        # only that leading padding before the initial exact handshake. Never
        # sanitize ACK/DONE replies or accept other prefixes as valid READY.
        if not self.ready:
            startup_line = raw.strip().lstrip(b"\x00")
            if startup_line != READY_LINE.encode("ascii"):
                sample = repr(raw[:160])
                self._startup_samples.append(sample)
                LOGGER.warning("Waiting for %s; ignored startup line: %s", READY_LINE, sample)
                return
            if startup_line != raw.strip():
                LOGGER.info("Discarded leading startup NUL bytes before READY NEED_ZERO")
            raw = startup_line
        try:
            line = raw.decode("ascii").strip()
        except UnicodeDecodeError as exc:
            raise ValueError(f"Non-ASCII Arduino reply: {raw!r}") from exc
        self._receive(line)

    def _receive(self, line: str):
        self._last_reply = self.clock()
        fields = line.split()
        if line == READY_LINE:
            self.reset_count += 1
            self.ready = True
            self.calibrated = False
            self.pending = None
            self.bits = None
            self.reached = None
            self._startup_samples.clear()
            self.message = f"{GEAR_REDUCTION}:1 gear; align group 1 with [ / ]; press z to calibrate"
            return
        if fields == ["PONG"]:
            return
        if fields[:1] == ["FAULT"]:
            raise ValueError(line)
        if len(fields) < 2 or fields[0] not in ("ACK", "DONE", "ERR"):
            raise ValueError(f"Malformed reply: {line!r}")
        try:
            token = int(fields[1])
        except ValueError as exc:
            raise ValueError(f"Malformed reply: {line!r}") from exc
        if fields[0] == "ERR":
            raise ValueError(line)
        pending = self.pending
        if pending is None or token != pending.token:
            return  # A STOP may have superseded this reply.
        if fields[0] == "ACK":
            if len(fields) != 2:
                raise ValueError(line)
            pending.acknowledged = True
            return
        if not pending.acknowledged:
            raise ValueError("DONE received without ACK")
        if pending.command == "Q":
            q = pending.argument
            expected = ["DONE", str(token), "Q", str(q), "POS", str(self.positions[q - 1])]
            if fields != expected:
                raise ValueError(f"Unexpected target completion: {line}")
            self.reached = q
            self.message = f"Holding group {q} ({BIN_NAMES[q - 1]})"
        elif pending.command == "ZERO":
            if fields != ["DONE", str(token), "ZERO", "POS", "0"]:
                raise ValueError(line)
            self.calibrated = True
            self.reached = 1
            self.message = "Zero calibrated; holding group 1"
        elif pending.command == "STOP":
            if fields != ["DONE", str(token), "STOP", "NEED_ZERO"]:
                raise ValueError(line)
            self.message = "Stopped; align group 1 and press z to recalibrate"
        elif pending.command == "JOG":
            if len(fields) != 5 or fields[2:4] != ["JOG", "POS"]:
                raise ValueError(line)
            int(fields[-1])
            self.message = "Jog complete; align group 1, then press z"
        self.pending = None

    def poll(self):
        if self.failed:
            return
        try:
            incoming = self.transport.read(4096)
            if incoming:
                LOGGER.debug("Arduino RX bytes: %r", incoming)
            self._buffer.extend(incoming)
            if len(self._buffer) > 4096:
                raise ValueError("Oversized serial reply")
            while b"\n" in self._buffer:
                line, _, rest = self._buffer.partition(b"\n")
                self._buffer = bytearray(rest)
                if line.strip():
                    self._receive_bytes(bytes(line))
            now = self.clock()
            if not self.ready:
                if now - self._opened > 6:
                    samples = "; ".join(self._startup_samples) or "no complete lines received"
                    if self._buffer:
                        samples += f"; partial line: {bytes(self._buffer[:160])!r}"
                    raise OSError(
                        f"No matching {READY_LINE} from Arduino at 115200 baud. "
                        "Upload quadrant_positioner.ino to the Mega, close Serial Monitor, "
                        f"check the USB port and 4:1 gear setting, then restart. Recent startup data: {samples}"
                    )
                return
            if now - self._heartbeat >= 0.5:
                self._write("PING")
                self._heartbeat = now
            if now - self._last_reply > 3:
                raise OSError("Arduino heartbeat lost")
            if self.pending is not None:
                limit = ((MOVE_TIMEOUT if self.pending.command == "Q" else 20)
                         if self.pending.acknowledged else 2)
                if now - self.pending.sent > limit:
                    raise OSError("Command acknowledgment/completion timed out")
            elif self.calibrated and self.bits is not None:
                q = group_for_bits(self.bits)
                if q != self.reached:
                    self._command("Q", q)
        except (OSError, ValueError, UnicodeError) as exc:
            self._fail(str(exc))

    def close(self):
        self.stop()
        self.transport.close()


class SimulatedTransport:
    """Time-based protocol simulation. Never opens a serial port or toggles pins."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.output = bytearray((READY_LINE + "\n").encode("ascii"))
        self.calibrated = False
        self.position = 0
        self.motion = None
        self.commands = []

    def _emit(self, line):
        self.output.extend((line + "\n").encode("ascii"))

    def write(self, data):
        line = data.decode("ascii").strip()
        self.commands.append(line)
        if line == "PING":
            self._emit("PONG")
            return len(data)
        fields = line.split()
        command, token = fields[:2]
        if command == "STOP":
            self.motion = None
            self.calibrated = False
            self._emit(f"ACK {token}")
            self._emit(f"DONE {token} STOP NEED_ZERO")
        elif self.motion is not None:
            self._emit(f"ERR {token} BUSY")
        elif command == "ZERO":
            self.position = 0
            self.calibrated = True
            self._emit(f"ACK {token}")
            self._emit(f"DONE {token} ZERO POS 0")
        elif command == "Q" and not self.calibrated:
            self._emit(f"ERR {token} NEED_ZERO")
        elif command in ("Q", "JOG"):
            argument = int(fields[2])
            delta = argument
            if command == "Q":
                delta = (int(fields[3]) - self.position) % OUTPUT_STEPS_PER_REV
                if delta > OUTPUT_STEPS_PER_REV // 2:
                    delta -= OUTPUT_STEPS_PER_REV
            target = (self.position + delta) % OUTPUT_STEPS_PER_REV
            self._emit(f"ACK {token}")
            duration = motion_duration(delta)
            reply = (f"DONE {token} Q {argument} POS {target}" if command == "Q"
                     else f"DONE {token} JOG POS {target}")
            self.motion = (self.clock() + duration, target, reply)
        else:
            self._emit(f"ERR {token} BAD_COMMAND")
        return len(data)

    def read(self, size):
        if self.motion is not None and self.clock() >= self.motion[0]:
            _, self.position, reply = self.motion
            self.motion = None
            self._emit(reply)
        data = bytes(self.output[:size])
        del self.output[:size]
        return data

    def close(self):
        self.motion = None


def open_controller(port: str | None = None, dry_run=False, *, positions=bin_positions()):
    if dry_run:
        return QuadrantController(SimulatedTransport(), positions=positions)
    # Keep detection-only and dry-run usable without pyserial installed.
    try:
        import serial
    except ImportError as exc:
        raise RuntimeError("Install pyserial in your venv: python -m pip install pyserial") from exc
    return QuadrantController(serial.Serial(port, 115200, timeout=0, write_timeout=0), positions=positions)


def main():
    """Camera-free, accelerated-time demo using the same protocol client."""
    import argparse

    parser = argparse.ArgumentParser(description="Simulate quadrant commands; no hardware is opened")
    parser.add_argument("bits", nargs="*", default=["10", "01", "11", "10"])
    args = parser.parse_args()
    for bits in args.bits:
        try:
            group_for_bits(bits)
        except ValueError as exc:
            parser.error(str(exc))
    now = [0.0]
    clock = lambda: now[0]
    transport = SimulatedTransport(clock)
    controller = QuadrantController(transport, clock)
    controller.poll()
    controller.zero()
    controller.poll()
    print("DRY RUN: simulated zero established; no physical motor connected")
    for bits in args.bits:
        q = group_for_bits(bits)
        delta = shortest_delta(transport.position, q)
        controller.observe(bits)
        controller.poll()
        for _ in range((MOVE_TIMEOUT + 1) * 10):
            now[0] += 0.1
            controller.poll()
            if controller.pending is None:
                break
        if controller.failed or controller.pending is not None:
            raise RuntimeError(controller.message)
        print(f"{bits} -> group {q}: {delta:+d} pulses; {controller.message}")
    controller.close()


if __name__ == "__main__":
    main()
