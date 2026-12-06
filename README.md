# Ghost GPS Multi

Ghost GPS Multi is a local dashboard for authorized iPhone location testing. It can keep an independent test target and session for each connected iPhone. Physical mode uses Apple's developer location-simulation service; it does **not** change the phone's physical GPS signal. Apps may detect or ignore simulated locations.

This is an independent project informed by [GeoPort Desktop](https://github.com/GeoPortApp/geoport-desktop). It does not include GeoPort source code.

## Windows tester guide

The release is a ZIP containing the Windows app and its Python dependencies. Testers do not need to install Python.

### Before you start

- A Windows PC and one or more iPhones you own or are authorized to test.
- For the first physical test, use an iPhone on iOS 17.4 or later. The app's adapter accepts iOS 17+, but iOS 17.0–17.3 can need additional Windows tunnel setup.
- Windows needs Apple's device service for the initial USB pairing. It can come from classic iTunes or Apple Devices; the service/driver is **not** bundled in this app. The Microsoft Store service does not list Wi-Fi phones through usbmux, so the app also has a direct Bonjour/RemotePairing Wi-Fi path.
- Download the ZIP from the [latest GitHub release](https://github.com/adnan-laigroo/ghost-gps-multi/releases/latest). Keep the ZIP intact until you extract it.

### Install and open the app

1. In File Explorer, right-click `GhostGPSMulti-Windows.zip` and choose **Extract All…**.
2. Open the extracted `GhostGPSMulti` folder.
3. Double-click `GhostGPSMulti.exe`. Leave the other files in that folder; the app uses them when it runs.
4. The app opens its dashboard in your browser. If it does not, leave `GhostGPSMulti.exe` running and open [`http://127.0.0.1:54326/multi`](http://127.0.0.1:54326/multi) in your browser.

### Pair each iPhone over USB

Do this once for each iPhone before using it over Wi-Fi.

1. Connect the iPhone to the PC with a data-capable USB cable. Unlock the iPhone.
2. When the iPhone asks, tap **Trust This Computer** and enter the device passcode. If the prompt does not appear, unplug and reconnect the phone while it is unlocked.
3. On the iPhone, open **Settings → Privacy & Security → Developer Mode** and turn it on. Confirm the restart if prompted. After the restart, confirm that Developer Mode is enabled and reconnect the phone.
4. In Ghost GPS Multi, stay on **Physical iPhones** and click **Discover iPhones**. Repeat the trust and Developer Mode steps for every phone you plan to test.
5. Check that each iPhone appears as its own card and shows a paired/connected state before starting a session.

Developer Mode is an Apple development setting required by the iOS developer location service. If it is missing, finish pairing the phone, reconnect it, and check **Settings → Privacy & Security** again.

### Choose and apply a test location

1. Select one or more iPhone cards using their checkboxes. **Select all** selects every discovered phone; **Clear** clears the selection.
2. Choose a target in either way:
   - Click a point on the map. The latitude and longitude fields update.
   - Type latitude and longitude directly. Latitude must be between `-90` and `90`; longitude must be between `-180` and `180`.
3. Optionally change **Location label** to a short description such as `QA - London`.
4. Click **Apply to selected**. The target is assigned to each selected device. The dashboard confirms how many were updated.
5. Click **Start selected**. Wait for the relevant device cards to show **RUNNING**. The worker re-sends the exact selected coordinates every 1.5 seconds over the same DVT session, and reports an error if that worker exits. You can also start or stop one device using its individual card controls.
6. Check the location in the app you are testing. App behavior varies: an app may cache its last location, ask for a different permission, or detect and ignore simulated locations.
7. When finished, select the devices and click **Stop selected**. Stopping clears the simulated target for those devices.

### Give different phones different targets

Each phone has a separate target. To assign different locations:

1. Select only the first phone, enter its coordinates, and click **Apply to selected**.
2. Select only the next phone, enter its coordinates, and click **Apply to selected** again.
3. Repeat for the remaining phones.
4. Select the phones you want to run and click **Start selected**. Each device uses the target shown on its own card.

To give several phones the same target, select them together and apply the target once. You can change a running phone's target directly: applying a new target sends it to the existing DVT session without clearing the simulation or briefly restoring the real location.

### Play a route or move with the joystick

1. Select the connected iPhones you want to move. The same route and joystick target are sent to all selected phones.
2. Under **Route playback**, click **Add waypoints**, then click two or more points on the map. You can also add the coordinate currently shown in the target fields with **Add current target**. Click **Finish adding** when ready.
3. Set the route duration in seconds and click **Play route**. The app starts selected sessions when needed and moves along the path. **Pause** leaves the simulated location at its current point; the real location is restored only by **Stop & restore** / **Stop selected**.
4. To move manually, choose a step size in meters and hold one of the joystick arrows. Up/down/left/right move north/south/west/east on the map. Movement starts from the coordinate currently shown in the target fields.

Route playback and joystick movement require the dashboard to stay open and the selected phones to remain connected. You can change a location during an active session; the app sends the new point through that session without clearing to the real location first.

### Use Wi-Fi after initial USB pairing

USB is needed once to trust the computer and prepare Apple's RemotePairing record. The app then tries to keep the location session on the phone's Wi-Fi connection, so removing the cable does not end the developer session.

1. Connect and unlock the iPhone over USB, pair it, and set a location.
2. Keep the iPhone and PC on the same private Wi-Fi network. Allow `GhostGPSMulti.exe` through Windows Firewall on that network.
3. Click **Start test** while USB is still connected. Ghost GPS Multi enables Wi-Fi connections, creates the RemotePairing record, and checks whether the phone answers over Bonjour.
4. Wait for **RUNNING** and confirm the card says **Wi-Fi session**. If it says USB and displays a Wi-Fi warning, leave the cable connected; the wireless tunnel did not come up.
5. Once **Wi-Fi session** appears, remove the USB cable. The app should continue showing the iPhone as connected over Wi-Fi. You can use **Stop & restore** over Wi-Fi, or reconnect USB and stop it.

If the card stays on USB, check that both devices are on a private network with client isolation disabled and that Windows Firewall allows Ghost GPS Multi. The app falls back to USB when the RemotePairing advertisement cannot be reached. A USB-only session loses its simulated location shortly after the cable is removed because the iOS developer-service session ends.

## Troubleshooting

| What you see | What to try |
| --- | --- |
| `PyInstallerImportError` mentioning `pytun_pmd3` or `wintun.dll` | Download the newest Windows ZIP and extract it into a fresh folder. The release workflow checks that Wintun is present and loadable before publishing. |
| `FileNotFoundError` mentioning `pykdebugparser\trace.codes` | Download the newest Windows ZIP and extract it into a fresh folder. The release workflow now checks this bundled file and starts the frozen location command before publishing. |
| `FileNotFoundError` mentioning `pymobiledevice3\cache\DeveloperDiskImages` | Download the newest Windows ZIP, extract it into a new folder, and launch the EXE from that folder. This is a bundled dependency file error; reinstalling iTunes or changing the phone settings will not fix it. |
| No iPhones appear | Install Apple's device service (Apple Devices or classic iTunes), unlock the phone, use a data-capable cable, tap **Trust This Computer**, then click **Discover iPhones** again. |
| A phone appears but cannot start | Confirm it is paired, enable **Settings → Privacy & Security → Developer Mode**, apply a target location, and refresh the device list. |
| A session starts and then shows an error | Stop that device, reconnect it by USB, unlock it, click **Discover iPhones**, and try that device by itself. For initial testing, use iOS 17.4 or later. |
| Wi-Fi phone is missing | Connect by USB and start a test once to enable Wi-Fi connections and prepare RemotePairing. Keep both devices on the same private network, allow the app through Windows Firewall, then refresh discovery. |
| Location returns to real after unplugging USB | Check that the card says **Wi-Fi session** before removing the cable. If it says USB, the RemotePairing tunnel was unreachable and the app stayed on USB. |
| Stop shows an unsupported signal or remains at STOPPING | Download the newest release. On Windows, reconnect the iPhone by USB (or paired Wi-Fi), select its card, and click **Stop selected** to restore the real location. If it is still offline, the app will show a reconnect message; reconnect and retry Stop. |
| Another app still shows the real or old location | Keep the session running, force-quit and reopen the app being tested, and confirm that iPhone **Location Services** and that app's location permission (including **Precise Location**, if offered) are enabled. Try Apple Maps as a second check. If the Ghost GPS card never reaches **RUNNING** or shows an error, use the error shown on the card to diagnose the developer service. Apps can detect or ignore simulated locations. |
| One phone works but another does not | Check the second phone's pairing, Developer Mode, iOS version, and card status independently. The multi-phone flow has not yet been verified on physical devices. |

## Current limits

- Physical mode uses Apple's developer simulation service. It is for authorized development and QA; it is not a permanent override of the physical GPS signal, and apps are free to detect or ignore simulated locations. The worker re-sends each fixed target every 1.5 seconds while its session remains connected.
- The app code supports isolated per-device workers, but physical operation has **not yet been verified on multiple iPhones**. Validate one phone first, then test two at once and confirm that stopping one does not affect the other.
- The first physical adapter supports iOS 17 and later. iOS 17.0–17.3 may need extra Windows tunnel setup; iOS 17.4+ is the recommended first test target.
- Windows: Apple's device service is needed for initial USB pairing. Wi-Fi uses Bonjour/RemotePairing and needs the PC and phone on the same private network. The release ZIP bundles this app and its runtime, but not Apple's device service/driver. Python is not required on tester PCs.
- The dashboard server binds to `127.0.0.1`. Device IDs and location history are not sent to a Ghost GPS Multi server. The map uses OpenStreetMap tiles and loads Leaflet assets from unpkg, so the map needs an internet connection.

## macOS quick start

The Windows release is not a macOS app. To run from source on macOS, install Python 3.11 and use:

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

## Project layout

- `src/ghost_multi_app.py` — local dashboard and API
- `src/physical_device_manager.py` — physical discovery and per-device worker lifecycle
- `src/multi_device_manager.py` — isolated mock inventory
- `src/templates/multi_dashboard.html`, `src/static/multi.js` — interface and map controls

## License

GPL-3.0-only. See [LICENSE](LICENSE). The runtime dependency `pymobiledevice3` has its own license.
