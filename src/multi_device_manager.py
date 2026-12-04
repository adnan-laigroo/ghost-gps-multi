"""Deterministic mock inventory for the Ghost GPS Multi P1 dashboard.

This module deliberately has no pymobiledevice3 imports and cannot control a phone.
It provides a small in-memory contract that can later be replaced by a physical
device adapter without making mock inventory look like real hardware.
"""

from copy import deepcopy
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4


class MockDeviceManager:
    def __init__(self):
        self._lock = RLock()
        self._devices = {
            'MOCK-001': self._device('MOCK-001', 'QA iPhone 01', 'iPhone 15 Pro', 'iOS 26.0', 'USB', 51.5072, -0.1276, 'London'),
            'MOCK-002': self._device('MOCK-002', 'QA iPhone 02', 'iPhone 14', 'iOS 18.7', 'Wi-Fi', 48.8566, 2.3522, 'Paris'),
            'MOCK-003': self._device('MOCK-003', 'QA iPhone 03', 'iPhone 16', 'iOS 26.0', 'USB', 35.6762, 139.6503, 'Tokyo'),
            'MOCK-004': self._device('MOCK-004', 'QA iPhone 04', 'iPhone 13 mini', 'iOS 17.7', 'Wi-Fi', 28.6139, 77.2090, 'Delhi'),
        }

    @staticmethod
    def _device(udid, name, model, ios_version, transport, latitude, longitude, label):
        return {
            'id': udid,
            'udid': udid,
            'name': name,
            'model': model,
            'ios_version': ios_version,
            'transport': transport,
            'connection_status': 'connected',
            'pairing_status': 'paired',
            'simulation_status': 'stopped',
            'latitude': latitude,
            'longitude': longitude,
            'location_label': label,
            'session_id': None,
            'last_seen': datetime.now(timezone.utc).isoformat(),
            'mode': 'mock',
        }

    def list_devices(self):
        with self._lock:
            return deepcopy(list(self._devices.values()))

    def set_location(self, udid, latitude, longitude, label=None):
        try:
            latitude = float(latitude)
            longitude = float(longitude)
        except (TypeError, ValueError):
            raise ValueError('Latitude and longitude must be numbers')
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            raise ValueError('Coordinates are outside valid latitude/longitude bounds')
        with self._lock:
            if udid not in self._devices:
                raise KeyError('Unknown mock device')
            device = self._devices[udid]
            device.update(latitude=latitude, longitude=longitude, location_label=(str(label)[:80] if label else 'Custom point'))
            device['last_seen'] = datetime.now(timezone.utc).isoformat()
            return deepcopy(device)

    def set_session(self, udid, active):
        with self._lock:
            if udid not in self._devices:
                raise KeyError('Unknown mock device')
            device = self._devices[udid]
            device['simulation_status'] = 'running' if active else 'stopped'
            device['session_id'] = str(uuid4()) if active else None
            device['last_seen'] = datetime.now(timezone.utc).isoformat()
            return deepcopy(device)
