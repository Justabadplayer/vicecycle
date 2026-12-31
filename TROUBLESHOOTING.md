# Troubleshooting

| Symptom | What to check |
| --- | --- |
| Two S314s appear identical | The name is not the identity. Select each row for its full BLE identifier. Spin one sensor at a time; its actual CSC flags and reading show Speed or Cadence. Assign the correct role. If both are in the same mode, set one to the other mode in Magene Utility, disconnect the phone app, reconnect in ViceCycle. |
| S314 disappears or scan is empty | Wake it by spinning the wheel/crank; it sleeps after about 60 seconds without motion. Check Windows Bluetooth is enabled, the battery and distance to the adapter, and other apps are not occupying its BLE connection. Scan again. ANT+-only devices require a compatible receiver/backend. |
| Remembered sensor won't reconnect | Wake it and wait for retry. If needed, select it and press Reconnect. If its address changed, forget the old row and scan for the new device. |
| Connected but no speed/cadence | Start moving for several revolutions; cumulative counters require at least two valid events. Check the actual mode and assigned role. A connected but silent sensor may become stale; pedal output pauses while cycling remains armed. Fresh valid measurements from both sensors automatically resume output if the selected game is still focused. If Windows actually reports a link disconnect, reconnect and re-enable. |
| Garmin not visible or no HR | Enable wrist HR broadcast on the watch; a regular phone connection is not a broadcast. Make sure another client is not occupying BLE. HR is optional. Use ANT+ between watch and wheel/crank sensors where supported to keep BLE available. |
| Unrealistic physical speed | Check wheel circumference in mm, sensor installation, speed mode and wheel rotation. A trainer's flywheel speed is not necessarily road-wheel speed. |
| No pedal output | Verify actual RT/R2 mapping on the mounted bicycle in Darner F1. Select the gameplay window, not the launcher. Read the exact zero-output reason below the Game tab duty meter. Check the enabled status, valid speed/cadence, test-only and demo off, and enable cycling with the target focused. Try the demo first. |
| Controller drops out | Darner's TrueKeys mode alternates input sources. Manually use F1 → Keyboard and mouse controls → Darner, Input mode Auto; restart if requested. Verify manual keyboard and controller coexistence before using ViceCycle. |
| Faster pedal does not work | Optional A/Cross key is blank by default. Enter only an actual verified key. Adjust the faster-pedal threshold as desired. |
| Brake does not suppress pedal input | Confirm the XInput status on Game; select the actual braking trigger/button and adjust the dead zone in Settings. Native non-XInput brake can work in the game but will not be automatically monitored. Stop if braking is unsafe. |
| Input disarms | Loss of focus, actual disconnect, changed source, controller removal or an input error disables cycling. Notification silence by itself no longer disarms it. Return to the actual bicycle, ensure signals are live, then explicitly re-enable. |
| Hotkey conflict | Change the toggle and stop chords in Settings, avoiding runner shortcuts and output keys. Default Ctrl+Alt+F8 toggles; Ctrl+Alt+F12 stops. |
| Game elevated or ignores input | Windows can reject synthetic input at higher integrity. Do not lower security settings, bypass protection or assume the runner is supported. |
| Key seems stuck | Press the emergency stop, close ViceCycle normally, and manually press/release the mapped key. Avoid forced process termination; a crash can prevent key-up. |
| HUD not visible | Click Show HUD or press Ctrl+Alt+F9. Use borderless/windowed mode and choose a corner preset on the game monitor. Exclusive fullscreen or a different topmost surface may obscure it. No graphical hook is used. |
| Cannot move HUD | Disable HUD click-through in Settings, save, drag the surface or its bottom-right grip to resize, then turn click-through back on for riding. Corner presets and scale also work without moving the HUD manually. |
| HUD HR zone is unavailable | Connect and start heart-rate broadcasting; the HUD displays a dash with no marker when data is missing or stale. Set the Zone reference maximum HR setting to your own reference (default 200 BPM is illustrative). |
| HUD toggle interferes with a runner shortcut | Change HUD visibility hotkey in Settings to an unused chord. It must differ from the cycling and emergency hotkeys and pedal/sprint keys. |
| Workout file errors | End or pause the workout, check available storage, and check `%LOCALAPPDATA%\ViceCycle\errors.log`. Previously committed samples remain in the SQLite database. No GPS, elevation or power are added. |
| App won't launch | Extract the whole zip; keep `_internal` alongside the exe. Check the downloaded checksum and use a trusted release. Do not disable security. |
| BLE runtime unavailable | Try demo mode to isolate app functionality. For a developer build, inspect packaged self-test diagnostics and required WinRT components. Do not manually install drivers as a first step. |

For bug reports, include the ViceCycle version, Windows build, runner version, controller type, S314 modes, and reproducible steps. Review logs before sharing; they may contain device names, window names or other local details.
