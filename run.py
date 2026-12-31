"""Application entry point and packaging smoke test."""
import sys

def main():
    if "--self-test" in sys.argv:
        import tkinter
        from bleak import BleakClient, BleakScanner
        from vicecycle.windows import WindowsBridge
        from vicecycle.core import Config
        if sys.platform=="win32":
            import winrt.windows.devices.bluetooth
            import winrt.windows.devices.bluetooth.advertisement
            import winrt.windows.devices.bluetooth.genericattributeprofile
            WindowsBridge()
        Config().validate()
        from vicecycle.ui_smoke import run
        run()
        return
    if "--ui-smoke" in sys.argv:
        from vicecycle.ui_smoke import run
        run()
        print("ViceCycle desktop workflow smoke test passed")
        return
    from vicecycle.app import main as run_gui
    run_gui()

if __name__ == "__main__":
    if "--self-test" in sys.argv:
        try:main()
        except BaseException:
            import traceback
            from pathlib import Path
            Path("self-test.log").write_text(traceback.format_exc(),encoding="utf-8")
            sys.exit(1)
    else:main()
