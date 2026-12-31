# ViceCycle 0.2.0-rc.1

Windows 11 x64 portable release candidate. Extract the entire zip, open ViceCycle.exe, and follow the first-launch guide. No admin or manual runtime installation is required for normal packaged use.

- Distinguishes identical-name BLE sensors by identifier and actual wheel/crank measurement mode.
- Separate speed and cadence sources, optional standard BLE HR, remembered devices and reconnect.
- Validated CSC counter/time rollover, stale/zero motion, outlier handling and source epochs.
- Provisional configurable pedal key and optional faster-pedal key; XInput brake suppression, focus watchdog, emergency stop and disconnect handling.
- Local workout recording, CSV export, profiles, setup guide, desktop overlay and safe demo mode.
- 54 unit tests and actual interactive Linux demo workflow passed in development. This prerelease is gated on the Windows packaged smoke test.

**Not yet hardware-verified:** Magene S314, Garmin vívoactive 6, real controller input coexistence, Darner v2026.12.30.01 keyboard mapping, in-game response or Windows performance. Use the checklist in VALIDATION.md. No FIT, ANT+ backend, virtual gamepad, direct game telemetry or exact speed synchronization. The unsigned package does not install game files or drivers.
