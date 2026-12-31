# ViceCycle 0.2.0-rc.2

This Windows 11 x64 portable release candidate fixes the aggressive sensor timeout behavior reported with Magene S314 sensors.

- Connected sensors may stop transmitting when stationary. Stale required measurements now release both pedal and optional faster-pedal keys without disarming cycling. Fresh, valid readings automatically resume control while the selected game remains focused and braking is inactive.
- Zero speed, insufficient cadence, stale speed/cadence, initial measurement wait, braking and normal pulse gaps have distinct output reasons.
- Actual disconnect, explicit disconnect, source/connection changes, game focus loss, emergency stop and application close still latch cycling off.
- Duplicate stationary notifications cannot revive an old moving speed or cadence after timeout.
- Game tab clearly displays ENABLED / DISABLED / ARMING, test-only state, pedal duty, key state, exact reason and a context-aware toggle button.
- 63 automated tests passed locally. The release remains gated on the Windows package and graphical smoke tests.

Extract the whole Windows ZIP and run ViceCycle.exe. Existing local device settings and workout history are preserved. Actual Magene, Garmin and Darner behavior still requires validation on the target PC. This update does not change game files or install drivers.
