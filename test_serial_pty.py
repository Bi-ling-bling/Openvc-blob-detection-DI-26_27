"""Exercise pyserial itself using Linux virtual serial terminals, without a motor."""
import os
import unittest

from quadrant_control import QuadrantController, READY_LINE, JOG_PULSES

try:
    import serial
except ImportError:
    serial = None


@unittest.skipUnless(serial is not None and hasattr(os, "openpty"), "Requires pyserial and POSIX PTYs")
class SerialTerminalTests(unittest.TestCase):
    def setUp(self):
        self.master, self.slave = os.openpty()
        self.port = serial.Serial(os.ttyname(self.slave), 115200, timeout=0, write_timeout=0)
        self.controller = QuadrantController(self.port)
        os.write(self.master, (READY_LINE + "\n").encode())
        self.controller.poll()

    def tearDown(self):
        self.port.close()
        if self.master is not None:
            os.close(self.master)
        os.close(self.slave)

    def test_real_serial_ack_and_completion(self):
        self.controller.zero()
        self.assertEqual(os.read(self.master, 128), b"ZERO 1\n")
        os.write(self.master, b"ACK 1\nDONE 1 ZERO POS 0\n")
        self.controller.poll()
        self.assertTrue(self.controller.calibrated)
        self.controller.observe("1111")
        self.controller.poll()
        self.assertEqual(os.read(self.master, 128), b"Q 2 4\n")
        os.write(self.master, b"ACK 2\n")
        self.controller.poll()
        self.assertNotEqual(self.controller.reached, 4)
        os.write(self.master, b"DONE 2 Q 4 POS 79200\n")
        self.controller.poll()
        self.assertEqual(self.controller.reached, 4)

    def test_real_serial_disconnect_disarms(self):
        os.close(self.master)
        self.master = None
        self.controller.poll()
        self.assertTrue(self.controller.failed)
        self.assertFalse(self.controller.calibrated)

    def test_real_serial_startup_noise_then_jog_ack_done(self):
        self.controller = QuadrantController(self.port)
        os.write(self.master, b"motor-test boot banner\n\x00\xff\n")
        with self.assertLogs("quadrant_control", level="WARNING"):
            self.controller.poll()
        self.assertFalse(self.controller.ready)
        self.assertFalse(self.controller.failed)
        os.write(self.master, (READY_LINE + "\r\n").encode())
        self.controller.poll()
        self.controller.jog(JOG_PULSES)
        self.assertEqual(os.read(self.master, 128), b"JOG 1 1320\n")
        os.write(self.master, b"ACK 1\r\nDONE 1 JOG POS 1320\r\n")
        self.controller.poll()
        self.assertIsNone(self.controller.pending)
        self.assertFalse(self.controller.failed)
        self.assertFalse(self.controller.calibrated)

    def test_real_serial_fragmented_nul_prefixed_ready_then_jog(self):
        self.controller = QuadrantController(self.port)
        os.write(self.master, b"\x00")
        self.controller.poll()
        self.assertFalse(self.controller.ready)
        os.write(self.master, b"\x00" + READY_LINE.encode() + b"\r\n")
        self.controller.poll()
        self.assertTrue(self.controller.ready)
        self.assertFalse(self.controller.calibrated)
        self.controller.jog(JOG_PULSES)
        self.assertEqual(os.read(self.master, 128), b"JOG 1 1320\n")
        os.write(self.master, b"ACK 1\r\nDONE 1 JOG POS 1320\r\n")
        self.controller.poll()
        self.assertIsNone(self.controller.pending)
        self.assertFalse(self.controller.failed)
        self.assertFalse(self.controller.calibrated)


if __name__ == "__main__":
    unittest.main()
