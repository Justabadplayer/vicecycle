# ViceCycle

ViceCycle is a Windows application that lets you ride a bicycle in GTA VI using real Bluetooth cycling sensors. Pedal your indoor bike to move in-game while using a controller to steer, brake and look around.

## Features

- Bluetooth speed, cadence and heart rate sensor support
- Pedaling input based on real cycling speed and cadence
- Controller support for steering, braking and camera movement
- Customizable in-game cycling HUD
- Live workout statistics and heart rate zones
- Workout recording, history and CSV export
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

Sensors can be connected directly through ViceCycle without manually pairing them in Windows.

## Game Setup

1. Launch GTA VI in offline single-player mode.
2. Find and mount a bicycle.
3. Open the Game tab in ViceCycle.
4. Select the active game window.
5. Verify your pedal key binding.
6. Disable test mode and enable cycling.
7. Return to the game and start pedaling.

For Darner users, set keyboard and mouse controls to **Darner** and input mode to **Auto**. Restart the game if required.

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

The HUD can be moved, resized and adjusted for opacity and scale. Click-through mode allows it to remain visible without interfering with gameplay.

Borderless windowed mode is recommended.

## Workout Recording

Start a workout from the Ride tab to record your cycling session. Completed workouts are saved locally and can be viewed in History.

Recorded statistics include:

- Workout duration
- Total distance
- Average and maximum speed
- Average cadence
- Average, minimum and maximum heart rate

Workouts can currently be exported as CSV files.

## Compatibility

ViceCycle supports standard Bluetooth Cycling Speed and Cadence (CSC) sensors and Bluetooth heart rate monitors.

The application uses external keyboard input and does not modify game files, inject code or install virtual controller drivers.

Current limitations:

- Speed and distance are measured from physical sensors rather than in-game telemetry.
- ANT+ sensors are not currently supported.
- Power meters and smart trainer control are not yet implemented.
- FIT and Strava-compatible activity export are planned.
- Compatibility may vary between runners.

## Development

ViceCycle is currently in active development. Hardware compatibility, game integration and performance are still being tested.

### Planned Features

- In-game speed and distance telemetry
- FIT export and Strava compatibility
- Power meter support
- Smart trainer support
- ANT+ connectivity
- Detailed post-workout statistics

## Disclaimer

ViceCycle is an unofficial, independent project intended for offline single-player indoor cycling. It is not affiliated with Rockstar Games or Take-Two Interactive.
- [Bleak WinRT backend](https://bleak.readthedocs.io/en/stable/backends/windows.html)
- [Microsoft SendInput](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-sendinput)
- [Win32 extended window styles](https://learn.microsoft.com/windows/win32/winmsg/extended-window-styles) and [mouse activation](https://learn.microsoft.com/windows/win32/inputdev/wm-mouseactivate)
- [PyInstaller operating modes](https://pyinstaller.org/en/stable/operating-mode.html)
