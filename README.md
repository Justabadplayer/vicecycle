# ViceCycle — indoor cycling bridge

**Version 0.2.0-rc.3 · Windows 11 x64 release candidate**

Use your real bicycle's BLE speed and cadence sensors to drive an offline in-game bicycle through configurable keyboard input while retaining a physical controller's normal steering, camera, braking and interactions. The application runs locally, without an account, game-file changes, injected code, paid services or driver installation.

This candidate has passed desktop simulation and automated tests. Actual Windows Bluetooth, Darner and game behavior must still be tested on the target PC. Do not interpret a successful build as verified hardware or game compatibility.

## Installation

After the Windows build and prerelease have been published, download the `ViceCycle-0.2.0-rc.3-Windows-x64.zip` release asset from this repository. Extract the entire archive and open `ViceCycle/ViceCycle.exe`. Keep the bundled `_internal` directory next to the executable. No Python, IDE, terminal, or administrator privilege is needed for normal use. The build is unsigned; use only a trusted release and compare its SHA-256 checksum with the accompanying file.

The application opens its setup guide on first launch. BLE runtime availability is checked automatically. If BLE discovery fails, use the Devices troubleshooting guidance; demo mode remains available even without an adapter.

## First ride with two Magene S314 sensors

1. Configure one S314 as **Speed** on the wheel hub, the other as **Cadence** on the crank using Magene Utility or the manufacturer's battery procedure. Disconnect any phone sensor app afterward. The S314 provides one mode at a time, not both from a single sensor.
2. Spin both sensors to wake them. Open **Devices → Scan Bluetooth**. Select each S314 and press **Connect**. They may share the same name; each row includes a distinct BLE identifier and the actual measurement mode received. When you select a row, its full identifier is shown below. Move only one sensor if you need to identify it. One speed and one cadence source are auto-assigned when unambiguous. If needed, select a connected row and press **Use as speed** or **Use as cadence**. Saved connections retry automatically; wake sleeping sensors. If a device changes its mode, reconnect and confirm the correct role again.
3. Optionally start heart rate broadcast on your Garmin vívoactive 6: **Settings → Health & Wellness → Wrist Heart Rate → Broadcast Heart Rate**. Scan and connect it, or use any standard BLE heart-rate monitor. If no HR reading arrives, speed/cadence can still function. Record separately on the watch if desired; use ANT+ for the watch's sensor connection, where supported, if the BLE sensor cannot serve two clients.
4. Open **Settings**, set your actual wheel circumference in millimeters, save, and optionally adjust minimum cadence, response and speed multiplier. The wheel speed shown is your physical wheel's estimated speed, not the game's speed.
5. Use **Devices → Demo sensors** to try the complete workflow before live play. Disable demo mode after testing. Real input is never sent in demo or Game's test-only mode.

## Darner setup and controls

Target configuration: Darner v2026.12.30.01, Windows 11, offline single-player. The app is runner-independent and looks for likely GTA/runner window titles, but requires you to choose the actual game window rather than the launcher. The game folder is optional and user-selected.

**Important:** the default GTA VI controller scheme maps RT/R2 to pedaling, A/Cross to faster pedaling, LT/L2 to braking. Alternate schemes change these mappings. Use the default scheme for this calibration.

Darner's developer documents that its default TrueKeys mode alternates between keyboard/mouse and controller. For simultaneous control, open **F1 → Keyboard and mouse controls → Darner**, keep **Input mode = Auto**, and restart the game if requested. This is a manual runner setting, not a change ViceCycle performs.

- Inspect the active F1 keyboard bindings and verify the keyboard key that maps to RT/R2 on an actual offline bicycle. W is a provisional candidate, not a confirmed binding for this installed version.
- If desired, verify the key that maps to A/Cross independently, then enter it as **Faster pedal / A key** (blank by default). Space has been used for A in older driving mappings; do not assume it applies to your build.
- Test physical left-stick steering, right-stick camera, and LT/L2 braking while holding the verified pedal key. If Darner cannot accept these inputs together or the game ignores synthetic keyboard input, stop. No virtual controller or bypass is installed.

