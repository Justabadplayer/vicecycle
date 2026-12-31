# Optional position telemetry adapter

The normal ViceCycle application requires no mod, injection, administrator access, or game-file changes. This separately built adapter is optional and experimental, intended only for offline single-player.

## Install only if you want route tracking

1. Consult the [GTA 6 Mod SDK](https://github.com/KillianG/gta6-mod-sdk) documentation and obtain a compatible SDK host from its own trusted maintainer. The SDK is experimental, build-specific and not supplied by Rockstar or by ViceCycle. Do not install it unless you are comfortable with its risks.
2. With the game closed, place the SDK host as instructed by its maintainer, then copy **only** `ViceCycleTelemetry.dll` from this release's optional telemetry directory into the SDK's mod subfolder (typically `%LOCALAPPDATA%\darner\mods\gta6-mod-sdk\` or the equivalent VIctory directory). Do not replace existing mods, title files or runner executables. No driver is needed.
3. Launch the game offline, mount a bicycle and select the actual gameplay window in ViceCycle. Confirm the bicycle/pedal mapping in Game. On Route, turn on **Capture game position**, start a workout and return focus to the game. If the SDK's player API is supported, the route status should become “Receiving player position.”
4. End the workout to see the measured route; pause the workout before dismounting, teleporting, entering a car or doing other gameplay. The SDK does not expose a verified bicycle occupancy or direct vehicle-speed API.
5. To remove the adapter, close the game and delete only `ViceCycleTelemetry.dll` from the SDK's mod subfolder. Turn capture off in ViceCycle. Leave your other mods unchanged.

## Limitations

- The documented API is `player_position` (metres) called only during the SDK's frame callback, gated by `available(VICTORY_GAME_FEATURE_PLAYER)`. The SDK documentation identifies game build `6AF783D4` / Xbox Series v1.0.2.1. Runner version alone does not establish compatibility. It has not been tested on the user's actual game or on a mounted bicycle.
- No title-memory scanning, hooks, write functions, game commands, direct vehicle speed or altitude above mean sea level are implemented by this adapter. Game Z is virtual height. The SDK host itself is a separate experimental in-process mod loader and may use hooks; ViceCycle does not install or redistribute it.
- The desktop captures position only when the selected confirmed game is focused and test/demo modes are off. Derived player motion speed, horizontal distance and ascent are based on actual accepted positions, not on input duty or cadence. Unavailable points are not extrapolated; pauses, gaps and jumps start new segments.
- Other loaders may implement the same SDK ABI, but are unverified. ViceHook documents script-native entity coordinates and speed; this is a possible alternative but requires separate host and bicycle-occupancy validation, not present in this release. No supported external telemetry was verified for Tequila/LMB. If the API is missing, continue recording sensor-only workouts.

## Protocol and build

The optional adapter sends a non-blocking binary UDP packet at most twice per second to **127.0.0.1:47616**. The packet is 32 bytes, little-endian: magic `VCP1`, uint32 version 1, uint32 game process ID, uint64 Windows boot-clock milliseconds, and three float32 game coordinates (X/Y/Z). It exposes no listener in the game, receives no commands and makes no external network connection. The desktop binds loopback only, validates version, PID, freshness, range and packet order, and breaks the route when data stops. Local processes are trusted; this is not an authenticated network protocol. Only enable it when using the intended adapter.

The checked-in upstream C header (Git blob `c0835aa2e222e55762cfb0607fc4796e2cc0309c`) is from KillianG's MIT-licensed SDK. See the accompanying MIT license. The released optional DLL is built by GitHub Actions with Visual Studio x64 and CMake; no SDK binaries are embedded. To build locally on a development system:

```
cmake -S native -B build/telemetry -A x64
cmake --build build/telemetry --config Release
```

The SDK host is not necessary for compilation. Successful compilation does not establish in-game operation.
