"""Regression checks for the existing card design and the motor integration."""
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import flower_reader as reader
from quadrant_control import QuadrantController, SimulatedTransport


def card_image(bits):
    scale = 7
    frame = np.full((80 * scale, 120 * scale, 3), 180, np.uint8)
    card = frame[10 * scale:70 * scale, 10 * scale:110 * scale]
    card[:] = 255
    cv2.rectangle(card, (3 * scale, 3 * scale), (97 * scale, 57 * scale), (0, 0, 0), -1)
    cv2.rectangle(card, (5 * scale, 5 * scale), (95 * scale, 55 * scale), (255, 255, 255), -1)
    cv2.rectangle(card, (12 * scale, 12 * scale), (18 * scale, 18 * scale), (0, 0, 0), -1)
    # Positions are written out so the reader's constants are checked, not reused.
    for x, bit in zip((30, 70), bits):
        if bit == "1":
            cv2.circle(card, (x * scale, 36 * scale), 12 * scale, (0, 0, 0), -1)
    return frame


def old_card_image(bits):
    """An earlier four-dot card: 8 mm dots at x=20/40/60/80, y=35 mm."""
    frame = card_image("00")
    for x, bit in zip((20, 40, 60, 80), bits):
        if bit == "1":
            cv2.circle(frame, ((10 + x) * 7, (10 + 35) * 7), 4 * 7, (0, 0, 0), -1)
    return frame


CODES = ("10", "01", "11")


