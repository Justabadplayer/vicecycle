# ViceCycle

ViceCycle is a Windows application that lets you ride a bicycle in GTA VI using real Bluetooth cycling sensors. Pedal your indoor bike to move in-game while using a controller to steer, brake and look around.

## Features

- Bluetooth speed, cadence and heart rate sensor support
- Pedaling input based on real cycling speed and cadence
- Controller support for steering, braking and camera movement
- Customizable in-game cycling HUD
- Live workout statistics and heart rate zones
- Workout recording, recovery, history and CSV/FIT export
- Workout summaries and optional virtual route tracking
- Automatic sensor reconnection
- Configurable cycling sensitivity and wheel circumference
- Demo mode for testing without sensors
- Offline operation with no account required

## Requirements

- Windows 11 (64-bit)
- Bluetooth Low Energy (BLE) adapter
- Bluetooth speed and cadence sensors
- Heart rate monitor (optional)
- Game controller (recommended)
- GTA VI with a compatible runner

## Installation

1. Download the latest Windows build from the Releases page.
2. Extract the ZIP file.
3. Open `ViceCycle.exe`.
4. Follow the setup guide.

Keep the included `_internal` folder alongside the executable.

## Connecting Sensors

1. Wake your sensors by spinning your pedals and wheel.
2. Open the Devices tab and select **Scan Bluetooth**.
3. Connect your speed and cadence sensors.
4. Connect a Bluetooth heart rate monitor, if available.
5. Set your wheel circumference in Settings.
6. Check that your sensor readings update while pedaling.

## Game Setup

Launch GTA VI offline, mount a bicycle, select its gameplay window in the Game tab, verify the pedal binding, then enable cycling. For Darner, select Darner keyboard/mouse controls and Auto input mode. If input is ignored, verify the runner's actual keyboard binding and controller coexistence before riding.

## Controls

| Action | Input |
|---|---|
| Pedal | Real bicycle |
| Accelerate | Increase cycling speed |
| Coast | Stop pedaling |
| Steer | Left analog stick |
| Look around | Right analog stick |
| Brake | LT / L2 |
| Toggle cycling | Ctrl + Alt + F8 |
| Toggle HUD | Ctrl + Alt + F9 |
| Emergency stop | Ctrl + Alt + F12 |

Game bindings may vary depending on your runner and control scheme. Hotkeys are configurable in Settings.

## Cycling HUD

The overlay displays:

- Speed
- Cadence
- Heart rate
- Heart rate zone
- Distance
- Elapsed workout time

## Workout Recording

Start, pause, resume and end a workout in Ride. The completed summary shows sensor statistics, heart rate zones, elapsed/timer/moving time, charts and a route if available. History retains previously committed data if the app closes unexpectedly; the last uncommitted second may be lost.

Select **Export for Strava** on a completed workout and save the FIT file. Upload it manually at [Strava](https://www.strava.com/upload/select).

- **Indoor FIT:** physical speed and distance, cadence and heart rate. No GPS or elevation.
- **Virtual FIT (experimental):** measured game position, game-derived distance/speed/elevation, real cadence and HR. Physical distance stays separate in the app and CSV.

The FIT format is validated with Garmin's official decoder. Actual Strava uploads and virtual classification have not been verified. Keep virtual uploads private if Strava does not recognize the virtual sport type; do not use outdoor segment leaderboards. Demo workouts are not uploadable through the Strava button.

## Virtual Route Tracking (Optional)

Route capture requires a compatible third-party GTA 6 Mod SDK host and the optional ViceCycle position adapter included in the Windows release. Follow the [telemetry setup guide](native/README.md). No game files or drivers are automatically installed.

Enable Capture game position in Route, confirm the offline gameplay window in Game, start a workout and return to the game. Pause before leaving the bicycle. The SDK exposes player position, not verified bicycle occupancy or direct vehicle speed. Route and speed are derived from accepted positions; missing telemetry, pauses and jumps break the route.

The path is projected onto a fixed virtual geographic reference for FIT export, not real outdoor GPS or a real-world map of Leonida. No route, elevation or power is invented when measurements are unavailable.

## Compatibility

ViceCycle supports standard Bluetooth Cycling Speed and Cadence (CSC) sensors and Bluetooth heart rate monitors. The normal app does not modify game files or install drivers. The optional telemetry module is experimental and depends on a compatible SDK/game build; physical validation is still required.

## Development

ViceCycle is currently in active development. The workout upgrade passed 90 local automated tests and desktop simulation, including independent FIT decoding. Windows release builds run through GitHub Actions. Actual hardware, SDK and Strava compatibility still need testing.

### Planned Features

- Verified mounted-bicycle speed and occupancy
- Power meter support
- Smart trainer support
- ANT+ connectivity
- Direct Strava upload (optional)

## Disclaimer

ViceCycle is an unofficial, independent project intended for offline single-player indoor cycling. It is not affiliated with Rockstar Games or Take-Two Interactive.
- [Bleak WinRT backend](https://bleak.readthedocs.io/en/stable/backends/windows.html)
- [Microsoft SendInput](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-sendinput)
- [Win32 extended window styles](https://learn.microsoft.com/windows/win32/winmsg/extended-window-styles) and [mouse activation](https://learn.microsoft.com/windows/win32/inputdev/wm-mouseactivate)
- [PyInstaller operating modes](https://pyinstaller.org/en/stable/operating-mode.html)
