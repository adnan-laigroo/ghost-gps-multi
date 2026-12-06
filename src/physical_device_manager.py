"""Physical iPhone discovery and isolated location-test workers.

Uses the installed pymobiledevice3 CLI as a per-UDID worker. Each device gets its
own subprocess, state, target and lifecycle. This avoids GeoPort's legacy shared
module globals. The CLI uses Apple's developer-service location simulation and
must be used only with devices you own or are authorized to test.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path


VERSION_RE = re.compile(r"^(\d+)(?:\.(\d+))?")


def stop_location_process(process) -> str | None:
    """Ask a location worker to close cleanly; force-stop only if that fails."""
    if process is None or process.poll() is not None:
        return None
    try:
        if process.stdin is not None:
            process.stdin.write(b"\n")
            process.stdin.flush()
        else:
            process.send_signal(signal.SIGINT)
        process.wait(timeout=6)
        return None
    except (BrokenPipeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        try:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired) as terminate_error:
            if process.poll() is None:
                return f"Could not stop the location worker: {terminate_error or exc}"
        return None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class PhysicalDeviceManager:
    def __init__(self):
        self._lock = threading.RLock()
        self._devices: dict[str, dict] = {}
        self._workers: dict[str, dict] = {}
        self._log_dir = Path(tempfile.gettempdir()) / "ghost-gps-multi-logs"
        self._log_dir.mkdir(parents=True, exist_ok=True)
        if getattr(sys, "frozen", False):
            self._cli = [sys.executable, "--pmd-cli"]
            self._location_cli = [sys.executable, "--pmd-location-cli"]
        else:
            self._cli = [sys.executable, "-m", "pymobiledevice3"]
            self._location_cli = [sys.executable, str(Path(__file__).with_name("ghost_multi_app.py")), "--pmd-location-cli"]

    def discover(self) -> list[dict]:
        """Refresh USB and paired Wi-Fi devices, including Bonjour on Windows."""
        try:
            mux_devices, wifi_devices = asyncio.run(self._discover_transports())
        except RuntimeError:
            # Flask may be embedded in a host that already owns an event loop.
            return self.list_devices(error="Device discovery cannot run inside an active event loop")
        except Exception as exc:
            return self.list_devices(error=f"Device discovery failed: {exc}")

        found: dict[str, dict] = {}
        wifi_ids = {str(device.get("udid")) for device in wifi_devices}
        usb_ids = {str(device.serial) for device in mux_devices if getattr(device, "is_usb", False)}
        # usbmux may report one UDID over both USB and Network. Keep one logical
        # device row and prefer its cable transport while the cable is present.
        ordered_devices = sorted(mux_devices, key=lambda d: 0 if getattr(d, "is_usb", False) else 1)
        for mux_device in ordered_devices:
            udid = str(mux_device.serial)
            if udid in found:
                continue
            info = self._read_device_info(udid)
            version = info.get("ProductVersion")
            model = info.get("ProductType") or "iPhone / iPad"
            name = info.get("DeviceName") or f"iPhone {udid[-6:]}"
            version_text = str(version or "Unknown")
            worker = self._workers.get(udid)
            found[udid] = {
                "id": udid,
                "udid": udid,
                "name": name,
                "model": model,
                "ios_version": version_text,
                "transport": getattr(mux_device, "connection_type", "Unknown"),
                "wifi_available": udid in wifi_ids or getattr(mux_device, "connection_type", "").lower() == "network",
                "usb_available": udid in usb_ids,
                "simulation_transport": (worker or {}).get("transport_mode"),
                "connection_note": (worker or {}).get("connection_note"),
                "connection_status": "connected",
                "pairing_status": info.get("pairing_status", "unknown"),
                "simulation_status": (worker or {}).get("status", "stopped"),
                "latitude": (worker or {}).get("latitude"),
                "longitude": (worker or {}).get("longitude"),
                "location_label": (worker or {}).get("label") or "No test target",
                "session_id": (worker or {}).get("session_id"),
                "last_seen": utc_now(),
                "mode": "physical",
                "error": info.get("error") or (worker or {}).get("error"),
            }
        # Apple Devices from the Microsoft Store does not expose Wi-Fi devices
        # through usbmux on Windows. Bonjour/mobdev2 is an independent fallback.
        for network_device in wifi_devices:
            udid = str(network_device["udid"])
            if udid in found:
                found[udid]["wifi_available"] = True
                continue
            info = network_device["info"]
            worker = self._workers.get(udid)
            found[udid] = {
                "id": udid,
                "udid": udid,
                "name": info.get("DeviceName") or f"iPhone {udid[-6:]}",
                "model": info.get("ProductType") or "iPhone / iPad",
                "ios_version": str(info.get("ProductVersion") or "Unknown"),
                "transport": "Wi-Fi",
                "wifi_available": True,
                "usb_available": False,
                "simulation_transport": (worker or {}).get("transport_mode"),
                "connection_note": (worker or {}).get("connection_note"),
                "connection_status": "connected",
                "pairing_status": "paired",
                "simulation_status": (worker or {}).get("status", "stopped"),
                "latitude": (worker or {}).get("latitude"),
                "longitude": (worker or {}).get("longitude"),
                "location_label": (worker or {}).get("label") or "No test target",
                "session_id": (worker or {}).get("session_id"),
                "last_seen": utc_now(),
                "mode": "physical",
                "error": (worker or {}).get("error"),
            }
        with self._lock:
            # Keep active sessions visible if a brief discovery miss occurs.
            for udid, worker in self._workers.items():
                if udid not in found and worker.get("status") in {"starting", "running", "stopping", "error"}:
                    previous = self._devices.get(udid, {})
                    found[udid] = {
                        **previous,
                        **self._public_worker(udid, worker),
                        "connection_status": "disconnected",
                        "transport": "Disconnected",
                        "wifi_available": False,
                        "usb_available": False,
                    }
            self._devices = found
            return deepcopy(list(found.values()))

    @staticmethod
    async def _discover_transports():
        from pymobiledevice3.usbmux import list_devices

        try:
            mux_devices = await list_devices()
        except Exception:
            # A broken Windows usbmux service must not prevent the independent
            # Bonjour route from discovering a paired phone over Wi-Fi.
            mux_devices = []
        wifi_devices = []
        if sys.platform == "win32":
            from pymobiledevice3.lockdown import get_mobdev2_lockdowns

            lockdowns = get_mobdev2_lockdowns(only_paired=True, timeout=1.5)
            try:
                async for _address, lockdown in lockdowns:
                    try:
                        wifi_devices.append({"udid": lockdown.udid, "info": lockdown.short_info})
                    finally:
                        await lockdown.close()
            finally:
                await lockdowns.aclose()
        return mux_devices, wifi_devices

    def _read_device_info(self, udid: str) -> dict:
        async def query():
            from pymobiledevice3.lockdown import create_using_usbmux
            client = await create_using_usbmux(serial=udid, autopair=False)
            try:
                return client.short_info
            finally:
                await client.close()
        try:
            info = asyncio.run(query())
            info["pairing_status"] = "paired"
            return info
        except Exception as exc:
            return {"pairing_status": "not confirmed", "error": str(exc)[:300]}

    def list_devices(self, error: str | None = None) -> list[dict]:
        with self._lock:
            values = deepcopy(list(self._devices.values()))
        if error:
            for value in values:
                value["error"] = error
        return values

    @staticmethod
    def discovery_hint(devices: list[dict]) -> str | None:
        if devices:
            return None
        if sys.platform == "win32":
            try:
                from pymobiledevice3.osu.os_utils import get_os_utils
                daemon = get_os_utils().usbmux_daemon()
                if daemon is not None and daemon.discovers_over_wifi is False:
                    return (
                        "Windows' Apple Devices service does not list Wi-Fi iPhones through usbmux. Connect by USB and start a test once; "
                        "Ghost GPS Multi will enable its Wi-Fi developer tunnel and use Bonjour discovery. Keep both devices on the same "
                        "private network and allow GhostGPSMulti.exe through Windows Firewall."
                    )
            except Exception:
                pass
            return (
                "Pair by USB and start a test once so Ghost GPS Multi can enable the iPhone's Wi-Fi developer tunnel. "
                "Keep the phone and PC on the same private network and allow GhostGPSMulti.exe through Windows Firewall."
            )
        return "Pair the iPhone over USB first, then start a test once to prepare its Wi-Fi developer tunnel. Keep both devices on the same network."

    @staticmethod
    def _validate_location(latitude, longitude) -> tuple[float, float]:
        try:
            lat, lon = float(latitude), float(longitude)
        except (TypeError, ValueError):
            raise ValueError("Latitude and longitude must be numbers")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Coordinates are outside valid latitude/longitude bounds")
        return lat, lon

    def set_location(self, udid: str, latitude, longitude, label: str | None = None) -> dict:
        lat, lon = self._validate_location(latitude, longitude)
        with self._lock:
            if udid not in self._devices:
                raise KeyError("Physical device not found. Refresh the device list first.")
            if self._devices[udid].get("connection_status") != "connected":
                raise ValueError("iPhone is offline. Reconnect it by USB or paired Wi-Fi before applying a location.")
            worker = self._workers.setdefault(udid, {})
            running = worker.get("status") in {"starting", "running"}
            if running:
                process = worker.get("process")
                if process is None or process.poll() is not None:
                    raise ValueError("Location worker ended. Reconnect the iPhone, stop and restore, then try again.")
                if process.stdin is None:
                    raise ValueError("Location worker cannot accept live updates. Stop and restart the session first.")
                try:
                    message = json.dumps({"action": "set", "latitude": lat, "longitude": lon}).encode("utf-8") + b"\n"
                    process.stdin.write(message)
                    process.stdin.flush()
                except (BrokenPipeError, OSError, ValueError) as exc:
                    raise ValueError(f"Could not send the new target to the active location session: {exc}") from exc
            worker.update(latitude=lat, longitude=lon, label=str(label or "Custom point")[:80], error=None)
            self._devices[udid].update(latitude=lat, longitude=lon, location_label=worker["label"])
            return self._public_device(udid)

    def set_session(self, udid: str, active: bool) -> dict:
        with self._lock:
            if udid not in self._devices:
                raise KeyError("Physical device not found. Refresh the device list first.")
            device = self._devices[udid]
            if active and device.get("connection_status") != "connected":
                raise ValueError("iPhone is offline. Reconnect it by USB or paired Wi-Fi before starting a session.")
            if active and device.get("pairing_status") != "paired":
                raise ValueError("Pair this iPhone with the computer first. Unlock it and accept Trust This Computer, then refresh.")
            if active and device.get("latitude") is None:
                raise ValueError("Set a target location before starting a session")
        if active:
            return self._start_one(udid)
        return self._stop_one(udid, clear=True)

    def _run_pmd(self, args: list[str], timeout: float = 20) -> tuple[bool, str]:
        try:
            result = subprocess.run([*self._cli, *args], capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)
        if result.returncode == 0:
            return True, ""
        return False, (result.stderr or result.stdout or "pymobiledevice3 command failed")[-800:].strip()

    def _prepare_wifi_handoff(self, udid: str, usb_available: bool) -> tuple[bool, str]:
        """Enable paired Wi-Fi and its developer tunnel, then verify Bonjour reachability."""
        if usb_available:
            enabled, error = self._run_pmd(["lockdown", "wifi-connections", "on", "--udid", udid])
            if not enabled:
                return False, f"Could not enable iPhone Wi-Fi connections: {error}"
            pair_args = ["lockdown", "remotepairing", "--pair", "--udid", udid]
        else:
            # If the Windows Apple Devices service missed Wi-Fi discovery, the
            # direct Bonjour Lockdown connection can still bootstrap the RSD pair.
            pair_args = ["lockdown", "remotepairing", "--pair", "--mobdev2", "--udid", udid]

        paired, error = self._run_pmd(pair_args)
        if not paired:
            return False, f"Could not prepare the iPhone's Wi-Fi developer tunnel: {error}"

        try:
            if self._probe_remote_pairing(udid):
                return True, ""
        except Exception as exc:
            return False, f"Wi-Fi developer tunnel probe failed: {exc}"
        return False, "The iPhone did not answer its RemotePairing Wi-Fi advertisement."

    @staticmethod
    def _probe_remote_pairing(udid: str) -> bool:
        async def probe():
            from pymobiledevice3.remote.tunnel_service import get_remote_pairing_tunnel_services

            services = await get_remote_pairing_tunnel_services(
                bonjour_timeout=2.0, udid=udid, first_address_only=True
            )
            try:
                return bool(services)
            finally:
                for service in services:
                    await service.close()

        return asyncio.run(probe())

    def _start_one(self, udid: str, transport_mode: str | None = None, connection_note: str | None = None) -> dict:
        with self._lock:
            existing = self._workers.get(udid, {})
            if existing.get("status") in {"starting", "running"} and existing.get("process") and existing["process"].poll() is None:
                return self._public_device(udid)
            device = self._devices[udid]
            version = VERSION_RE.match(device.get("ios_version", ""))
            if not version or int(version.group(1)) < 17:
                raise ValueError("This first physical adapter supports iOS 17 and later")
            lat, lon = existing.get("latitude"), existing.get("longitude")
            if lat is None or lon is None:
                raise ValueError("Set a target location before starting a session")

            usb_available = bool(device.get("usb_available") or device.get("transport") == "USB")
            wifi_available = bool(device.get("wifi_available") or device.get("transport") in {"Wi-Fi", "Network"})

        if transport_mode is None:
            wifi_ready, wifi_error = self._prepare_wifi_handoff(udid, usb_available)
            if wifi_ready:
                transport_mode = "Wi-Fi"
                connection_note = None
            elif usb_available:
                transport_mode = "USB"
                connection_note = f"Wi-Fi handoff is unavailable ({wifi_error}); keep USB connected for this session."
            elif wifi_available:
                raise ValueError(f"Wi-Fi developer tunnel is unavailable: {wifi_error}")
            else:
                raise ValueError("Connect by USB or paired Wi-Fi before starting a session.")

        with self._lock:
            device = self._devices[udid]
            if device.get("connection_status") != "connected":
                raise ValueError("iPhone disconnected before the location session could start. Reconnect and try again.")
            session_id = os.urandom(8).hex()
            log_path = self._log_dir / f"{udid.replace('/', '_')}-{session_id}.log"
            output = open(log_path, "ab", buffering=0)
            command = [*self._location_cli, "developer", "dvt", "simulate-location", "set"]
            if transport_mode == "Wi-Fi":
                command.append("--remotepairing")
            command.extend(["--udid", udid, "--", str(lat), str(lon)])
            try:
                process = subprocess.Popen(
                    command,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.PIPE,
                )
            except Exception:
                output.close()
                raise
            worker = {"process": process, "output": output, "log_path": str(log_path), "status": "starting",
                      "session_id": session_id, "latitude": lat, "longitude": lon,
                      "label": existing.get("label"), "error": None, "started_at": utc_now(),
                      "transport_mode": transport_mode, "connection_note": connection_note}
            self._workers[udid] = worker
            thread = threading.Thread(target=self._watch_process, args=(udid, session_id), daemon=True,
                                      name=f"gps-{udid[-6:]}")
            worker["thread"] = thread
            thread.start()
            return self._public_device(udid)

    def _watch_process(self, udid: str, session_id: str) -> None:
        with self._lock:
            start_worker = self._workers.get(udid, {})
            startup_transport = start_worker.get("transport_mode")
        deadline = time.monotonic() + (30 if startup_transport == "Wi-Fi" else 60)
        ready_marker = "Ghost GPS Multi keep-alive active:"
        while time.monotonic() < deadline:
            with self._lock:
                worker = self._workers.get(udid)
                if not worker or worker.get("session_id") != session_id or worker.get("status") != "starting":
                    return
                process = worker.get("process")
                log_path = worker.get("log_path")
                if process is None:
                    return
                code = process.poll()

            log = self._read_log(log_path, 4000) or ""
            if code is not None:
                error = log or f"Location worker exited ({code}) before confirming its refresh loop"
                fallback_to_usb = False
                with self._lock:
                    worker = self._workers.get(udid)
                    if worker and worker.get("session_id") == session_id and worker.get("status") == "starting":
                        fallback_to_usb = (
                            worker.get("transport_mode") == "Wi-Fi"
                            and bool(self._devices.get(udid, {}).get("usb_available")
                                     or self._devices.get(udid, {}).get("transport") == "USB")
                        )
                        worker.update(status="error", error=error, process=None)
                        if worker.get("output"):
                            worker["output"].close()
                            worker["output"] = None
                if fallback_to_usb:
                    self._restart_on_usb_after_wifi_failure(udid, error)
                return

            if ready_marker in log:
                with self._lock:
                    worker = self._workers.get(udid)
                    if worker and worker.get("session_id") == session_id and worker.get("status") == "starting":
                        worker["status"] = "running"
                        worker["error"] = None
                break

            time.sleep(0.25)

        with self._lock:
            worker = self._workers.get(udid)
            if not worker or worker.get("session_id") != session_id:
                return
            if worker.get("status") == "starting":
                process = worker.get("process")
                output = worker.get("output")
                log_path = worker.get("log_path")
                worker["status"] = "stopping"
            else:
                process = None
                output = None
                log_path = None

        if process is not None:
            if process.poll() is None:
                try:
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=2)
                except OSError:
                    pass
            if output:
                output.close()
            error = self._read_log(log_path, 1000) or "Timed out waiting for the location refresh loop to start"
            with self._lock:
                worker = self._workers.get(udid)
                if worker and worker.get("session_id") == session_id and worker.get("status") == "stopping":
                    worker.update(status="error", error=error, process=None, output=None)
                    fallback_to_usb = (
                        worker.get("transport_mode") == "Wi-Fi"
                        and bool(self._devices.get(udid, {}).get("usb_available")
                                 or self._devices.get(udid, {}).get("transport") == "USB")
                    )
                else:
                    fallback_to_usb = False
            if fallback_to_usb:
                self._restart_on_usb_after_wifi_failure(udid, error)
            return

        # Keep watching after startup so a later DVT/USB failure cannot leave a
        # stale RUNNING badge on the dashboard.
        while True:
            with self._lock:
                worker = self._workers.get(udid)
                if not worker or worker.get("session_id") != session_id or worker.get("status") != "running":
                    return
                process = worker.get("process")
                log_path = worker.get("log_path")
                output = worker.get("output")
            if process is None:
                return
            code = process.poll()
            if code is not None:
                error = self._read_log(log_path, 4000) or f"Location refresh worker exited unexpectedly ({code})"
                if output:
                    output.close()
                with self._lock:
                    worker = self._workers.get(udid)
                    if worker and worker.get("session_id") == session_id and worker.get("status") == "running":
                        worker.update(status="error", error=error, process=None, output=None)
                return
            time.sleep(0.25)

    def _restart_on_usb_after_wifi_failure(self, udid: str, wifi_error: str) -> None:
        note = "Wi-Fi tunnel did not start; the session fell back to USB. Keep the cable connected."
        try:
            self._start_one(udid, transport_mode="USB", connection_note=note)
        except Exception as exc:
            with self._lock:
                worker = self._workers.get(udid)
                if worker:
                    worker.update(status="error", error=f"Wi-Fi start failed: {wifi_error}\nUSB fallback failed: {exc}")

    @staticmethod
    def _read_log(path: str | None, limit: int = 1000) -> str | None:
        if not path:
            return None
        try:
            return Path(path).read_text(errors="replace")[-limit:].strip() or None
        except OSError:
            return None

    def _stop_one(self, udid: str, clear: bool) -> dict:
        with self._lock:
            worker = self._workers.get(udid)
            if not worker:
                if udid not in self._devices:
                    raise KeyError("Physical device not found")
                if not clear:
                    return self._public_device(udid)
                worker = self._workers.setdefault(udid, {})
            worker["status"] = "stopping"
            process = worker.get("process")
            output = worker.get("output")
        error = stop_location_process(process)
        if output:
            output.close()
        if process and process.stdin:
            try:
                process.stdin.close()
            except OSError:
                pass
        if clear:
            try:
                with self._lock:
                    device = self._devices.get(udid, {})
                    use_wifi = worker.get("transport_mode") == "Wi-Fi" or device.get("transport") in {"Wi-Fi", "Network"}
                command = [*self._cli, "developer", "dvt", "simulate-location", "clear"]
                if use_wifi:
                    command.append("--remotepairing")
                command.extend(["--udid", udid])
                result = subprocess.run(command,
                                        capture_output=True, text=True, timeout=30)
                if result.returncode != 0:
                    details = (result.stderr or result.stdout or "Could not clear simulated location")[-1000:]
                    if any(token in details.lower() for token in ("device not found", "no device", "usbmux")):
                        error = "iPhone is offline. Reconnect it by USB or paired Wi-Fi, then choose Stop & restore again."
                    else:
                        error = details
            except subprocess.TimeoutExpired:
                error = "Timed out while clearing simulated location"
            except OSError as exc:
                error = f"Could not run the location restore command: {exc}"
        with self._lock:
            previous = self._workers.get(udid, {})
            previous.update(status="error" if error else "stopped", session_id=None, process=None, output=None,
                            error=error, stopped_at=utc_now())
            return self._public_device(udid)

    def _public_worker(self, udid: str, worker: dict) -> dict:
        device = self._devices.get(udid, {})
        return {
            "id": udid, "udid": udid, "name": device.get("name", f"iPhone {udid[-6:]}"),
            "model": device.get("model", "iPhone"), "ios_version": device.get("ios_version", "Unknown"),
            "transport": device.get("transport", "Unknown"), "connection_status": device.get("connection_status", "connected"),
            "wifi_available": device.get("wifi_available", False), "usb_available": device.get("usb_available", False),
            "simulation_transport": worker.get("transport_mode"), "connection_note": worker.get("connection_note"),
            "pairing_status": device.get("pairing_status", "unknown"), "simulation_status": worker.get("status", "stopped"),
            "latitude": worker.get("latitude"), "longitude": worker.get("longitude"),
            "location_label": worker.get("label") or "No test target", "session_id": worker.get("session_id"),
            "last_seen": utc_now(), "mode": "physical", "error": worker.get("error"),
        }

    def _public_device(self, udid: str) -> dict:
        with self._lock:
            return self._public_worker(udid, self._workers.get(udid, {}))

    def shutdown(self) -> None:
        with self._lock:
            active = [udid for udid, worker in self._workers.items()
                      if worker.get("status") in {"starting", "running", "stopping"}]
        for udid in active:
            try:
                self._stop_one(udid, clear=True)
            except Exception:
                pass