class ReaderTests(unittest.TestCase):
    def test_group_cards_all_codes_in_four_orientations(self):
        for bits in CODES:
            for rotation in range(4):
                with self.subTest(bits=bits, rotation=rotation):
                    result = reader.detect_card(np.rot90(card_image(bits), rotation).copy())
                    self.assertEqual(result.bits, bits, result.message)

    def test_small_tilted_labels_blur_and_low_contrast(self):
        transform = cv2.getPerspectiveTransform(
            np.float32([[0, 0], [840, 0], [840, 560], [0, 560]]),
            np.float32([[40, 50], [808, 3], [815, 543], [0, 485]]))
        for bits in CODES:
            tilted = cv2.warpPerspective(card_image(bits), transform, (840, 560),
                                         borderValue=(190, 190, 190))
            for width, blur, contrast in [(180, 0.7, 0.6), (240, 1, 0.42)]:
                with self.subTest(bits=bits, width=width):
                    small = cv2.resize(tilted, (width, width*2//3), interpolation=cv2.INTER_AREA)
                    small = cv2.GaussianBlur(small, (5, 5), blur)
                    small = np.uint8(small*contrast + 200*(1-contrast))
                    frame = cv2.copyMakeBorder(small, 60, 60, 64, 64, cv2.BORDER_CONSTANT,
                                               value=(175, 175, 175))
                    self.assertEqual(reader.detect_card(frame).bits, bits)

    def test_small_label_in_full_hd_frame(self):
        frame = np.full((1080, 1920, 3), 180, np.uint8)
        frame[400:520, 1200:1380] = cv2.resize(
            card_image("01"), (180, 120), interpolation=cv2.INTER_AREA)
        result = reader.detect_card(frame)
        self.assertEqual(result.bits, "01")
        np.testing.assert_allclose(result.quad.mean(axis=0), [1290, 460], atol=3)

    def test_uneven_lighting_and_small_print_shift(self):
        # Left dot printed 1 mm off in x and y, under a strong light gradient.
        frame = card_image("01")
        cv2.circle(frame, (41*7, 47*7), 12*7, (0, 0, 0), -1)
        for low, high in ((0.36, 1), (1, 0.36)):
            gradient = np.linspace(low, high, frame.shape[1])[None, :, None]
            result = reader.detect_card(np.uint8(frame * gradient))
            self.assertEqual(result.bits, "11", result.message)

    def test_uncertain_ink_and_missing_marker_are_rejected(self):
        # A small black spot and a faint full-size dot in the empty left position.
        for radius, shade in [(12, 0), (84, 218)]:
            frame = card_image("01")
            cv2.circle(frame, (280, 322), radius, (shade,)*3, -1)
            self.assertIsNone(reader.detect_card(frame).bits)
        frame = card_image("11")
        frame[150:200, 150:200] = 255
        self.assertIsNone(reader.detect_card(frame).bits)

    def test_blank_card_is_not_a_group(self):
        for rotation in range(4):
            result = reader.detect_card(np.rot90(card_image("00"), rotation).copy())
            self.assertIsNone(result.bits)
            self.assertEqual(result.message, "No dots: not a valid group")
            self.assertIsNotNone(result.quad)

    def test_all_sixteen_old_four_dot_cards_are_rejected(self):
        for number in range(16):
            bits = f"{number:04b}"
            for rotation in range(4):
                with self.subTest(bits=bits, rotation=rotation):
                    result = reader.detect_card(np.rot90(old_card_image(bits), rotation).copy())
                    self.assertIsNone(result.bits, result.message)
                    # Rejected for its dots, not because the card was missed.
                    self.assertIsNotNone(result.quad)

    def test_two_labels_are_ambiguous_even_with_matching_bits(self):
        for first, second in (("10", "10"), ("10", "01"), ("11", "00"), ("00", "11")):
            with self.subTest(first=first, second=second):
                frame = np.hstack([card_image(first), card_image(second)])
                result = reader.detect_card(frame)
                self.assertIsNone(result.bits)
                self.assertIn("Multiple cards", result.message)

    def test_generated_template_matches_detector_geometry(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cards.html"
            reader.write_templates(path)
            html = path.read_text(encoding="utf-8")
        cards = re.findall(r"<svg.*?</svg>", html, re.S)
        self.assertEqual(len(cards), 3)
        self.assertEqual(html.count("<section>"), 1)
        self.assertEqual(reader.DOTS, [(30, 36), (70, 36)])
        self.assertEqual(reader.DOT_RADIUS, 12)
        for bits, svg in zip(CODES, cards):
            self.assertIn('width="100mm" height="60mm"', svg)
            self.assertIn('<rect x="12" y="12" width="6" height="6" fill="black"/>', svg)
            circles = re.findall(r'<circle cx="(\d+)" cy="(\d+)" r="(\d+)"', svg)
            expected = [(str(x), str(y), str(reader.DOT_RADIUS))
                        for (x, y), bit in zip(reader.DOTS, bits) if bit == "1"]
            self.assertEqual(circles, expected)

    def test_missing_card_is_not_zero_code(self):
        self.assertIsNone(reader.detect_card(np.full((480, 640, 3), 255, np.uint8)).bits)

    def test_camera_loop_requires_five_consecutive_readings(self):
        # Break the first run with an unreadable frame, then confirm group 3.
        readings = ["11"] * 4 + [None] + ["11"] * 5
        transport = SimulatedTransport()
        motor = QuadrantController(transport)
        motor.poll()
        motor.zero()
        motor.poll()
        commands_at_frame = []

        class Capture:
            index = 0

            def isOpened(self):
                return True

            def read(self):
                commands_at_frame.append(len([c for c in transport.commands if c.startswith("Q ")]))
                if self.index == len(readings):
                    return False, None
                self.index += 1
                return True, np.zeros((480, 640, 3), np.uint8)

            def release(self):
                pass

        with (patch.object(sys, "argv", ["flower_reader.py", "--dry-run"]),
              patch.object(reader, "open_controller", return_value=motor),
              patch.object(reader, "detect_card", side_effect=[reader.Reading("test", bits=b) for b in readings]),
              patch.object(cv2, "VideoCapture", return_value=Capture()),
              patch.object(cv2, "namedWindow"), patch.object(cv2, "imshow"),
              patch.object(cv2, "waitKey", return_value=-1),
              patch.object(cv2, "getWindowProperty", return_value=1),
              patch.object(cv2, "destroyAllWindows")):
            self.assertEqual(reader.main(), 0)
        self.assertEqual(commands_at_frame, [0] * 10 + [1])
        self.assertTrue(transport.commands[-1].startswith("STOP "))


if __name__ == "__main__":
    unittest.main()
