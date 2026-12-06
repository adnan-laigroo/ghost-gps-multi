import signal
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from physical_device_manager import PhysicalDeviceManager, stop_location_process


class FakeInput:
    def __init__(self, error=None):
        self.error = error
        self.writes = []
        self.flushed = False

    def write(self, value):
        if self.error:
            raise self.error
        self.writes.append(value)

    def flush(self):
        self.flushed = True


class FakeProcess:
    def __init__(self, stdin=None, signal_error=None):
        self.stdin = stdin
        self.signal_error = signal_error
        self.returncode = None
        self.signals = []
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.returncode

    def send_signal(self, sig):
        self.signals.append(sig)
        if self.signal_error:
            raise self.signal_error

    def wait(self, timeout=None):
        self.returncode = 0
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -1

    def kill(self):
        self.killed = True
        self.returncode = -9


class WorkerStopTests(unittest.TestCase):
    def test_stop_sends_newline_to_worker(self):
        stdin = FakeInput()
        process = FakeProcess(stdin=stdin)

        error = stop_location_process(process)

        self.assertIsNone(error)
        self.assertEqual(stdin.writes, [b"\n"])
        self.assertTrue(stdin.flushed)
        self.assertFalse(process.terminated)

    def test_posix_stop_sends_sigint(self):
        process = FakeProcess()

        error = stop_location_process(process)

        self.assertIsNone(error)
        self.assertEqual(process.signals, [signal.SIGINT])
        self.assertFalse(process.terminated)

    def test_unsupported_signal_falls_back_to_terminate(self):
        process = FakeProcess(signal_error=ValueError("Unsupported signal: 2"))

        error = stop_location_process(process)

        self.assertIsNone(error)
        self.assertTrue(process.terminated)
        self.assertEqual(process.poll(), 0)

    def test_live_location_change_is_sent_without_restarting_session(self):
        manager = PhysicalDeviceManager()
        stdin = FakeInput()
        process = FakeProcess(stdin=stdin)
        manager._devices["iphone-1"] = {"connection_status": "connected", "pairing_status": "paired"}
        manager._workers["iphone-1"] = {"status": "running", "process": process, "latitude": 20.0, "longitude": 78.0}

        device = manager.set_location("iphone-1", 51.5072, -0.1276, "London")

        self.assertEqual(len(stdin.writes), 1)
        command = json.loads(stdin.writes[0])
        self.assertEqual(command, {"action": "set", "latitude": 51.5072, "longitude": -0.1276})
        self.assertEqual(device["simulation_status"], "running")
        self.assertEqual(device["latitude"], 51.5072)
        self.assertEqual(manager._devices["iphone-1"]["latitude"], 51.5072)
        self.assertFalse(process.terminated)

    def test_offline_device_rejects_location_change(self):
        manager = PhysicalDeviceManager()
        manager._devices["iphone-1"] = {"connection_status": "disconnected", "pairing_status": "paired"}

        with self.assertRaisesRegex(ValueError, "iPhone is offline"):
            manager.set_location("iphone-1", 51.5072, -0.1276)

    def test_offline_device_rejects_start(self):
        manager = PhysicalDeviceManager()
        manager._devices["iphone-1"] = {"connection_status": "disconnected", "pairing_status": "paired"}

        with self.assertRaisesRegex(ValueError, "iPhone is offline"):
            manager.set_session("iphone-1", True)

    def test_windows_wifi_hint_explains_classic_itunes_pairing(self):
        with patch("physical_device_manager.sys.platform", "win32"):
            hint = PhysicalDeviceManager.discovery_hint([])

        self.assertIn("classic desktop iTunes", hint)
        self.assertIn("same Wi-Fi alone is not enough", hint)

    def test_restore_can_clear_without_an_in_memory_worker(self):
        manager = PhysicalDeviceManager()
        manager._devices["iphone-1"] = {"connection_status": "connected", "pairing_status": "paired"}

        with patch("physical_device_manager.subprocess.run", return_value=SimpleNamespace(returncode=0)) as run:
            device = manager._stop_one("iphone-1", clear=True)

        self.assertEqual(device["simulation_status"], "stopped")
        self.assertIn("simulate-location", run.call_args.args[0])
        self.assertIn("clear", run.call_args.args[0])

    def test_offline_clear_error_tells_user_to_reconnect(self):
        manager = PhysicalDeviceManager()
        manager._devices["iphone-1"] = {"connection_status": "disconnected", "pairing_status": "paired"}

        failed_command = SimpleNamespace(returncode=1, stderr="Device not found: usbmux", stdout="")
        with patch("physical_device_manager.subprocess.run", return_value=failed_command):
            device = manager._stop_one("iphone-1", clear=True)

        self.assertEqual(device["simulation_status"], "error")
        self.assertIn("Reconnect it", device["error"])


if __name__ == "__main__":
    unittest.main()