In **Game**, refresh windows, select the game, confirm the verified offline bicycle mapping, and uncheck test-only mode. On the mounted bicycle, enable cycling and switch focus within 12 seconds, or use the default toggle hotkey **Ctrl+Alt+F8**. The default emergency stop is **Ctrl+Alt+F12** (both customizable). Confirm that these chords do not conflict with your runner.

ViceCycle uses measured speed to vary the duty cycle of the confirmed pedal key; cadence gates output. Zero cadence stops pedal commands, leaving the game to coast naturally. The optional faster-pedal key is pulsed when the configured speed threshold is exceeded. XInput braking suppresses both output keys. If a controller is not XInput-compatible, ordinary controller input may still work in the game but automatic brake detection is unavailable; the app requires explicit acknowledgement before allowing that setup. A compatible physical controller is not replaced, intercepted or remapped.

Game displays a clear enabled/armed, arming or disabled status, alongside the commanded pedal duty, instantaneous key state and the output reason. Temporarily silent sensors are normal: when connected speed or cadence measurements become stale, ViceCycle releases both pedal keys, resets its output smoothing and stays armed. It resumes automatically only when both measurements are fresh and valid, the selected game remains focused, and braking is inactive. It may take a few new revolutions to establish a valid rate after a long rest. An actual BLE link disconnect, source change or reconnect epoch, game focus loss, previously detected controller removal, emergency stop and normal close still disarm cycling. Re-enable manually after those events. Stop cycling before menus, dismounting or other interactions. No process can guarantee delivery of key-up from a forced termination, crash or OS failure. Never run online.

## Workout and overlay

- Start, pause, resume and end a workout on **Ride**. Cycling control and recording are independent.
- History stores elapsed active time, measured distance, average/max speed, average cadence, HR average/min/max where available, and timestamped samples. Export the selected workout as CSV; missing readings are blank. Demo workouts are explicitly labeled.
- Click **Show HUD** on Ride, or press **Ctrl+Alt+F9** (configurable). The compact HUD uses the live speed, cadence and heart-rate readings and the current workout's active elapsed time and accumulated distance. A dash means the sensor is unavailable; no watts are invented.
- Five color bands and a moving marker show heart rate as a percentage of the configurable maximum-HR reference: Z1 50–59%, Z2 60–69%, Z3 70–79%, Z4 80–89%, Z5 90%+. Below 50% is labeled below Z1. The initial 200 BPM reference is illustrative, not a measurement or individualized target. Set your own reference in Settings. No heart-rate reading means no marker.
- In **Settings**, choose HUD opacity (25–100%), scale (75–250%), a corner preset (selected game monitor) or Custom position, and click-through. For manual positioning turn click-through off, drag the HUD anywhere or resize using its bottom-right grip, then re-enable click-through. HUD-only settings can be saved during a workout. Geometry and visibility are remembered on normal app close or Save settings; hotkey toggles avoid synchronous disk writes while cycling.
- The Windows HUD is a native, non-activating topmost layered window (not injected into the game). It uses no keyboard focus and no controller interception. Borderless windowed mode is recommended; exclusive fullscreen and another application's topmost/exclusive surfaces may obscure it. Keep click-through on while riding. Configurable hotkeys may conflict with runner shortcuts; pick an unused chord. The actual GTA VI rendering/input behavior still needs testing on your machine.
- Settings, device IDs, profiles and workouts stay in `%LOCALAPPDATA%\ViceCycle`. No data is uploaded by the application. Changing wheel calibration or profiles is blocked during an active workout.

## Compatibility and limitations

