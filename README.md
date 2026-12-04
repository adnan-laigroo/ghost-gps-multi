# Ghost GPS Multi

A local desktop dashboard for authorized iPhone location testing with multiple devices. Each physical iPhone receives its own session worker and location target. **Physical mode uses Apple's developer location-simulation service.** Apps can detect or ignore simulated locations; this does not change the iPhone's physical GPS signal.

This project was informed by inspecting [GeoPort Desktop](https://github.com/GeoPortApp/geoport-desktop). The app code here is an independent implementation and does not bundle GeoPort source. GeoPort's desktop code currently uses shared device state, so it was not reused as the multi-device session engine.

## Windows quick start

1. Install **Python 3.11** from [python.org](https://www.python.org/downloads/windows/) and select **Add Python to PATH**.
2. Install the classic [iTunes for Windows](https://www.apple.com/itunes/download/win64/) package. It provides Apple's USB device service; the Microsoft Store Apple Devices app does not discover USB-mux Wi-Fi devices reliably.
3. Connect each iPhone by USB, unlock it, and tap **Trust This Computer**. Enable **Settings → Privacy & Security → Developer Mode** on each phone.
4. Double-click **`start-windows.bat`**. It creates a local Python environment, installs dependencies on first run, and opens the dashboard at `http://127.0.0.1:54326/multi`.
5. Click **Discover iPhones**. Set targets and start sessions separately, or select multiple devices to apply a shared target and start them together.

For Wi-Fi, first trust and pair each phone over USB, then enable **Show this iPhone when on Wi-Fi** in Finder (Mac) or Wi-Fi Sync in iTunes (Windows). Keep the iPhones and computer on the same trusted network. On Windows, the classic iTunes Apple Mobile Device Service is required.

## macOS quick start

```sh
./start-macos.sh
```

Or manually:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python src/ghost_multi_app.py
```

## Modes

- **Physical iPhones** discovers devices exposed by Apple's usbmux service and starts one `pymobiledevice3` developer-service worker per UDID. Stopping a worker sends the corresponding clear command.
- **Mock preview** is separate sample data. Mock devices are never presented as real iPhones and cannot control hardware.

The local server binds to `127.0.0.1` only. No device IDs or location history are sent to a project server. Map tiles load from OpenStreetMap in the browser.

## Requirements and current limits

- iOS 17 or later for this first physical adapter.
- iPhone paired with this computer and Developer Mode enabled.
- Windows: classic iTunes Apple Mobile Device Service. For iOS 17.0–17.3, upstream tunnel tooling has additional Windows requirements; the initial target is iOS 26 / iOS 17.4+.
- Current app is a Python source app launched with a one-click Windows batch file. It is not yet a signed `.exe` installer.
- Physical operation has not been verified on multiple phones yet. Validate one phone first, then two simultaneously, including disconnecting one while the other remains active.

## Project layout

- `src/ghost_multi_app.py` — local web dashboard and API
- `src/physical_device_manager.py` — physical discovery and per-device worker lifecycle
- `src/multi_device_manager.py` — isolated mock inventory
- `src/templates/multi_dashboard.html`, `src/static/multi.js` — interface and map controls

## License

GPL-3.0-only, matching the project's goal of an open source tool in the same space as GeoPort. See [LICENSE](LICENSE). The runtime dependency `pymobiledevice3` has its own license.
