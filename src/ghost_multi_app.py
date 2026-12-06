"""Ghost GPS Multi local dashboard for mock and authorized physical-device tests."""

# The frozen Windows app reuses its own executable as the pymobiledevice3 CLI
# worker, so testers only need to launch one application file.
import sys

if __name__ == '__main__' and sys.argv[1:2] == ['--bundle-smoke-check']:
    # CI uses the frozen executable to prove PyInstaller bundled Wintun and that
    # the Windows tunnel dependency can load without requiring a connected iPhone.
    import pytun_pmd3  # noqa: F401
    print('Windows tunnel runtime loaded')
    raise SystemExit(0)

if __name__ == '__main__' and sys.argv[1:2] == ['--pmd-cli']:
    sys.argv.pop(1)
    from pymobiledevice3.__main__ import main as pymobiledevice3_main
    raise SystemExit(pymobiledevice3_main())

if __name__ == '__main__' and sys.argv[1:2] == ['--pmd-location-cli']:
    # Keep the DVT channel open and refresh the exact selected target during
    # longer QA sessions. The stock CLI sends one fix, then only waits.
    sys.argv.pop(1)
    import asyncio
    import json

    from pymobiledevice3.cli.developer.dvt import simulate_location as dvt_location_cli
    from pymobiledevice3.services.dvt.instruments.location_simulation import LocationSimulation

    _original_location_set = LocationSimulation.set
    _active_simulation = {'service': None, 'latitude': None, 'longitude': None}

    async def _record_location_set(self, latitude, longitude):
        await _original_location_set(self, latitude, longitude)
        _active_simulation.update(service=self, latitude=latitude, longitude=longitude)

    async def _refresh_location_until_stopped():
        print('Ghost GPS Multi keep-alive active: refreshing the selected coordinates every 1.5 seconds.', flush=True)
        # The parent sends JSON lines to change the target and a blank line to
        # stop. A background reader lets updates apply immediately while the
        # loop continues refreshing the last target every 1.5 seconds.
        stop_waiter = asyncio.create_task(asyncio.to_thread(sys.stdin.readline))
        while True:
            done, _ = await asyncio.wait({stop_waiter}, timeout=1.5)
            if stop_waiter in done:
                line = stop_waiter.result()
                if not line or not line.strip():
                    return
                try:
                    command = json.loads(line)
                except json.JSONDecodeError:
                    print('Ignored malformed location-worker control message.', flush=True)
                    stop_waiter = asyncio.create_task(asyncio.to_thread(sys.stdin.readline))
                    continue
                if command.get('action') == 'set':
                    latitude = float(command['latitude'])
                    longitude = float(command['longitude'])
                    service = _active_simulation['service']
                    await _original_location_set(service, latitude, longitude)
                    _active_simulation.update(latitude=latitude, longitude=longitude)
                    print(f'Ghost GPS Multi target updated: {latitude:.6f}, {longitude:.6f}', flush=True)
                elif command.get('action') == 'stop':
                    return
                stop_waiter = asyncio.create_task(asyncio.to_thread(sys.stdin.readline))
                continue
            service = _active_simulation['service']
            if service is not None:
                await _original_location_set(
                    service,
                    _active_simulation['latitude'],
                    _active_simulation['longitude'],
                )

    LocationSimulation.set = _record_location_set
    dvt_location_cli.OSUTILS.wait_return = _refresh_location_until_stopped

    from pymobiledevice3.__main__ import main as pymobiledevice3_main
    raise SystemExit(pymobiledevice3_main())

from pathlib import Path
import atexit
import os
import threading
import webbrowser

from flask import Flask, jsonify, render_template, request

from multi_device_manager import MockDeviceManager
from physical_device_manager import PhysicalDeviceManager


HERE = Path(sys._MEIPASS) / 'src' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
app = Flask(__name__, template_folder=str(HERE / 'templates'), static_folder=str(HERE / 'static'))
manager = MockDeviceManager()
physical_manager = PhysicalDeviceManager()
atexit.register(physical_manager.shutdown)


@app.get('/')
@app.get('/multi')
def dashboard():
    return render_template('multi_dashboard.html')


@app.get('/api/mock/devices')
def mock_devices():
    return jsonify({'mode': 'mock', 'devices': manager.list_devices()})


@app.post('/api/mock/devices/<udid>/location')
def set_mock_location(udid):
    data = request.get_json(silent=True) or {}
    try:
        device = manager.set_location(udid, data.get('latitude'), data.get('longitude'), data.get('label'))
        return jsonify({'mode': 'mock', 'device': device})
    except (KeyError, ValueError) as exc:
        return jsonify({'error': str(exc)}), 400


@app.post('/api/mock/devices/<udid>/session')
def set_mock_session(udid):
    data = request.get_json(silent=True) or {}
    action = data.get('action')
    if action not in {'start', 'stop'}:
        return jsonify({'error': "action must be 'start' or 'stop'"}), 400
    try:
        return jsonify({'mode': 'mock', 'device': manager.set_session(udid, action == 'start')})
    except KeyError as exc:
        return jsonify({'error': str(exc)}), 404


@app.get('/api/physical/devices')
def physical_devices():
    devices = physical_manager.discover()
    return jsonify({
        'mode': 'physical',
        'devices': devices,
        'discovery_hint': physical_manager.discovery_hint(devices),
    })


@app.post('/api/physical/devices/<udid>/location')
def set_physical_location(udid):
    data = request.get_json(silent=True) or {}
    try:
        return jsonify({'mode': 'physical', 'device': physical_manager.set_location(
            udid, data.get('latitude'), data.get('longitude'), data.get('label'))})
    except (KeyError, ValueError) as exc:
        return jsonify({'error': str(exc)}), 400


@app.post('/api/physical/devices/<udid>/session')
def set_physical_session(udid):
    data = request.get_json(silent=True) or {}
    action = data.get('action')
    if action not in {'start', 'stop'}:
        return jsonify({'error': "action must be 'start' or 'stop'"}), 400
    try:
        return jsonify({'mode': 'physical', 'device': physical_manager.set_session(udid, action == 'start')})
    except (KeyError, ValueError) as exc:
        return jsonify({'error': str(exc)}), 400


if __name__ == '__main__':
    # Loopback-only by default: this local dashboard is not LAN-accessible.
    if getattr(sys, 'frozen', False) or os.environ.get('GHOSTGPS_OPEN_BROWSER') == '1':
        threading.Timer(1.0, lambda: webbrowser.open('http://127.0.0.1:54326/multi')).start()
    app.run(host='127.0.0.1', port=54326, debug=False)
