"""Read four-bit flower cards using OpenCV.

Run:
    python flower_reader.py

Generate printable cards:
    python flower_reader.py --print-cards flower_cards.html
"""
from __future__ import annotations

import argparse
import logging
from collections import deque
from dataclasses import dataclass
from pathlib import Path
import sys

import cv2
import numpy as np

from quadrant_control import (BIN_NAMES, DEFAULT_ANGLES, JOG_PULSES, bin_positions,
                              open_controller, quadrant_for_bits)


# Approved physical layout, measured in millimetres.
# The perspective-corrected image starts at the outside of the black border.
SCALE = 8
SIZE = (94 * SCALE, 54 * SCALE)
DOTS = [(x, 35) for x in (20, 40, 60, 80)]
MARKER = (15, 15)
STABLE_FRAMES = 5


@dataclass
class Reading:
    message: str
    bits: str | None = None
    quad: np.ndarray | None = None
    card: np.ndarray | None = None


def point(x: float, y: float) -> tuple[int, int]:
    """Convert physical card coordinates to corrected-image coordinates."""
    return round((x - 3) * SCALE), round((y - 3) * SCALE)


# All symbol measurements are in the perspective-corrected card coordinates.
_RADIUS = 8 * SCALE
_Y, _X = np.ogrid[-_RADIUS:_RADIUS+1, -_RADIUS:_RADIUS+1]
_DISTANCE = np.hypot(_X, _Y) / SCALE
_PAPER = (_DISTANCE >= 6.5) & (_DISTANCE <= 8)
_CORE = _DISTANCE <= 1.6
_SEARCH = _DISTANCE <= 5.5


def inspect_symbol(gray: np.ndarray, center: tuple[int, int], square=False):
    """Classify ink relative to the paper around each individual symbol."""
    x, y = center
    r = _RADIUS
    patch = gray[y-r:y+r+1, x-r:x+r+1]
    if patch.shape != _DISTANCE.shape:
        return None

    paper = patch[_PAPER]
    white = float(np.median(paper))
    if white < 55 or np.percentile(paper, 90) - np.percentile(paper, 10) > 65:
        return None

    # Use separate empty and filled thresholds. An uncertain mark cannot
    # silently turn into a zero when the camera exposure changes.
    ink = float(np.median(patch[_CORE]))
    contrast = white - ink
    if contrast < max(28, white * 0.20):
        if (abs(contrast) < max(12, white * 0.08)
                and (patch[_SEARCH] < white - max(18, white * 0.14)).mean() < 0.035):
            return 0
        return None

    dark = (patch < (ink + white) / 2).astype(np.uint8)
    if dark[_CORE].mean() < 0.85 or dark[_PAPER].mean() > 0.06:
        return None
    contours, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contour = next((c for c in contours if cv2.pointPolygonTest(c, (r, r), False) >= 0), None)
    if contour is None:
        return None

    area = cv2.contourArea(contour)
    expected = (36 if square else np.pi * 16) * SCALE**2
    if not 0.62 * expected <= area <= 1.43 * expected:
        return None
    moments = cv2.moments(contour)
    cx = moments["m10"] / moments["m00"]
    cy = moments["m01"] / moments["m00"]
    if np.hypot(cx-r, cy-r) > 1.85 * SCALE:
        return None
    _, _, width, height = cv2.boundingRect(contour)
    if not 0.72 <= width / height <= 1.39:
        return None
    if dark[_SEARCH].sum() - area > 0.15 * expected:
        return None
    if square:
        # Corner blur rounds off the printed square on small labels.
        return 1 if area / (width * height) > 0.72 else None
    perimeter = cv2.arcLength(contour, True)
    return 1 if 4 * np.pi * area / perimeter**2 > 0.65 else None


