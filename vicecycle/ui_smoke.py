"""Real Tk workflow smoke test. Uses only simulated sensors and temporary files.

Run with python run.py --ui-smoke, or the bundled binary's --self-test.
The Windows build also checks imports and Win32 API initialization.
"""
from __future__ import annotations
import csv, os, tempfile, time
from pathlib import Path

def run(screenshot_dir=None):
    import tkinter as tk
    from unittest.mock import patch
    from .app import ViceCycle
    with tempfile.TemporaryDirectory(prefix="vicecycle-ui-") as temp:
        root=tk.Tk()
        app=None
        errors=[]
        class DryBle:
            def __init__(self,events,saved):self.events=events;self.events.put(("availability",False))
            def scan(self):self.events.put(("notice","Simulated UI test — no Bluetooth scan"))
            def close(self):pass
        try:
            with patch("vicecycle.app.data_dir",return_value=Path(temp)),patch("vicecycle.app.BluetoothWorker",DryBle):
                app=ViceCycle(root)
            original=app.callback_error
            def callback_error(typ,err,tb):
                errors.append(str(err))
                original(typ,err,tb)
            app.callback_error=callback_error
            root.report_callback_exception=callback_error

            def pump(seconds=.15):
                deadline=time.monotonic()+seconds
                while time.monotonic()<deadline:
                    root.update();time.sleep(.015)

            def capture(name):
                if screenshot_dir:
                    from PIL import ImageGrab
                    pump(.35);root.update_idletasks()
                    ImageGrab.grab(xdisplay=os.environ.get("DISPLAY")).save(Path(screenshot_dir)/(name+".png"))

            def until(check,seconds=6):
                deadline=time.monotonic()+seconds
                while time.monotonic()<deadline:
                    pump(.08)
                    if check():return
                raise AssertionError("Timed out during UI workflow")

            def button(parent,text):
                for child in parent.winfo_children():
                    try:
                        if str(child.cget("text"))==text and callable(getattr(child,"invoke",None)):return child
                    except tk.TclError:pass
                    try:return button(child,text)
                    except LookupError:pass
                raise LookupError(text)

            # First-launch guide, not bypassed.
            pump(.5)
            assert app.wizard_window.winfo_exists()
            capture("01-first-launch")
            button(app.wizard_window,"Next").invoke();pump()
            button(app.wizard_window,"Next").invoke();pump()
            button(app.wizard_window,"Finish setup").invoke();pump()
            assert app.current=="Devices" and app.prefs.initialized
            app.sim_enabled.set(True);app.switch_sim()
            until(lambda: app.read(time.monotonic()).speed is not None and app.read(time.monotonic()).cadence is not None)
            # Both simulated sensors share their name but not IDs or roles.
            speed=app.simhub.get("sim-speed");cadence=app.simhub.get("sim-cadence")
            assert speed.name==cadence.name
            assert speed.capabilities=={"Speed"} and cadence.capabilities=={"Cadence"}
            assert "sim-speed" in app.device_tree.get_children() and "sim-cadence" in app.device_tree.get_children()
            capture("02-devices")
            app.show("Game");app.enable()
            until(lambda: app.controller.duty>.2)
            assert app.test_mode.get() and not app.guard.armed
            until(lambda:"CYCLING ENABLED" in app.cycling_state.cget("text"))
            assert app.enable_btn.cget("text")=="Disable cycling"
            capture("03-game")
            # Silence the notifications without sending a disconnect event.
            with patch.object(app.sim,"tick"):
                until(lambda:"stale" in app.controller.reason,seconds=7)
                assert app.controller.enabled and not app.controller.held and app.controller.duty==0
                until(lambda:"stale" in app.output_reason.cget("text"))
                assert "CYCLING ENABLED" in app.cycling_state.cget("text")
                capture("03b-game-stale")
            until(lambda:app.controller.duty>.1)
            assert app.controller.enabled
            capture("03c-game-resumed")

            app.show("Ride");app.record_btn.invoke();pump(2)
            assert app.db.id and app.db.summary()["duration"]>0
            # Exercise the visibility hotkey without changing cycling mode.
            if app.bridge.supported:
                root.focus_force();pump(.25)
                foreground=app.bridge.user.GetForegroundWindow()
            else:foreground=None
            with patch.object(app.bridge,"key_pressed",side_effect=lambda key:key==app.c.overlay_hotkey):
                until(lambda:app.overlay is not None)
                pump(.3)
                assert app.overlay is not None # held chord toggles once, not repeatedly
            pump(.2)
            assert app.controller.enabled and app.overlay.data.speed!="—"
            assert app.overlay.data.cadence!="—" and app.overlay.data.heart!="—"
            assert app.overlay.data.zone.position is not None
            assert "REC" in app.overlay.data.status
            if app.bridge.supported:
                native=app.overlay
                assert native.u.IsWindowVisible(native.hwnd)
                assert native.foreground()!=native.hwnd
                if foreground:assert native.foreground()==foreground
                style=native.u.GetWindowLongPtrW(native.hwnd,-20)
                assert style & 0x08000000 and style & 0x80000 and style & 0x8
                assert native.u.SendMessageW(native.hwnd,0x21,0,0)==3
                native.u.UpdateWindow(native.hwnd);assert not native.error,native.error
            capture("04-overlay")
            app.sim.toggle_link("sim-hr")
            until(lambda:app.overlay.data.heart=="—")
            assert app.overlay.data.zone.position is None and app.controller.enabled
            capture("04b-overlay-missing-hr")
            app.sim.toggle_link("sim-hr");until(lambda:app.overlay.data.heart!="—")
            # HUD-only settings may change during a workout; they do not disarm.
            app.setting_vars["overlay_scale"].set("1.25")
            app.setting_vars["overlay_position"].set("Top right")
            app.setting_vars["overlay_clickthrough"].set("True")
            app.setting_vars["overlay_opacity"].set("0.92")
            assert app.save_settings() and app.controller.enabled and app.db.id
            pump(.4)
            if app.bridge.supported:
                native=app.overlay;assert native.rect()[2:]==(445,232)
                assert native.u.GetWindowLongPtrW(native.hwnd,-20)&0x20
                assert native.foreground()!=native.hwnd
                native.u.UpdateWindow(native.hwnd);assert not native.error,native.error
            capture("04c-overlay-scaled")
            from .storage import Preferences
            saved=Preferences(Path(temp)).config
            assert saved.overlay_scale==1.25 and saved.overlay_position=="Top right" and saved.overlay_visible
            with patch.object(app.bridge,"key_pressed",side_effect=lambda key:key==app.c.overlay_hotkey):
                until(lambda:app.overlay is None)
            pump(.35);assert app.controller.enabled
            # Overlay errors must not interrupt cycling or the workout.
            with patch("vicecycle.app.create_hud",side_effect=RuntimeError("test HUD failure")):
                app.toggle_overlay()
            assert app.controller.enabled and app.overlay is None and app.db.id
            capture("05-ride")
            app.sim_cadence.set(0)
            until(lambda: app.controller.reason.startswith("Coasting"),seconds=6)
            assert not app.controller.held and app.controller.duty==0
            app.sim_cadence.set(78)
            until(lambda: app.controller.duty>.1)
            app.demo_brake.set(True)
            until(lambda: app.controller.reason=="Braking")
            assert not app.controller.held
            app.demo_brake.set(False)
            until(lambda: app.controller.duty>.1)
            app.show("Devices");app.device_tree.selection_set("sim-speed");app.toggle_demo_link()
            until(lambda:not app.controller.enabled)
            assert not app.controller.held
            assert "disconnected" in app.controller.reason
            until(lambda:"CYCLING DISABLED" in app.cycling_state.cget("text"))
            assert app.enable_btn.cget("text")=="Enable cycling"
            app.toggle_demo_link()
            until(lambda:app.read(time.monotonic()).speed is not None)
            assert not app.controller.enabled
            app.show("Game");app.enable();until(lambda:app.controller.duty>.1)
            app.emergency();assert not app.controller.enabled and not app.controller.held
            app.show("Ride");app.pause_btn.invoke();assert app.db.paused
            old=app.db.summary()["duration"];pump(1.2);assert app.db.summary()["duration"]==old
            app.pause_btn.invoke();pump(1.2)
            session=app.db.id;app.record_btn.invoke();pump(.4)
            assert app.summary_window.winfo_exists()
            capture("06-summary-demo")
            app.summary_window.destroy()
            app.show("History");app.history_tree.selection_set(session);app.history_detail()
            target=Path(temp)/"demo.csv"
            with patch("vicecycle.app.filedialog.asksaveasfilename",return_value=str(target)):app.export()
            with target.open() as f:rows=list(csv.DictReader(f))
            assert len(rows)>=2 and all(r["simulated"]=="1" for r in rows)
            capture("06-history")
            app.show("Settings");app.setting_vars["wheel_mm"].set("2150");app.profile_var.set("Demo test")
            app.save_profile();assert app.prefs.profiles["Demo test"]["wheel_mm"]==2150
            app.setting_vars["wheel_mm"].set("2105");app.save_settings();app.load_profile()
            assert app.c.wheel_mm==2150
            capture("07-settings")
            root.geometry("940x690");app.show("Devices");pump(.4);capture("08-small-window")
            # Exit simulation and ensure the real output path never armed.
            app.sim_enabled.set(False);app.switch_sim();assert not app.test_mode.get() and not app.guard.armed
            # Exercise optional route display with local synthetic fixtures only.
            # The demo session above must never have acquired virtual coordinates.
            assert app.db.summary(session)["virtual_distance"] is None
            from .core import Reading
            from .telemetry import Position
            from .windows import Window
            app.target=Window(0,123,"Synthetic test window","fixture")
            app.confirmed.set(True)
            app.route_enabled.set(True)
            start=time.monotonic()
            def fixture_position(pid,now):
                if not pid:return None
                t=now-start
                return Position(pid,int(t*1000),t*5,t*2,t*.8,now)
            with patch.object(app.bridge,"focused",return_value=True),patch.object(app.telemetry,"poll",side_effect=fixture_position),patch.object(app,"read",return_value=Reading(18,80,145,1,"fixture")):
                app.show("Ride");app.toggle_record();app.show("Route");pump(3.3)
                assert app.db.summary()["virtual_distance"]>0
                assert "Receiving player position" in app.route_status.cget("text")
                assert len(app.route_canvas.find_all())>5
                capture("09-live-route")
                session=app.db.id;app.toggle_record();pump(.3)
                assert app.summary_window.winfo_exists()
                assert app.db.summary(session)["virtual_distance"]>0
                capture("10-virtual-summary")
                target=Path(temp)/"fixture-virtual.fit"
                with patch("vicecycle.app.messagebox.askyesnocancel",return_value=True),patch("vicecycle.app.messagebox.showinfo"),patch("vicecycle.app.filedialog.asksaveasfilename",return_value=str(target)):
                    button(app.summary_window,"Export for Strava").invoke()
                assert target.read_bytes()[8:12]==b".FIT"
                app.summary_window.destroy()
            app.route_enabled.set(False);app.target=None
            app.show("History");app.history_tree.selection_set(session);app.open_history();pump(.2)
            assert app.summary_window.winfo_exists();app.summary_window.destroy()
            assert not app.guard.armed
            assert not errors,errors
            app.close();assert app.closed
        finally:
            if app and not app.closed:app.close()
            elif app is None:root.destroy()
    return True
