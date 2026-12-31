# Release-candidate validation

## Executed in development (Linux)

- **63 automated tests passed** with Python 3.12, including standard BLE parsing and simulated simultaneous notifications, two same-name devices, role ambiguity, counter/time rollover, stale/zero cadence, invalid/reordered data, reconnect and source epochs, input smoothing and pulse behavior, emergency release retries, silent S314 recovery with no reconnect, stale duplicate packets, focus loss and emergency stop during silence, optional HR loss, settings and SQLite/CSV/session recovery.
- **Actual Tk graphical workflow passed**, using a virtual X display, isolated data, demo sensor payloads and a dry input bridge. Exercised first-launch wizard, Devices, simultaneous S314 demo devices and HR, Game calibration, Ride and recording, pedal stop, silent connected sensors (armed at 0% and automatic recovery), Game status and output reason, brake, sensor disconnect/reconnect, required rearm, overlay, session pause/resume, CSV export, profile/settings persistence, smaller window and normal close. Screenshots visually inspected.
- Prior rc.1 graphical run: approximately 15.9 seconds wall time, 1.1 seconds process CPU and 51.9 MiB peak resident memory, including screenshot capture. This is a Linux simulation measurement, not Windows performance or game FPS evidence.
- Source and test suite require no real sensors. No game files, game configuration, system drivers or system settings were modified.

## Windows automated checks

The GitHub Actions pipeline runs the full tests on Linux and Windows, builds a Windows x64 portable package with bundled Tk/Bleak/WinRT, checks real Windows imports and initialization, exercises the packaged GUI in demo mode, produces a zip and SHA-256, and creates a prerelease only after these checks pass. The prior rc.1 Windows build and GUI smoke passed in GitHub Actions. The rc.2 release is gated on passing the updated checks.

## Physical acceptance checklist for Ralf

Perform these in sequence in offline single-player only. Stop if a required safety check fails.

1. Extract and open the Windows portable build as a normal user. Confirm first-launch wizard and all five dashboard pages. Confirm the Bluetooth adapter is detected; check Windows display scaling.
2. Set one Magene S314 to Speed and one to Cadence. Wake both, scan, connect both in ViceCycle, assign actual measurement roles. Move each independently; verify unique IDs, mode, speed/cadence, and battery if readable.
3. Start broadcast on the vívoactive 6 and connect it simultaneously. Verify a plausible HR reading. Disconnect HR alone: pedaling data remains usable.
4. Set measured wheel circumference. Spin the wheel/crank, then stop; compare against actual sensor rotation or Garmin. Try low cadence and several minutes of inactivity. Verify no false spike; a stale measurement releases both pedal keys without disarming while the BLE link remains connected. Pedal again and verify automatic recovery after fresh valid samples. Actual disconnect or focus loss requires explicit rearm.
5. In Game test-only mode (no game input), check output duty rises with speed, cadence stop and controller brake release both output keys, and emergency stop works. Test saving and reopening settings.
6. Open Darner v2026.12.30.01 using your existing installation. Select Darner keyboard/mouse mode and Auto input. Confirm GTA VI's default controller layout and determine the actual RT/R2 and optional A/Cross keyboard bindings on a mounted bicycle. Verify manual keyboard and controller simultaneously. Do not proceed if the game fails to accept these combined inputs.
7. Enter verified bindings in ViceCycle. Choose the actual render window and confirm the offline bicycle. Uncheck test mode, enable cycling, and start slowly. Verify steering, camera and brake with the physical controller at the same time. Confirm stop-pedaling permits natural coasting. Adjust speed scaling/smoothing to taste; this is open loop.
8. While exercising in a safe spot, test Alt-Tab focus loss, required-sensor disconnection, controller disconnect, emergency stop and normal app close. Each must cease synthetic cycling output; re-enable only once ready. Never test forced process termination while a key is held.
9. Start a 5–10 minute workout, pause/resume, end and export CSV. Check measured distance and HR against Garmin; initial baseline, connection gaps and sampling may omit data. Check that unavailable data is blank. Record independently on Garmin if desired.
10. Test overlay in windowed/borderless rendering. Confirm opacity, resize, move, click-through and no noticeable input interference. Measure Windows process CPU/RAM in Task Manager and compare game FPS with overlay off/on in the same scene. Use the dashboard fallback if needed.

Record pass/fail, exact runner version, controller model and observed failures. For any other runner, repeat the mapping and safety checks. Passing simulations or Windows compilation alone does not establish physical compatibility or production readiness.