def border_is_dark(gray: np.ndarray) -> bool:
    """Compare each edge with nearby paper to handle uneven light."""
    s = SCALE
    for side in (gray, gray[::-1], gray.T, gray.T[::-1]):
        edge = side[s//2:3*s//2, 5*s:-5*s].mean(axis=0)
        paper = side[4*s:6*s, 5*s:-5*s].mean(axis=0)
        if ((paper - edge) > np.maximum(24, paper * 0.18)).mean() < 0.70:
            return False
    return True


def detect_card(frame: np.ndarray) -> Reading:
    """Detect one card without modifying the input frame."""
    scale = min(1.0, 1600 / frame.shape[1])
    full_gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    small = (
        cv2.resize(full_gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        if scale < 1
        else full_gray
    )

    gray = cv2.GaussianBlur(small, (3, 3), 0)

    adaptive = cv2.adaptiveThreshold(
        gray,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        51,
        7,
    )
    _, global_mask = cv2.threshold(
        gray,
        0,
        255,
        cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU,
    )

    candidates = []

    for mask in (adaptive, global_mask):
        contours, _ = cv2.findContours(
            mask,
            cv2.RETR_LIST,
            cv2.CHAIN_APPROX_SIMPLE,
        )

        for contour in contours:
            area = cv2.contourArea(contour)
            if area < 3200 or area > gray.size * 0.95:
                continue

            quad = cv2.approxPolyDP(
                contour,
                0.02 * cv2.arcLength(contour, True),
                True,
            )

            if len(quad) != 4 or not cv2.isContourConvex(quad):
                continue

            quad = quad.reshape(4, 2).astype(np.float32)
            center = quad.mean(axis=0)
            angles = np.arctan2(
                quad[:, 1] - center[1],
                quad[:, 0] - center[0],
            )
            quad = quad[np.argsort(angles)]

            sides = np.linalg.norm(
                quad - np.roll(quad, 1, axis=0),
                axis=1,
            )
            if np.min(sides) < 40:
                continue

            if any(
                np.linalg.norm(quad - old) < 2
                for _, old in candidates
            ):
                continue

            candidates.append((area, quad))

    width, height = SIZE
    destination = np.float32([
        [0, 0],
        [width-1, 0],
        [width-1, height-1],
        [0, height-1],
    ])

    unclear = []
    valid = []

    candidates.sort(key=lambda item: item[0], reverse=True)

    marker = point(*MARKER)
    corner_size = tuple(v + _RADIUS + 1 for v in marker)
    for _, quad in candidates[:12]:
        for shift in range(4):
            oriented = np.roll(quad, shift, axis=0) / scale
            transform = cv2.getPerspectiveTransform(
                oriented, destination
            )
            # Most candidate orientations have no corner mark. Warp just
            # that corner before paying for the whole full-resolution card.
            corner = cv2.warpPerspective(full_gray, transform, corner_size)
            if inspect_symbol(corner, marker, square=True) != 1:
                continue
            card_gray = cv2.warpPerspective(full_gray, transform, SIZE)
            if not border_is_dark(card_gray):
                continue

            symbols = [
                inspect_symbol(card_gray, point(*position))
                for position in DOTS
            ]
            bits = "".join(
                "?" if bit is None else str(bit)
                for bit in symbols
            )

            preview = cv2.cvtColor(card_gray, cv2.COLOR_GRAY2BGR)
            cv2.rectangle(
                preview,
                point(11, 11),
                point(19, 19),
                (255, 160, 0),
                2,
            )

            for position, bit in zip(DOTS, symbols):
                color = (
                    (0, 180, 0)
                    if bit is not None
                    else (0, 160, 255)
                )
                cv2.circle(
                    preview,
                    point(*position),
                    round(5.5 * SCALE),
                    color,
                    2,
                )
                cv2.putText(
                    preview,
                    "?" if bit is None else str(bit),
                    point(position[0]-2, 46),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    color,
                    2,
                )

            result = Reading(
                "Code unclear: " + bits,
                None,
                oriented,
                preview,
            )

            if None in symbols:
                unclear.append(result)
            else:
                result.bits = bits
                result.message = "Code " + bits
                valid.append(result)

    # The two threshold masks can find slightly different outlines of
    # the same label. Reject conflicting IDs or distinct cards in view.
    if valid:
        first = valid[0]
        tolerance = 0.10 * np.linalg.norm(first.quad[1] - first.quad[0])
        if all(candidate.bits in (None, first.bits) and
               np.max(np.linalg.norm(first.quad - candidate.quad, axis=1)) < tolerance
               for candidate in valid + unclear):
            return first
        return Reading(
            "Multiple cards or ambiguous detection: show one card"
        )

    if unclear:
        return unclear[0]
    return Reading(
        "No readable card: show border and top-left marker"
    )


def write_templates(path: Path) -> None:
    """Generate all 16 cards across three A4 landscape pages."""
    cards = []

    for number in range(16):
        bits = f"{number:04b}"
        circles = "".join(
            f'<circle cx="{x}" cy="35" r="4" fill="black"/>'
            for (x, _), bit in zip(DOTS, bits)
            if bit == "1"
        )
        cards.append(
            f'''<div class="card">
<svg xmlns="http://www.w3.org/2000/svg"
     width="100mm" height="60mm" viewBox="0 0 100 60">
<rect width="100" height="60" fill="white"/>
<rect x="4" y="4" width="92" height="52"
      fill="none" stroke="black" stroke-width="2"/>
<rect x="12" y="12" width="6" height="6" fill="black"/>
{circles}
</svg>
<div class="caption">{bits} — Flower {number+1}
(cut off caption)</div>
</div>'''
        )

    pages = "".join(
        "<section>" + "".join(cards[i:i+6]) + "</section>"
        for i in range(0, 16, 6)
    )

    html = '''<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Flower cards</title>
<style>
@page { size: A4 landscape; margin: 10mm; }
body { margin: 0; font-family: sans-serif; }
section {
    display: grid;
    grid-template-columns: repeat(2, 100mm);
    column-gap: 10mm;
    break-after: page;
}
section:last-child { break-after: auto; }
.card {
    width: 100mm;
    height: 63mm;
    break-inside: avoid;
}
svg { display: block; outline: 0.2mm dashed #aaa; }
.caption {
    font-size: 7pt;
    line-height: 3mm;
    height: 3mm;
    white-space: nowrap;
}
@media print { .instructions { display: none; } }
</style>
</head>
<body>
<p class="instructions">
All 16 cards on three pages (6 + 6 + 4).
Print at 100% / actual size, A4 landscape,
with headers and footers disabled.
Measure each card: 100 × 60 mm.
Cut around the dashed outline and remove captions.
Use white matte paper.
</p>
''' + pages + "</body></html>"

    path.write_text(html, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        default="0",
        help="Camera index, video file, or stream URL (default: 0)",
    )
    parser.add_argument(
        "--print-cards",
        type=Path,
        metavar="HTML",
        help="Write printable cards and exit",
    )
    motor_options = parser.add_mutually_exclusive_group()
    motor_options.add_argument("--serial", metavar="PORT", help="Enable motor via USB, e.g. /dev/ttyACM0")
    motor_options.add_argument("--dry-run", action="store_true", help="Simulate motor; no serial port opened")
    parser.add_argument("--serial-debug", action="store_true",
                        help="Print complete Arduino RX/TX lines in the terminal")
    parser.add_argument("--bin-angles", nargs=4, type=float, default=DEFAULT_ANGLES,
                        help="Clockwise angles from upper left (default 0 72 180 261)")
    parser.add_argument("--reverse-bins", action="store_true",
                        help="Use if positive jog ] moves counterclockwise")
    args = parser.parse_args()
    try:
        positions = bin_positions(args.bin_angles, args.reverse_bins)
    except ValueError as exc:
        parser.error(str(exc))
    if args.serial_debug:
        logging.basicConfig(level=logging.DEBUG, format="%(levelname)s: %(message)s")

    if args.print_cards:
        if args.print_cards.exists():
            parser.error(
                "Output already exists; choose a new filename."
            )
        write_templates(args.print_cards)
        print(
            f"Wrote {args.print_cards}. "
            "Print at 100% / actual size in A4 landscape."
        )
        return 0

    source = (
        int(args.source)
        if args.source.isdecimal()
        else args.source
    )
    capture = cv2.VideoCapture(source)

    if not capture.isOpened():
        capture.release()
        print(
            "Cannot open video source. Check camera index, "
            "permissions, or other camera apps.",
            file=sys.stderr,
        )
        return 1

    history = deque(maxlen=STABLE_FRAMES)
    motor = None
    if args.serial or args.dry_run:
        try:
            motor = open_controller(args.serial, args.dry_run, positions=positions)
        except (OSError, RuntimeError, ValueError) as exc:
            capture.release()
            print(f"Cannot open motor connection: {exc}", file=sys.stderr)
            return 1
        print(f"Clockwise bins {args.bin_angles} deg, motor positions {positions}. [ / ] = jog -/+{JOG_PULSES} pulses (4.5 output deg), z = Q1 zero, s = STOP")
    last_reset = 0

    try:
        cv2.namedWindow("Flower reader", cv2.WINDOW_NORMAL)
        cv2.namedWindow("Corrected card", cv2.WINDOW_NORMAL)

        while True:
            if motor:
                motor.poll()
                if motor.reset_count != last_reset:
                    history.clear()
                    last_reset = motor.reset_count
            ok, frame = capture.read()
            if not ok:
                print(
                    "No frame received: source ended or disconnected.",
                    file=sys.stderr,
                )
                break

            reading = detect_card(frame)
            confirmed_bits = None

            if reading.bits is None:
                history.clear()
                message = reading.message
            else:
                if history and history[-1] != reading.bits:
                    history.clear()

                history.append(reading.bits)

                if len(history) == STABLE_FRAMES:
                    confirmed_bits = reading.bits
                    flower = int(reading.bits, 2) + 1
                    message = f"{reading.bits}  Flower {flower}"
                    if motor:
                        q = quadrant_for_bits(reading.bits)
                        message += f"  Q{q} {BIN_NAMES[q-1]}"
                else:
                    message = (
                        f"Checking {reading.bits} "
                        f"({len(history)}/{STABLE_FRAMES})"
                    )

            if motor:
                motor.observe(confirmed_bits)
                motor.poll()

            if reading.quad is not None:
                cv2.polylines(
                    frame,
                    [reading.quad.astype(np.int32)],
                    True,
                    (0, 200, 0),
                    2,
                )

            for color, thickness in [
                ((0, 0, 0), 4),
                ((255, 255, 255), 1),
            ]:
                cv2.putText(
                    frame,
                    message,
                    (12, 28),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.58,
                    color,
                    thickness,
                )

            if motor:
                motor_text = ("SIM " if args.dry_run else "MOTOR ") + motor.message
                for color, thickness in [((0, 0, 0), 4), ((255, 255, 255), 1)]:
                    cv2.putText(frame, motor_text, (12, 54), cv2.FONT_HERSHEY_SIMPLEX,
                                0.45, color, thickness)
                cv2.putText(frame, "[ / ] jog   z zero   s STOP   q quit", (12, 78),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 200, 255), 1)
            cv2.imshow("Flower reader", frame)

            preview = (
                reading.card
                if reading.card is not None
                else np.zeros(
                    (SIZE[1], SIZE[0], 3),
                    dtype=np.uint8,
                )
            )
            cv2.imshow("Corrected card", preview)

            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if motor:
                if key == ord("s"):
                    motor.stop()
                    history.clear()
                elif key == ord("z"):
                    motor.zero()
                    history.clear()
                elif key in (ord("["), ord("]")):
                    motor.jog(-JOG_PULSES if key == ord("[") else JOG_PULSES)

            if any(
                cv2.getWindowProperty(
                    name, cv2.WND_PROP_VISIBLE
                ) < 1
                for name in ("Flower reader", "Corrected card")
            ):
                break

    except KeyboardInterrupt:
        pass
    finally:
        if motor:
            motor.close()
        capture.release()
        cv2.destroyAllWindows()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
