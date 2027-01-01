import unittest

from quadrant_control import (
    QuadrantController, SimulatedTransport, group_for_bits, shortest_delta,
    STEPS_PER_REV, GEAR_REDUCTION, OUTPUT_STEPS_PER_REV, STEPS_PER_QUADRANT,
    JOG_PULSES, MOVE_TIMEOUT, READY_LINE, motion_duration, bin_positions,
)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.transport = SimulatedTransport(lambda: self.now)
        self.controller = QuadrantController(self.transport, lambda: self.now)
        self.controller.poll()

    def advance(self, seconds=60):
        for _ in range(round(seconds * 10)):
            self.now += 0.1
            self.controller.poll()

    def zero(self):
        self.controller.zero()
        self.controller.poll()
        self.assertTrue(self.controller.calibrated)

    def targets(self):
        return [line for line in self.transport.commands if line.startswith("Q ")]

    def test_all_three_patterns(self):
        for bits, group in (("10", 1), ("01", 2), ("11", 3)):
            self.assertEqual(group_for_bits(bits), group)

    def test_default_positions(self):
        self.assertEqual(bin_positions(), (0, 4267, 8533))
        self.assertEqual(bin_positions(reverse=True), (0, 8533, 4267))

    def test_custom_bins(self):
        for angles in [(1, 120, 240), (0, 0, 180), (0, 180, 180), (0, 240, 120), (0, 120, 360),
                       (0, 120), (0, 90, 180, 270), (0, 0.001, 180), (0, 180, 359.999)]:
            with self.assertRaises(ValueError):
                bin_positions(angles)
        positions = bin_positions((0, 81, 180), reverse=True)
        self.assertEqual(positions, (0, 9920, 6400))
        self.controller = QuadrantController(self.transport, lambda: self.now, positions=positions)
        self.transport._emit(READY_LINE)
        self.controller.poll()
        self.zero()
        self.controller.observe("01")
        self.controller.poll()
        self.advance()
        self.assertEqual(self.transport.position, 9920)
        self.assertEqual(self.controller.reached, 2)

    def test_invalid_patterns(self):
        for bits in (None, "", "0", "00", "000", "100", "0011", "1010", "1?", "?0", " 1", "10 ", 10, "ab"):
            with self.subTest(bits=bits):
                with self.assertRaises(ValueError):
                    group_for_bits(bits)
                self.controller.observe(bits)
                self.controller.poll()
                self.assertEqual(self.targets(), [])

    def test_all_shortest_paths_and_wrapped_positions(self):
        for position in range(-2 * OUTPUT_STEPS_PER_REV, 2 * OUTPUT_STEPS_PER_REV + 1, JOG_PULSES):
            for q in range(1, 4):
                delta = shortest_delta(position, q)
                self.assertLessEqual(abs(delta), 6400)
                self.assertEqual((position + delta) % 12800, (0, 4267, 8533)[q - 1])
        self.assertEqual(shortest_delta(0, 2), 4267)
        self.assertEqual(shortest_delta(0, 3), -4267)
        self.assertEqual(shortest_delta(4267, 3), 4266)
        self.assertEqual(shortest_delta(8533, 1), 4267)
        self.assertEqual(shortest_delta(6400, 1), 6400)  # Exact half turn goes positive.
        for q in (0, 4):
            with self.assertRaises(ValueError):
                shortest_delta(0, q)

    def test_4_to_1_output_counts_and_travel_times(self):
        self.assertEqual(STEPS_PER_REV, 3200)
        self.assertEqual(GEAR_REDUCTION, 4)
        self.assertEqual(OUTPUT_STEPS_PER_REV, 12800)
        self.assertEqual(STEPS_PER_QUADRANT, 3200)
        self.assertEqual(JOG_PULSES, 160)
        self.assertAlmostEqual(motion_duration(3200), 1.425)
        self.assertAlmostEqual(motion_duration(6400), 2.225)
        self.assertAlmostEqual(motion_duration(4267), 1.69175)
        self.assertGreater(MOVE_TIMEOUT, motion_duration(6400))

    def test_geared_move_remains_active_midway_then_completes(self):
        self.zero()
        self.controller.observe("11")
        self.controller.poll()
        self.advance(1)
        self.assertIsNotNone(self.controller.pending)
        self.assertFalse(self.controller.failed)
        self.advance(4)
        self.assertEqual(self.controller.reached, 3)
        self.assertEqual(self.transport.position, 8533)
        self.assertFalse(self.controller.failed)

    def test_old_or_mismatched_gear_firmware_never_arms(self):
        for line in ("READY NEED_ZERO GEAR 4 OUTPUT_STEPS 12800", "READY NEED_ZERO", "READY NEED_ZERO GEAR 1 OUTPUT_STEPS 3200"):
            with self.subTest(line=line):
                self.transport = SimulatedTransport(lambda: self.now)
                self.transport.output = bytearray((line + "\n").encode())
                self.controller = QuadrantController(self.transport, lambda: self.now)
                with self.assertLogs("quadrant_control", level="WARNING"):
                    self.controller.poll()
                self.controller.zero()
                self.controller.jog(JOG_PULSES)
                self.assertFalse(self.controller.ready)
                self.assertEqual(self.transport.commands, [])
                with self.assertLogs("quadrant_control", level="ERROR"):
                    self.advance(6.5)
                self.assertTrue(self.controller.failed)
                self.assertIn("GEAR 4", self.controller.fault_reason)

    def test_no_motion_without_zero(self):
        self.controller.observe("11")
        self.advance()
        self.assertEqual(self.targets(), [])

    def test_blank_label_never_moves_after_zero(self):
        self.zero()
        self.controller.observe("00")
        self.advance()
        self.assertIsNone(self.controller.bits)
        self.assertEqual(self.targets(), [])

    def test_all_quadrants_ack_done_and_repeat_suppression(self):
        self.zero()
        for q, bits in enumerate(("10", "01", "11"), 1):
            self.controller.observe(bits)
            self.controller.poll()
            self.advance()
            self.assertEqual(self.controller.reached, q)
            self.assertEqual(self.transport.position, (0, 4267, 8533)[q - 1])
        count = len(self.targets())
        for bits in ("11", None, "00", "11", "11"):
            self.controller.observe(bits)
            self.advance()
        self.assertEqual(len(self.targets()), count)
        self.assertEqual(self.controller.bits, "11")

    def test_only_latest_stable_target_after_inflight_motion(self):
        self.zero()
        self.controller.observe("01")
        self.controller.poll()
        self.controller.observe("10")
        self.controller.observe("11")
        self.advance(160)
        self.assertEqual([line.split()[2] for line in self.targets()], ["2", "3"])
        self.assertEqual(self.controller.reached, 3)

    def test_unreadable_cancels_unsent_target(self):
        self.zero()
        self.controller.observe("01")
        self.controller.poll()
        self.controller.observe("11")
        self.controller.observe(None)
        self.advance()
        self.assertEqual(len(self.targets()), 1)
        self.assertEqual(self.controller.reached, 2)

    def test_stop_preempts_and_requires_new_zero(self):
        self.zero()
        self.controller.observe("11")
        self.controller.poll()
        self.controller.stop()
        self.controller.poll()
        self.assertIsNone(self.transport.motion)
        self.assertFalse(self.controller.calibrated)
        self.controller.observe("11")
        self.advance()
        self.assertEqual(len(self.targets()), 1)
        self.assertFalse(self.controller.failed)

    def test_jog_only_before_zero(self):
        self.controller.jog(-JOG_PULSES)
        self.advance(6)
        self.assertFalse(self.controller.failed)
        self.assertFalse(self.controller.calibrated)
        self.zero()
        before = len(self.transport.commands)
        self.controller.jog(JOG_PULSES)
        self.assertEqual(len(self.transport.commands), before)

    def test_unexpected_reset_invalidates_position(self):
        self.zero()
        self.controller.observe("11")
        self.controller.poll()
        self.transport.motion = None
        self.transport.calibrated = False
        self.transport._emit(READY_LINE)
        self.controller.poll()
        self.assertFalse(self.controller.calibrated)
        self.assertIsNone(self.controller.pending)
        self.assertIsNone(self.controller.bits)

    def test_bad_reply_or_device_fault_fails_closed(self):
        for line in ("garbage", "ACK nope", "FAULT LINK_TIMEOUT NEED_ZERO", "ERR 1 RANGE"):
            with self.subTest(line=line):
                self.setUp()
                self.zero()
                self.transport._emit(line)
                self.controller.poll()
                self.assertTrue(self.controller.failed)
                self.assertFalse(self.controller.calibrated)
                self.assertTrue(self.transport.commands[-1].startswith("STOP "))

    def test_wrong_done_position_is_rejected(self):
        self.zero()
        self.controller.observe("11")
        self.controller.poll()
        token = self.controller.pending.token
        self.transport._emit(f"DONE {token} Q 3 POS 0")
        self.controller.poll()
        self.assertTrue(self.controller.failed)

    def test_serial_read_and_write_failures(self):
        self.zero()
        self.transport.read = lambda size: (_ for _ in ()).throw(OSError("USB unplugged"))
        self.controller.poll()
        self.assertTrue(self.controller.failed)
        self.setUp()
        self.transport.write = lambda data: (_ for _ in ()).throw(OSError("USB unplugged"))
        self.controller.zero()
        self.assertTrue(self.controller.failed)

    def test_no_ack_timeout(self):
        self.transport.write = lambda data: len(data)
        self.controller.zero()
        self.advance(2.5)
        self.assertTrue(self.controller.failed)

    def test_heartbeat_and_boot_timeouts(self):
        self.transport.write = lambda data: len(data)
        self.advance(3.5)
        self.assertTrue(self.controller.failed)
        self.setUp()
        self.controller.ready = False
        self.transport.output.clear()
        self.advance(6.5)
        self.assertTrue(self.controller.failed)

    def test_done_timeout_despite_live_heartbeat(self):
        self.zero()
        self.controller.observe("11")
        self.controller.poll()
        end, position, reply = self.transport.motion
        self.transport.motion = (end + 100, position, reply)
        self.advance(MOVE_TIMEOUT + 1)
        self.assertTrue(self.controller.failed)

    def test_fragmented_serial_replies(self):
        self.controller.zero()
        output = bytes(self.transport.output)
        self.transport.output.clear()
        for value in output:
            self.transport.output.append(value)
            self.controller.poll()
        self.assertTrue(self.controller.calibrated)

    def test_startup_chatter_then_ready_allows_calibration_and_jog(self):
        self.transport = SimulatedTransport(lambda: self.now)
        self.transport.output = bytearray(b"old test banner\r\n\x00\xff\r\nACK 90\nDONE 90 ZERO POS 0\n")
        self.controller = QuadrantController(self.transport, lambda: self.now)
        with self.assertLogs("quadrant_control", level="WARNING"):
            self.controller.poll()
        self.assertFalse(self.controller.ready)
        self.assertFalse(self.controller.calibrated)
        self.assertFalse(self.controller.failed)
        self.controller.zero()
        self.controller.jog(JOG_PULSES)
        self.assertEqual(self.transport.commands, [])
        self.transport._emit(READY_LINE)
        self.controller.poll()
        self.controller.jog(JOG_PULSES)
        self.advance(6)
        self.assertEqual(self.transport.position, JOG_PULSES)
        self.assertFalse(self.controller.failed)
        self.assertFalse(self.controller.calibrated)
        self.zero()

    def test_old_firmware_times_out_with_upload_instructions(self):
        self.transport.output = bytearray(b"Starting continuous motor test\n")
        self.controller = QuadrantController(self.transport, lambda: self.now)
        with self.assertLogs("quadrant_control", level="WARNING") as captured:
            self.advance(6.5)
        self.assertTrue(self.controller.failed)
        self.assertFalse(self.controller.calibrated)
        self.assertIn("Upload quadrant_positioner.ino", self.controller.fault_reason)
        self.assertIn("Starting continuous motor test", self.controller.fault_reason)
        self.assertIn("115200", self.controller.fault_reason)
        self.assertIn("Upload quadrant_positioner.ino", "\n".join(captured.output))
        self.assertFalse(any(command.startswith(("Q ", "JOG ", "ZERO "))
                             for command in self.transport.commands))

    def test_user_reported_fragmented_nul_prefix_then_jog(self):
        self.transport.output = bytearray(b"\x00")
        self.controller = QuadrantController(self.transport, lambda: self.now)
        self.controller.poll()
        self.assertFalse(self.controller.ready)
        self.assertEqual(self.transport.commands, [])
        self.transport.output.extend(b"\x00" + READY_LINE.encode() + b"\r\n")
        with self.assertLogs("quadrant_control", level="INFO"):
            self.controller.poll()
        self.assertTrue(self.controller.ready)
        self.assertFalse(self.controller.calibrated)
        self.assertFalse(self.controller.failed)
        self.assertEqual(self.transport.commands, [])
        self.controller.jog(JOG_PULSES)
        self.advance(6)
        self.assertEqual(self.transport.position, JOG_PULSES)
        self.assertIsNone(self.controller.pending)
        self.assertFalse(self.controller.calibrated)
        self.assertFalse(self.controller.failed)

    def test_embedded_nul_suffix_and_other_ready_prefixes_never_arm(self):
        ready = READY_LINE.encode()
        for raw in (ready.replace(b"READY", b"REA\x00DY") + b"\n", ready + b"\x00\n",
                    b"debug " + ready + b"\n", b"\xff" + ready + b"\n"):
            with self.subTest(raw=raw):
                self.transport.output = bytearray(raw)
                self.controller = QuadrantController(self.transport, lambda: self.now)
                with self.assertLogs("quadrant_control", level="WARNING"):
                    self.controller.poll()
                self.controller.zero()
                self.controller.jog(JOG_PULSES)
                self.assertFalse(self.controller.ready)
                self.assertFalse(self.controller.calibrated)
                self.assertEqual(self.transport.commands, [])

    def test_nul_prefixed_ready_after_handshake_still_disarms(self):
        self.zero()
        self.transport.output.extend(b"\x00" + READY_LINE.encode() + b"\r\n")
        with self.assertLogs("quadrant_control", level="ERROR"):
            self.controller.poll()
        self.assertTrue(self.controller.failed)
        self.assertFalse(self.controller.calibrated)
        self.assertIn("\\x00READY", self.controller.fault_reason)

    def test_control_bytes_after_ready_are_visible_and_still_disarm(self):
        self.transport.output.extend(b"\x00\n")
        with self.assertLogs("quadrant_control", level="ERROR") as captured:
            self.controller.poll()
        self.assertTrue(self.controller.failed)
        self.assertIn("\\x00", self.controller.fault_reason)
        self.assertIn("\\x00", "\n".join(captured.output))
        self.assertIn("see terminal", self.controller.message)

    def test_non_ascii_after_ready_still_disarms(self):
        self.transport.output.extend(b"\xff\n")
        with self.assertLogs("quadrant_control", level="ERROR"):
            self.controller.poll()
        self.assertTrue(self.controller.failed)
        self.assertIn("Non-ASCII", self.controller.fault_reason)

    def test_serial_debug_logs_complete_rx_and_tx(self):
        with self.assertLogs("quadrant_control", level="DEBUG") as captured:
            self.zero()
        output = "\n".join(captured.output)
        self.assertIn("Arduino TX: 'ZERO 1'", output)
        self.assertIn("DONE 1 ZERO POS 0", output)


if __name__ == "__main__":
    unittest.main()