| Area | Candidate implementation |
| --- | --- |
| Bluetooth CSC (0x1816) | Separate or combined wheel/crank measurements, actual role detection, unique device IDs, concurrent subscriptions, reconnect, battery when readable, counter/timestamp rollover and invalid/stale filtering. |
| BLE HR (0x180D) | 8/16-bit standard HR notifications, contact checks, optional HR stats. Garmin hardware is not yet tested. |
| Power (0x1818) | Basic parser only; no dashboard/control or recording of power in this build. |
| FTMS (0x1826) | Discovery recognition; control and FTMS-only cycling are not implemented. |
| ANT+ | Not BLE; requires an ANT+ receiver and a future dedicated backend. |
| Game integration | Standard keyboard SendInput plus read-only XInput brake detection. The actual Darner binding/behavior must be checked locally. No direct game telemetry, game-state detection or exact speed synchronization. |
| Workout formats | CSV only. FIT is deferred; no invented GPS, elevation or power. |
| Other runners | Generic window detection and input, not a claim of compatibility. No verified supported public direct bicycle telemetry API found for Darner, Tequila, LMB or Americas Launcher. |
| Performance | Low-frequency input/UI loop and BLE worker; actual Windows CPU/RAM and game FPS effects not yet measured. |

Do not elevate the app or install a virtual controller driver to bypass input restrictions. Windows may reject SendInput toward higher-integrity processes. ViceCycle does not supply, install or modify the game or any runner.

## Developer build and verification

Source files are organized by responsibility:

- `vicecycle/core.py`: protocol parsing, source roles and epochs, validity, speed/cadence and open-loop output.
- `vicecycle/bluetooth.py`: asynchronous BLE worker and realistic demo packets.
- `vicecycle/windows.py`: Win32 foreground checks, SendInput, XInput, watchdog and single instance.
- `vicecycle/storage.py`: atomic settings/profiles, SQLite sessions and CSV.
- `vicecycle/app.py`: native Tk dashboard, setup, settings and HUD integration.
- `vicecycle/hud.py`: retained HUD data model, zone math and shared drawing layout.
- `vicecycle/hud_window.py`: native Win32 non-activating layered HUD; Tk development preview.
- `vicecycle/ui_smoke.py`: actual application simulation workflow.
- `tests/`: automated regression suite.
- `.github/workflows/windows.yml`: tests, Windows portable build, package smoke test, checksum, prerelease.

On a development machine with Python 3.12 and Tk:

```sh
python -m unittest discover -s tests -v
python run.py
python run.py --ui-smoke
```

For a local Windows build, run `build-windows.cmd` with trusted x64 Python 3.12 installed. It creates an isolated build-only environment, installs pinned application/build dependencies, checks dependencies, tests, builds a PyInstaller portable folder, includes third-party notices, and exercises the packaged GUI. It does not change system-wide settings or require admin. The release workflow runs the tests on Linux and Windows, creates the portable zip and checksum, and publishes a versioned prerelease only after the packaged Windows tests pass. It does not replace an existing release.

See [VALIDATION.md](VALIDATION.md), [TROUBLESHOOTING.md](TROUBLESHOOTING.md), and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Future adapters should implement direct telemetry only through documented APIs; ANT+, FTMS, FIT, routing and virtual controller support are separate future work.

## Research

- [Magene S314 specifications and mode switching](https://www.magene.com/en/all-products/60-s314-speed-cadence-dual-mode-sensor.html)
- [Darner developer explanation of combined controller and keyboard input](https://git.gtahub.st/TrustNo1/Darner/issues/1214)
- [GTA VI bicycle controls](https://insider-gaming.com/gta-6-control-settings/)
- [Default vs Classic control scheme](https://games.gg/grand-theft-auto-vi/guides/grand-theft-auto-6-controls-button-layout-classic-scheme/)
- [Garmin vívoactive 6 broadcast heart rate manual](https://www8.garmin.com/manuals/webhelp/GUID-8C2C402F-55AC-431F-9CF2-1442B89CE149/EN-GB/GUID-D8D363C2-0690-48D4-95E2-A3557E7D53C2.html)
- [Bluetooth CSC service specification](https://files.bluetooth.com/wp-content/uploads/2024/10/CSCS_SPEC_V10.pdf)
- [Bleak WinRT backend](https://bleak.readthedocs.io/en/stable/backends/windows.html)
- [Microsoft SendInput](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-sendinput)
- [Win32 extended window styles](https://learn.microsoft.com/windows/win32/winmsg/extended-window-styles) and [mouse activation](https://learn.microsoft.com/windows/win32/inputdev/wm-mouseactivate)
- [PyInstaller operating modes](https://pyinstaller.org/en/stable/operating-mode.html)
