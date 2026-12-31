# Third-party dependencies

ViceCycle is an independent application, not affiliated with Rockstar Games, Garmin, Magene, or the runner developers. All respective marks belong to their owners. No game files or third-party runner code are bundled.

| Dependency | Role | License / attribution |
| --- | --- | --- |
| CPython | Python runtime and standard library | [Python Software Foundation license and incorporated notices](https://docs.python.org/3/license.html) |
| Tcl/Tk | Native Tk desktop toolkit | [Tcl/Tk license](https://www.tcl.tk/software/tcltk/license.html) |
| Bleak | Bluetooth LE client | [MIT — Henrik Blidh and contributors](https://github.com/hbldh/bleak/blob/develop/LICENSE) |
| PyWinRT projections and runtime | Native Windows Runtime APIs | [MIT — Microsoft and PyWinRT contributors](https://github.com/pywinrt/pywinrt/blob/main/LICENSE) |
| PyInstaller | Build-time bundling, bootloader | [GPL-2.0 with bootloader/distribution exception; selected files Apache-2.0](https://pyinstaller.org/en/stable/license.html) |
| SQLite | Local database via standard library | [Public domain](https://www.sqlite.org/copyright.html) |

The Windows build executes `scripts/collect_licenses.py` to copy unmodified license/notice files supplied by the installed Python distribution and package metadata into the portable application's `licenses/` directory. The index lists actual installed package versions and copied notice files. Release reviewers should verify that those files are retained in the archive. The PyInstaller exception allows distribution of bundled application code under its own license; the independent dependencies retain their own licenses.

No project-wide open-source license is chosen here because the repository owner has not selected one.
