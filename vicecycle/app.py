"""ViceCycle Windows desktop interface."""
from __future__ import annotations
import sys, os, queue, time, traceback, sqlite3, tkinter as tk
from tkinter import ttk, messagebox, filedialog
from dataclasses import fields,asdict,replace
from datetime import datetime
from pathlib import Path
from .core import Config,SensorHub,CyclingController,KEYS
from .bluetooth import BluetoothWorker,SimulatedSensors
from .storage import Preferences,Workouts,data_dir
from .windows import WindowsBridge,InputGuard,WindowsInstance
from .hud import hud_data,POSITIONS
from .hud_window import create_hud
from .telemetry import TelemetryReceiver
from .workout_view import draw_route,draw_graph,draw_zones
from .fit_export import has_virtual_route

BG="#111719"; PANEL="#192225"; PANEL2="#212d30"; TEXT="#edf2f1"; SUB="#9caeae"; GREEN="#9ee17e"; WARN="#ffcb76"; RED="#ff9c91"
FONT="Segoe UI" if sys.platform=="win32" else "DejaVu Sans"
def fmt(v,d=0):
    return "—" if v is None else f"{v:.{d}f}"
def duration(v):
    s=int(v or 0);return f"{s//3600:02}:{s//60%60:02}:{s%60:02}"

class ViceCycle:
    def __init__(self,root):
        self.root=root;root.title("ViceCycle"); root.geometry("1100x735");root.minsize(940,690);root.configure(bg=BG)
        self.base=data_dir();self.prefs=Preferences(self.base);self.c=self.prefs.config
        self.db=Workouts(self.base/"workouts.sqlite3")
        self.telemetry=TelemetryReceiver();self.last_route_refresh=0.;self.position=None
        self.route_enabled=tk.BooleanVar(value=self.c.route_capture)
        if self.route_enabled.get():self.telemetry.open()
        self.hub=SensorHub();self.simhub=SensorHub()
        self.events=queue.Queue();self.worker=BluetoothWorker(self.events,self.prefs.devices)
        self.sim=SimulatedSensors(self.events)
        self.bridge=WindowsBridge();self.guard=InputGuard(self.bridge)
        self.controller=CyclingController(self.send_input,self.send_sprint)
        self.target=None;self.armed_until=0.;self.key_state={};self.discovered={};self.capabilities={}
        self.pending_notice="Wake your speed and cadence sensors to begin."
        self.device_rows={};self.demo_brake=tk.BooleanVar(value=False);self.bluetooth_available=False
        self.closed=False;self.last_refresh=0.;self.last_stats=0.;self.overlay=None;self.demo_output=False
        self.sim_enabled=tk.BooleanVar(value=False);self.sim_speed=tk.DoubleVar(value=22)
        self.sim_cadence=tk.DoubleVar(value=78);self.sim_hr=tk.DoubleVar(value=132)
        self.test_mode=tk.BooleanVar(value=False);self.confirmed=tk.BooleanVar(value=False);self.allow_unmonitored_brake=tk.BooleanVar(value=False);self.had_xinput=False
        self.values={};self.setup_style();self.build_shell()
        self.pages={}
        for name,fn in [("Ride",self.build_ride),("Devices",self.build_devices),("Game",self.build_game),("Route",self.build_route),("History",self.build_history),("Settings",self.build_settings)]:
            frame=tk.Frame(self.main,bg=BG);self.pages[name]=frame;fn(frame)
        self.show("Ride");self.refresh_devices();self.refresh_windows();self.refresh_history()
        self.root.protocol("WM_DELETE_WINDOW",self.close)
        self.root.report_callback_exception=self.callback_error
        self.tick()
        if not self.prefs.initialized:self.root.after(300,self.wizard)
        if self.c.overlay_visible:self.root.after(500,self.restore_overlay)

    def setup_style(self):
        s=ttk.Style();s.theme_use("clam")
        s.configure(".",font=(FONT,10),background=BG,foreground=TEXT)
        s.configure("TButton",background=PANEL2,foreground=TEXT,borderwidth=0,padding=(12,8))
        s.map("TButton",background=[("active","#344447"),("disabled",PANEL)],foreground=[("disabled","#65777a")])
        s.configure("Accent.TButton",background=GREEN,foreground="#17231a",font=(FONT,10,"bold"))
        s.map("Accent.TButton",background=[("active","#bcf39e")])
        s.configure("TEntry",fieldbackground=PANEL2,foreground=TEXT,insertcolor=TEXT,borderwidth=0,padding=6)
        s.configure("TCombobox",fieldbackground=PANEL2,foreground=TEXT,selectbackground=PANEL2,selectforeground=TEXT,arrowcolor=TEXT,padding=5)
        s.map("TCombobox",fieldbackground=[("readonly",PANEL2)],foreground=[("readonly",TEXT)])
        s.configure("TCheckbutton",background=BG,foreground=TEXT);s.map("TCheckbutton",background=[("active",BG)])
        s.configure("Treeview",background=PANEL,fieldbackground=PANEL,foreground=TEXT,rowheight=32,borderwidth=0,font=(FONT,10))
        s.configure("Treeview.Heading",background=PANEL2,foreground=SUB,font=(FONT,9,"bold"),borderwidth=0,padding=7)
        s.map("Treeview",background=[("selected","#365145")],foreground=[("selected",TEXT)])
        s.configure("Horizontal.TScale",background=BG,troughcolor=PANEL2)
    def label(self,p,text="",size=11,color=TEXT,bold=False,bg=None,**kw):
        return tk.Label(p,text=text,font=(FONT,size,"bold" if bold else "normal"),fg=color,bg=bg or p["bg"],**kw)
    def button(self,p,text,cmd,accent=False,**kw):
        return ttk.Button(p,text=text,command=cmd,style="Accent.TButton" if accent else "TButton",**kw)
    def build_shell(self):
        side=tk.Frame(self.root,bg=PANEL,width=172);side.pack(side="left",fill="y");side.pack_propagate(False)
        self.label(side,"VICECYCLE",17,GREEN,True).pack(anchor="w",padx=17,pady=(24,5))
        self.label(side,"INDOOR RIDING",9,SUB).pack(anchor="w",padx=19,pady=(0,22))
        self.nav={}
        for name in ["Ride","Devices","Game","Route","History","Settings"]:
            b=tk.Button(side,text=name,anchor="w",font=(FONT,12),relief="flat",bd=0,highlightthickness=0,fg=TEXT,bg=PANEL,activebackground=PANEL2,activeforeground=TEXT,padx=20,pady=10,command=lambda n=name:self.show(n));b.pack(fill="x",padx=8,pady=2);self.nav[name]=b
        self.button(side,"Setup guide",self.wizard).pack(side="bottom",padx=10,pady=15,fill="x")
        body=tk.Frame(self.root,bg=BG);body.pack(side="left",fill="both",expand=True)
        self.footer=self.label(body,"",9,SUB,anchor="w",wraplength=760,justify="left")
        self.footer.pack(side="bottom",fill="x",padx=24,pady=(3,12))
        self.main=tk.Frame(body,bg=BG);self.main.pack(fill="both",expand=True,padx=25,pady=(22,5))
    def show(self,name):
        for n,f in self.pages.items():f.pack_forget();self.nav[n].config(bg=PANEL2 if n==name else PANEL,fg=GREEN if n==name else TEXT)
        self.pages[name].pack(fill="both",expand=True);self.current=name
        if name=="History":self.refresh_history()
        if name=="Devices":self.refresh_devices()
        if name=="Route":self.refresh_route()
    def heading(self,p,title,sub=None):
        self.label(p,title,24,TEXT,True).pack(anchor="w",pady=(0,5))
        if sub:self.label(p,sub,10,SUB,wraplength=760,justify="left").pack(anchor="w",pady=(0,17))
    def metric(self,p,name,unit,row,col,large=False):
        frame=tk.Frame(p,bg=PANEL,padx=15,pady=12);frame.grid(row=row,column=col,sticky="nsew",padx=5,pady=5)
        self.label(frame,name.upper(),9,SUB,True).pack(anchor="w")
        val=self.label(frame,"—",33 if large else 22, GREEN if large else TEXT,True);val.pack(anchor="w")
        self.label(frame,unit,10,SUB).pack(anchor="w")
        self.values[name]=(val,frame.winfo_children()[-1])
    def build_ride(self,p):
        self.heading(p,"Ride")
        self.mode_label=self.label(p,"Cycling disabled",12,WARN,True);self.mode_label.pack(anchor="w",pady=(0,7))
        metrics=tk.Frame(p,bg=BG);metrics.pack(fill="x")
        for i in range(3):metrics.columnconfigure(i,weight=1,uniform="met")
        for i,(name,unit) in enumerate([("Speed","km/h"),("Cadence","rpm"),("Heart rate","bpm"),("Distance","km"),("Timer","hh:mm:ss"),("Avg speed","km/h"),("Avg cadence","rpm"),("Max speed","km/h"),("Avg heart rate","bpm")]):
            self.metric(metrics,name,unit,i//3,i%3,i<3)
        self.connections=self.label(p,"No sensors connected",10,SUB,wraplength=800,justify="left");self.connections.pack(anchor="w",pady=13)
        buttons=tk.Frame(p,bg=BG);buttons.pack(fill="x")
        self.record_btn=self.button(buttons,"Start workout",self.toggle_record,True);self.record_btn.pack(side="left",padx=(0,7))
        self.pause_btn=self.button(buttons,"Pause",self.pause_record);self.pause_btn.pack(side="left",padx=7)
        self.overlay_btn=self.button(buttons,"Show HUD",self.toggle_overlay);self.overlay_btn.pack(side="left",padx=7)
        self.button(buttons,"Game setup",lambda:self.show("Game")).pack(side="left",padx=7)
        self.button(buttons,"Emergency stop",self.emergency).pack(side="right")
        self.ride_hint=self.label(p,f"{self.c.toggle_key}: cycling    {self.c.overlay_hotkey}: HUD    {self.c.stop_key}: stop",10,SUB);self.ride_hint.pack(anchor="w",pady=(8,3))
        self.ride_route=self.label(p,"",9,SUB,wraplength=650,justify="left");self.ride_route.pack(anchor="w")
        self.ride_time=self.label(p,"",9,SUB);self.ride_time.pack(anchor="w")
    def build_devices(self,p):
        self.heading(p,"Devices","Spin both S314 sensors to wake them. Connect each device; its actual speed/cadence mode is detected from its measurements.")
        bar=tk.Frame(p,bg=BG);bar.pack(fill="x",pady=(0,8))
        self.scan_btn=self.button(bar,"Scan Bluetooth",self.worker.scan,True);self.scan_btn.pack(side="left",padx=(0,8))
        self.button(bar,"Connect",self.connect_selected).pack(side="left",padx=4)
        self.button(bar,"Disconnect / forget",self.disconnect_selected).pack(side="left",padx=4)
        self.button(bar,"Reconnect",self.reconnect_selected).pack(side="left",padx=4)
        group=tk.Frame(p,bg=BG);group.pack(fill="both",expand=True)
        columns=("name","role","live","state","battery")
        self.device_tree=ttk.Treeview(group,columns=columns,show="headings",height=5,selectmode="browse")
        for key,title,width in [("name","DEVICE / ID",225),("role","MODE / ROLE",150),("live","READING",110),("state","CONNECTION",140),("battery","BATTERY",70)]:
            self.device_tree.heading(key,text=title);self.device_tree.column(key,width=width,minwidth=55)
        scrollbar=ttk.Scrollbar(group,orient="vertical",command=self.device_tree.yview);self.device_tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right",fill="y");self.device_tree.pack(side="left",fill="both",expand=True)
        self.device_tree.bind("<<TreeviewSelect>>",self.device_selection)
        self.device_hint=self.label(p,"Select a device to assign its role. Identical names are distinguished by their unique Bluetooth IDs.",9,SUB,wraplength=760,justify="left")
        self.device_hint.pack(anchor="w",pady=(8,4))
        roles=tk.Frame(p,bg=BG);roles.pack(fill="x",pady=(0,7))
        self.role_buttons={}
        for role,key in [("Speed","speed_device"),("Cadence","cadence_device"),("Heart rate","hr_device")]:
            btn=self.button(roles,"Use as "+role.lower(),lambda r=role,k=key:self.assign_role(r,k));btn.pack(side="left",padx=(0,6));self.role_buttons[role]=btn
        self.button(roles,"Auto select",self.clear_role).pack(side="left")
        self.button(roles,"Next: game",lambda:self.show("Game"),True).pack(side="right")
        self.label(p,"vívoactive 6: Settings → Health & Wellness → Wrist Heart Rate → Broadcast Heart Rate.",9,SUB,wraplength=760,justify="left").pack(anchor="w",pady=(0,3))
        self.label(p,"The S314 sleeps after about a minute without motion. Wake it before scanning. ANT+-only sensors require a receiver.",9,SUB,wraplength=760,justify="left").pack(anchor="w",pady=(0,3))
        ttk.Checkbutton(p,text="Demo sensors (never sends game input)",variable=self.sim_enabled,command=self.switch_sim).pack(anchor="w",pady=4)
        self.sim_panel=tk.Frame(p,bg=BG)
        for name,var,lo,hi in [("Speed km/h",self.sim_speed,0,55),("Cadence rpm",self.sim_cadence,0,120),("Heart bpm",self.sim_hr,45,200)]:
            col=tk.Frame(self.sim_panel,bg=BG);col.pack(side="left",fill="x",expand=True,padx=5)
            vlabel=self.label(col,f"{name}: {var.get():.0f}",9,SUB);vlabel.pack(anchor="w")
            ttk.Scale(col,from_=lo,to=hi,variable=var,command=lambda _,l=vlabel,n=name,v=var:l.config(text=f"{n}: {v.get():.0f}")).pack(fill="x")
        self.sim_actions=tk.Frame(p,bg=BG)
        ttk.Checkbutton(self.sim_actions,text="Demo brake",variable=self.demo_brake).pack(side="left",padx=(0,8))
        self.button(self.sim_actions,"Toggle selected demo link",self.toggle_demo_link).pack(side="left",padx=4)

    def device_selection(self,_=None):
        selected=self.device_tree.selection()
        id=selected[0] if selected else ""
        d=(self.simhub if id.startswith("sim-") else self.hub).devices.get(id)
        for role,button in self.role_buttons.items():
            button.config(state="normal" if d and not id.startswith("sim-") and d.status=="Connected" and role in d.capabilities else "disabled")
        if id:
            self.device_hint.config(text=f"Selected: {(d.name if d else self.discovered.get(id,(id,''))[0])}  •  {id}")
        else:self.device_hint.config(text="Spin each sensor to identify its advertised measurement mode.")
    def assign_role(self,role,key):
        ids=self.device_tree.selection()
        if not ids:return
        d=self.hub.devices.get(ids[0])
        if not d or d.status!="Connected" or role not in d.capabilities:return
        if self.db.id:
            self.pending_notice="End the workout before changing sensor roles.";return
        self.emergency()
        self.c=replace(self.c,**{key:d.id});self.prefs.config=self.c;self.prefs.save()
        self.pending_notice=f"{role} assigned to {d.name} ({d.id})."
        self.refresh_devices()
    def clear_role(self):
        ids=self.device_tree.selection()
        if not ids or self.db.id:return
        id=ids[0];self.emergency()
        self.c=replace(self.c,**{k:"" for k in ("speed_device","cadence_device","hr_device") if getattr(self.c,k)==id})
        self.prefs.config=self.c;self.prefs.save();self.refresh_devices()
    def auto_roles(self):
        if self.db.id or self.controller.enabled or self.armed_until or self.sim_enabled.get():return
        vals={}
        for role,key in [("Speed","speed_device"),("Cadence","cadence_device"),("Heart rate","hr_device")]:
            if getattr(self.c,key):continue
            found=[d.id for d in self.hub.devices.values() if d.status=="Connected" and role in d.capabilities]
            if len(found)==1:vals[key]=found[0]
        if vals:
            self.c=replace(self.c,**vals);self.prefs.config=self.c;self.prefs.save()
    def toggle_demo_link(self):
        ids=self.device_tree.selection()
        if ids:self.sim.toggle_link(ids[0])
    def reconnect_selected(self):
        ids=self.device_tree.selection()
        if not ids or ids[0].startswith("sim-"):return
        id=ids[0]
        if id in self.prefs.devices:
            self.worker.connect(id,self.prefs.devices[id])
        else:self.connect_selected()
    def build_game(self,p):
        self.heading(p,"Game integration","Offline single-player • external keyboard input; no game files modified.")
        self.game_status=self.label(p,"No window selected",11,WARN,True,wraplength=780,justify="left");self.game_status.pack(anchor="w",pady=(0,10))
        row=tk.Frame(p,bg=BG);row.pack(fill="x")
        self.window_box=ttk.Combobox(row,state="readonly",width=65);self.window_box.pack(side="left",fill="x",expand=True,padx=(0,8));self.window_box.bind("<<ComboboxSelected>>",self.select_window)
        self.button(row,"Refresh windows",self.refresh_windows).pack(side="left")
        self.label(p,"Darner: F1 → Keyboard and mouse controls → Darner; Input mode: Auto. Restart if the runner requests it. TrueKeys can switch away from the controller.",10,SUB,wraplength=760,justify="left").pack(anchor="w",pady=8)
        self.mapping_label=self.label(p,"",10,GREEN,True,wraplength=760,justify="left");self.mapping_label.pack(anchor="w",pady=(0,6))
        self.mapping_label.config(text=self.mapping_text())
        ttk.Checkbutton(p,text="I verified the pedal binding and controller steering on an offline bicycle.",variable=self.confirmed,command=lambda:self.emergency()).pack(anchor="w",pady=5)
        ttk.Checkbutton(p,text="Test mode: visualize output only; never send keyboard events",variable=self.test_mode,command=self.on_test_change).pack(anchor="w",pady=5)
        ttk.Checkbutton(p,text="Allow non-XInput controller (no automatic brake detection)",variable=self.allow_unmonitored_brake,command=self.emergency).pack(anchor="w",pady=5)
        controls=tk.Frame(p,bg=BG);controls.pack(fill="x",pady=15)
        self.enable_btn=self.button(controls,"Enable cycling",self.enable,True);self.enable_btn.pack(side="left",padx=(0,8))
        self.button(controls,"Stop cycling",lambda:self.emergency("Stopped manually — enable cycling to resume")).pack(side="left",padx=8)
        self.button(controls,"Calibration guide",self.calibrate).pack(side="left",padx=8)
        self.cycling_state=self.label(p,"CYCLING DISABLED",14,WARN,True,wraplength=700,justify="left");self.cycling_state.pack(anchor="w",pady=(0,4))
        self.input_status=self.label(p,"PEDAL OUTPUT  •  0%",16,GREEN,True);self.input_status.pack(anchor="w",pady=(2,2))
        self.output_canvas=tk.Canvas(p,height=13,bg=PANEL2,highlightthickness=0);self.output_canvas.pack(fill="x",pady=4)
        self.output_reason=self.label(p,"Disabled — enable cycling to start",10,SUB,wraplength=700,justify="left",anchor="nw",height=2);self.output_reason.pack(fill="x",anchor="w",pady=(3,0))
        self.controller_status=self.label(p,"",10,SUB,wraplength=700,justify="left");self.controller_status.pack(anchor="w",pady=6)
        self.label(p,"Default GTA VI pad controls: RT/R2 = pedal, A/Cross = faster pedal, LT/L2 = brake. W is a candidate RT binding; check F1 for your actual keys. Optional A mapping must also be verified.",10,SUB,wraplength=760,justify="left").pack(anchor="w",pady=7)
        self.path_label=self.label(p,"Game directory: "+(self.c.game_dir or "Not configured (optional)"),9,SUB,wraplength=760,justify="left");self.path_label.pack(anchor="w",pady=5)
    def mapping_text(self):
        return f"Pedal: {self.c.pedal_key}  •  Faster pedal: {self.c.sprint_key or 'disabled'}  •  Brake: {self.c.brake}"
    def build_route(self,p):
        self.heading(p,"Virtual route","Experimental player-position telemetry · offline single-player only")
        row=tk.Frame(p,bg=BG);row.pack(fill="x",pady=(0,10))
        ttk.Checkbutton(row,text="Capture game position",variable=self.route_enabled,command=self.toggle_route).pack(side="left")
        self.route_status=self.label(p,"",10,SUB,wraplength=740,justify="left");self.route_status.pack(anchor="w",pady=(0,8))
        self.route_totals=self.label(p,"",13,GREEN,True);self.route_totals.pack(anchor="w",pady=(0,8))
        self.route_canvas=tk.Canvas(p,bg=PANEL,highlightthickness=0,height=300)
        self.route_canvas.pack(fill="both",expand=True)
        self.route_canvas.bind("<Configure>",lambda _:self.refresh_route())
        self.label(p,"Game X/Y only. Pause before leaving the bicycle. See README for SDK setup.",9,SUB,wraplength=650,justify="left",anchor="w").pack(fill="x",pady=10)
    def toggle_route(self):
        if self.route_enabled.get():
            if not self.telemetry.open():
                self.pending_notice="Cannot open local route receiver: "+self.telemetry.error
                self.route_enabled.set(False)
        else:self.telemetry.close()
        self.c=replace(self.c,route_capture=self.route_enabled.get());self.prefs.config=self.c
        try:self.prefs.save()
        except OSError as e:self.pending_notice=f"Route setting not saved: {e}"
        self.refresh_route()
    def route_status_text(self):
        if not self.route_enabled.get():return "Route capture off"
        if self.sim_enabled.get() or self.test_mode.get():return "Route capture unavailable in test mode"
        if self.telemetry.error:return "Receiver unavailable: "+self.telemetry.error
        if not self.target:return "Select your gameplay window in Game"
        if not self.confirmed.get():return "Confirm offline bicycle and pedal mapping in Game"
        if self.position is None:return "Waiting for live SDK position in focused game"
        return "Receiving player position · bicycle occupancy not detected"
    def refresh_route(self):
        if not hasattr(self,"route_canvas"):return
        self.route_status.config(text=self.route_status_text())
        s=self.db.summary()
        factor=.621371 if self.c.units=="mi" else 1
        def dist(v):return "—" if v is None else f"{v*factor/1000:.2f} {self.c.units}"
        self.route_totals.config(text=f"Virtual distance  {dist(s.get('virtual_distance'))}     Gain  {fmt(s.get('elevation_gain'))} m")
        draw_route(self.route_canvas,self.db.route_points())
    def build_history(self,p):
        self.heading(p,"Workout history","Sessions and timestamped measurements stay on this computer.")
        bar=tk.Frame(p,bg=BG);bar.pack(fill="x",pady=(0,10))
        self.button(bar,"Refresh",self.refresh_history).pack(side="left",padx=(0,8))
        self.button(bar,"View workout",self.open_history,True).pack(side="left",padx=4)
        self.button(bar,"Export CSV",self.export).pack(side="left",padx=4)
        self.button(bar,"Export for Strava",self.export_selected_fit).pack(side="left",padx=4)
        self.history_tree=ttk.Treeview(p,columns=("date","duration","distance","speed","type"),show="headings",height=12,selectmode="browse")
        for col,title,w in [("date","STARTED (LOCAL)",170),("duration","TIME",95),("distance","DISTANCE",100),("speed","AVG SPEED",100),("type","TYPE",95)]:
            self.history_tree.heading(col,text=title);self.history_tree.column(col,width=w)
        self.history_tree.pack(fill="both",expand=True);self.history_tree.bind("<<TreeviewSelect>>",self.history_detail);self.history_tree.bind("<Double-1>",lambda _:self.open_history())
        self.detail=self.label(p,"Select a session for statistics.",11,SUB,wraplength=760,justify="left");self.detail.pack(anchor="w",pady=13)
    def build_settings(self,p):
        self.heading(p,"Settings","Tune the sensor-to-input response. Changes take effect after saving.")
        holder=tk.Frame(p,bg=BG);holder.pack(fill="both",expand=True)
        canvas=tk.Canvas(holder,bg=BG,highlightthickness=0);scroll=ttk.Scrollbar(holder,orient="vertical",command=canvas.yview);canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y");canvas.pack(side="left",fill="both",expand=True)
        form=tk.Frame(canvas,bg=BG);win=canvas.create_window(0,0,anchor="nw",window=form)
        form.bind("<Configure>",lambda _:canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(win,width=e.width))
        self.setting_vars={}
        settings=[("wheel_mm","Wheel circumference (mm)",None),("units","Display units",["km","mi"]),
                  ("speed_multiplier","Speed multiplier",None),("target_full_kmh","Full input at speed (km/h)",None),
                  ("minimum_rpm","Minimum cadence (rpm)",None),("smoothing_seconds","Smoothing time (s)",None),
                  ("coast_seconds","Stop detection / coasting (s)",None),("stale_seconds","Sensor timeout (s)",None),
                  ("pedal_key","Pedal / RT keyboard key (verify)",list(KEYS)),("sprint_key","Faster pedal / A key (optional)",[""]+list(KEYS)),
                  ("sprint_kmh","Faster pedaling threshold (km/h)",None),("brake","Controller brake",["None","LT","RT","LB","RB","A","B","X","Y"]),
                  ("brake_deadzone","Brake trigger dead zone",None),("toggle_key","Cycling mode hotkey",None),
                  ("stop_key","Emergency stop hotkey",None),("overlay_opacity","Overlay opacity (0.25–1)",None),
                  ("overlay_clickthrough","HUD click-through (disable to move)",["False","True"]),("overlay_scale","HUD scale (0.75–2.5)",None),
                  ("overlay_position","HUD screen position",list(POSITIONS)),("overlay_hotkey","HUD visibility hotkey",None),
                  ("hr_max","Zone reference maximum HR (BPM)",None),("game_dir","Game directory (read-only check)",None)]
        for i,(key,label,options) in enumerate(settings):
            self.label(form,label,10,SUB).grid(row=i//2*2,column=i%2,sticky="w",padx=5,pady=(8,2))
            var=tk.StringVar(value=str(getattr(self.c,key)));self.setting_vars[key]=var
            widget=ttk.Combobox(form,textvariable=var,values=options,state="readonly") if options else ttk.Entry(form,textvariable=var)
            widget.grid(row=i//2*2+1,column=i%2,sticky="ew",padx=5,pady=(0,4))
        form.columnconfigure(0,weight=1);form.columnconfigure(1,weight=1)
        self.label(form,"Assign sensors on Devices. HUD: click-through off to drag or resize from bottom-right; set your own maximum HR for zone display (200 BPM is an example reference, not a measured value). Avoid conflicting runner hotkeys.",9,SUB,wraplength=680,justify="left").grid(row=(len(settings)+1)//2*2,column=0,columnspan=2,sticky="w",padx=5,pady=7)
        canvas.bind("<MouseWheel>",lambda e:canvas.yview_scroll(int(-e.delta/120),"units"))
        canvas.bind("<Button-4>",lambda e:canvas.yview_scroll(-1,"units"))
        canvas.bind("<Button-5>",lambda e:canvas.yview_scroll(1,"units"))
        buttons=tk.Frame(p,bg=BG);buttons.pack(fill="x",pady=10)
        self.button(buttons,"Save settings",self.save_settings,True).pack(side="left",padx=(0,8))
        self.profile_var=tk.StringVar();self.profile_box=ttk.Combobox(buttons,textvariable=self.profile_var,values=list(self.prefs.profiles),width=18);self.profile_box.pack(side="left",padx=5)
        self.button(buttons,"Save profile",self.save_profile).pack(side="left",padx=4)
        self.button(buttons,"Load profile",self.load_profile).pack(side="left",padx=4)
    def save_settings(self):
        vals={}
        try:
            for key,v in self.setting_vars.items():
                old=getattr(self.c,key);raw=v.get()
                if key in ("toggle_key","stop_key","overlay_hotkey"):raw=raw.upper().replace(" ","")
                vals[key]=raw=="True" if isinstance(old,bool) else int(raw) if isinstance(old,int) else float(raw) if isinstance(old,float) else raw
            candidate=replace(self.c,**vals).validate()
            if self.db.id and candidate.hr_max!=self.c.hr_max:
                messagebox.showwarning("Workout active","End the workout before changing the heart rate zone reference.");return False
            changed_control=any(getattr(candidate,f.name)!=getattr(self.c,f.name) for f in fields(Config)
                                if not f.name.startswith("overlay_") and f.name!="hr_max")
            if changed_control and self.db.id:
                messagebox.showwarning("Workout active","Stop the workout before changing sensor or cycling settings.");return False
            if changed_control:self.emergency();self.confirmed.set(False)
            self.c=candidate;self.prefs.config=self.c;self.prefs.save()
            self.key_state.clear()
            self.mapping_label.config(text=self.mapping_text())
            self.path_label.config(text="Game directory: "+(self.c.game_dir+"  •  "+("Found" if Path(self.c.game_dir).is_dir() else "Not found") if self.c.game_dir else "Not configured (optional)"))
            self.ride_hint.config(text=f"{self.c.toggle_key}: cycling    {self.c.overlay_hotkey}: HUD    {self.c.stop_key}: stop")
            self.pending_notice="Settings saved."
            if self.overlay:self.apply_overlay()
            return True
        except (ValueError,OSError) as e:messagebox.showerror("Invalid settings",str(e));return False
    def save_profile(self):
        name=self.profile_var.get().strip()
        if not name:messagebox.showinfo("Profile","Enter a profile name.");return
        if not self.save_settings():return
        self.prefs.profiles[name]=asdict(self.c);self.prefs.save();self.profile_box.config(values=list(self.prefs.profiles))
        self.pending_notice=f"Profile saved: {name}"
    def load_profile(self):
        name=self.profile_var.get()
        if name not in self.prefs.profiles:return
        c=self.prefs.parse(self.prefs.profiles[name])
        if self.db.id:return
        self.emergency();self.confirmed.set(False)
        self.c=replace(self.c,speed_device=c.speed_device,cadence_device=c.cadence_device,hr_device=c.hr_device,overlay_geometry=c.overlay_geometry)
        for key,var in self.setting_vars.items():var.set(str(getattr(c,key)))
        self.save_settings()
    def refresh_windows(self):
        self.emergency()
        def score(w):
            t=(w.title+" "+w.executable).lower()
            return 0 if any(k in t for k in ("gta vi","gtavi","grand theft auto","darner","tequila","americas","lmb")) else 1
        self.windows=sorted(self.bridge.windows(),key=score)
        self.window_box.config(values=[w.label() for w in self.windows])
        self.target=None;self.window_box.set("");self.confirmed.set(False)
        candidates=[(i,w) for i,w in enumerate(self.windows) if score(w)==0 and not any(x in w.title.lower() for x in ("launcher","settings","preload","menu"))]
        if len(candidates)==1:
            self.window_box.current(candidates[0][0]);self.target=candidates[0][1]
            self.game_status.config(text="Candidate: "+self.target.label())
        else:self.game_status.config(text="Select gameplay window" if self.windows else "No Windows gameplay window available")
        if self.overlay and self.c.overlay_position!="Custom":self.apply_overlay()
    def select_window(self,_=None):
        self.emergency()
        i=self.window_box.current()
        self.target=self.windows[i] if 0<=i<len(self.windows) else None
        self.confirmed.set(False)
        self.game_status.config(text=self.target.label() if self.target else "No window selected")
        if self.overlay and self.c.overlay_position!="Custom":self.apply_overlay()
    def connect_selected(self):
        selected=self.device_tree.selection()
        if not selected:return
        id=selected[0]
        if id.startswith("sim-"):return
        name=self.discovered.get(id,(self.prefs.devices.get(id,id),""))[0]
        self.prefs.devices[id]=name;self.prefs.save()
        self.worker.connect(id,name);self.hub.status(id,name,"Connecting");self.refresh_devices()
    def disconnect_selected(self):
        selected=self.device_tree.selection()
        if not selected:return
        id=selected[0]
        if id.startswith("sim-"):return
        self.emergency("Sensor manually disconnected — re-enable cycling");self.worker.disconnect(id);self.prefs.devices.pop(id,None)
        self.c=replace(self.c,**{k:"" for k in ("speed_device","cadence_device","hr_device") if getattr(self.c,k)==id})
        self.prefs.config=self.c;self.prefs.save()
        self.hub.status(id,"","Disconnected");self.refresh_devices()
    def refresh_devices(self):
        ids=(set(self.simhub.devices) if self.sim_enabled.get() else set(self.discovered)|set(self.prefs.devices)|set(self.hub.devices))
        existing=set(self.device_tree.get_children());now=time.monotonic()
        for id in existing-ids:self.device_tree.delete(id);self.device_rows.pop(id,None)
        for id in sorted(ids):
            demo=id.startswith("sim-")
            d=(self.simhub if demo else self.hub).devices.get(id)
            name,typ=self.discovered.get(id,(self.prefs.devices.get(id,id),""))
            roles=[];actual=[];measurements=[]
            if d:
                name=d.name;actual=sorted(d.capabilities)
                typ=self.capabilities.get(id,typ) or typ
                for role,key in [("Speed","speed_device"),("Cadence","cadence_device"),("Heart rate","hr_device")]:
                    if (not demo and getattr(self.c,key)==id) or (demo and role in d.capabilities):roles.append(role)
                if d.status=="Connected":
                    sp=d.wheel.value(now,self.c.stale_seconds,self.c.coast_seconds)
                    ca=d.crank.value(now,self.c.stale_seconds,self.c.coast_seconds)
                    if sp is not None:measurements.append(f"{sp*self.c.wheel_mm*.0036:.1f} km/h")
                    if ca is not None:measurements.append(f"{ca*60:.0f} rpm")
                    if d.hr is not None and now-d.hr_time<=self.c.stale_seconds:measurements.append(f"{d.hr} bpm")
            mode=", ".join(actual) if actual else typ or "Waiting for data"
            if roles:mode += " • assigned" if set(actual)==set(roles) else " • "+"/".join(roles)
            suffix=id if demo else id[-11:]
            vals=(f"{name} · {suffix}",mode,", ".join(measurements) or "—",d.status if d else "Discovered",f"{d.battery}%" if d and d.battery is not None else "—")
            if id in existing:
                if self.device_rows.get(id)!=vals:self.device_tree.item(id,values=vals)
            else:self.device_tree.insert("","end",iid=id,values=vals)
            self.device_rows[id]=vals
        self.device_selection()
    def switch_sim(self):
        if self.db.id:
            self.sim_enabled.set(not self.sim_enabled.get());messagebox.showinfo("Workout active","End the workout before changing sensor sources.");return
        self.emergency()
        if self.sim_enabled.get():
            self.sim.start();self.test_mode.set(True);self.pending_notice="Demo sensors active. No real game input will be sent."
            self.sim_panel.pack(fill="x",pady=3);self.sim_actions.pack(fill="x",pady=3)
        else:
            self.sim.stop();self.test_mode.set(False);self.demo_brake.set(False);self.confirmed.set(False);self.sim_panel.pack_forget();self.sim_actions.pack_forget()
        self.refresh_devices()
    def on_test_change(self):
        self.emergency()
        if self.sim_enabled.get():self.test_mode.set(True)
    def active_hub(self):return self.simhub if self.sim_enabled.get() else self.hub
    def read(self,now):
        c=replace(self.c,speed_device="",cadence_device="",hr_device="") if self.sim_enabled.get() else self.c
        return self.active_hub().reading(c,now)
    def send_input(self,down):
        if self.test_mode.get() or self.sim_enabled.get():self.demo_output=down;return
        self.guard.output(self.c.pedal_key,down)
    def send_sprint(self,down):
        if self.test_mode.get() or self.sim_enabled.get():return
        if self.c.sprint_key:self.guard.output(self.c.sprint_key,down)
    def emergency(self,reason="Disabled — enable cycling to start"):
        self.armed_until=0
        try:self.controller.stop(reason)
        finally:self.guard.disarm();self.demo_output=False
    def enable(self):
        if self.controller.enabled or self.armed_until:self.emergency("Stopped manually — enable cycling to resume");return
        if self.test_mode.get() or self.sim_enabled.get():
            self.controller.start();return
        if not self.bridge.supported or not self.target or not self.confirmed.get():
            self.controller.reason="No confirmed gameplay window — select the game and verify the pedal mapping."
            self.pending_notice=self.controller.reason;self.show("Game");return
        if not self.c.speed_device or not self.c.cadence_device:
            self.controller.reason="Speed or cadence role not assigned — connect both sensors in Devices."
            self.pending_notice=self.controller.reason;self.show("Devices");return
        pad,_=self.bridge.controller_status(self.c.brake,self.c.brake_deadzone)
        if self.c.brake!="None" and not pad and not self.allow_unmonitored_brake.get():
            self.controller.reason="No XInput controller detected — connect it or explicitly allow unmonitored braking."
            self.pending_notice=self.controller.reason;self.show("Game");return
        self.had_xinput=pad
        if self.bridge.focused(self.target):
            self.guard.arm(self.target,self.c.stop_key);self.controller.start()
        else:
            self.armed_until=time.monotonic()+12;self.pending_notice="Switch to the selected gameplay window within 12 seconds to arm cycling."
    def toggle_record(self):
        now=time.monotonic()
        if self.db.id:
            self.db.tick(self.read(now),now,self.c.wheel_mm,self.position);session=self.db.stop();self.refresh_history();self.open_summary(session)
        else:
            self.db.start(self.sim_enabled.get() or self.test_mode.get(),self.c.hr_max);self.db.tick(self.read(now),now,self.c.wheel_mm,self.position)
    def pause_record(self):
        if not self.db.id:return
        now=time.monotonic()
        if self.db.paused:
            self.db.resume();self.db.tick(self.read(now),now,self.c.wheel_mm,self.position)
        else:
            self.db.tick(self.read(now),now,self.c.wheel_mm,self.position);self.db.pause(now)
    def refresh_history(self):
        if not hasattr(self,"history_tree"):return
        for item in self.history_tree.get_children():self.history_tree.delete(item)
        for s in self.db.history():
            date=datetime.fromisoformat(s["started"]).astimezone().strftime("%Y-%m-%d %H:%M")
            self.history_tree.insert("","end",iid=s["id"],values=(date,duration(s["duration"]),f'{s["distance"]/1000:.2f} km',fmt(s["avg_speed"],1),"Active" if not s["ended"] else "Demo" if s["simulated"] else "Recovered" if s["recovered"] else "Virtual" if s["virtual_distance"] is not None else "Ride"))
    def history_detail(self,_=None):
        ids=self.history_tree.selection()
        if not ids:return
        s=self.db.summary(ids[0]);self.detail.config(text=f'Max speed: {fmt(s["max_speed"],1)} km/h  •  Avg cadence: {fmt(s["avg_cadence"])} rpm  •  HR avg / max / min: {fmt(s["avg_hr"])} / {fmt(s["max_hr"])} / {fmt(s["min_hr"])} bpm')
    def open_history(self):
        ids=self.history_tree.selection()
        if ids and ids[0]!=self.db.id:self.open_summary(ids[0])
    def export_selected_fit(self):
        ids=self.history_tree.selection()
        if ids:self.export_fit(ids[0])
    def export_fit(self,session):
        s=self.db.summary(session)
        if not s or not s["ended"]:
            messagebox.showinfo("Workout active","End the workout before exporting.");return
        if s["simulated"]:
            messagebox.showinfo("Demo workout","Demo data isn't a real workout. You can export CSV for testing.");return
        virtual=False
        if has_virtual_route(self.db.samples(session)):
            choice=messagebox.askyesnocancel("Export for Strava",
                "Include the experimental virtual route?\n\nYes: game-derived route, distance, speed and elevation. Not outdoor GPS. Strava may not classify ViceCycle as Virtual Ride; keep the upload private if it does not.\n\nNo: sensor-only indoor cycling FIT (no GPS).")
            if choice is None:return
            virtual=choice
        self.emergency()
        suffix="virtual" if virtual else "indoor"
        path=filedialog.asksaveasfilename(defaultextension=".fit",initialfile=f"ViceCycle-{s['started'][:10]}-{suffix}.fit",filetypes=[("FIT activity","*.fit")])
        if path:
            try:
                self.db.export_fit(session,path,virtual)
                self.pending_notice="FIT saved. Upload the file in Strava → Upload Activity."
                messagebox.showinfo("FIT saved","Upload the file manually at strava.com/upload/select. Do not upload as outdoor GPS.")
            except (OSError,ValueError,OverflowError,sqlite3.Error) as e:messagebox.showerror("Export failed",str(e))
    def open_summary(self,session):
        s=self.db.summary(session)
        if not s or not s["ended"]:return
        samples=self.db.samples(session)
        existing=getattr(self,"summary_window",None)
        if existing and existing.winfo_exists():existing.destroy()
        window=tk.Toplevel(self.root);self.summary_window=window;window.title("ViceCycle · Workout summary")
        window.geometry("1000x740");window.minsize(850,650);window.configure(bg=BG)
        container=tk.Frame(window,bg=BG,padx=18,pady=13);container.pack(fill="both",expand=True)
        date=datetime.fromisoformat(s["started"]).astimezone().strftime("%d %b %Y · %H:%M")
        top=tk.Frame(container,bg=BG);top.pack(fill="x")
        self.label(top,"Workout summary",22,TEXT,True).pack(side="left")
        self.button(top,"Export for Strava",lambda:self.export_fit(session),True).pack(side="right")
        kind="Demo" if s["simulated"] else "Recovered" if s["recovered"] else "Indoor cycling"
        self.label(container,date+"   ·   "+kind,10,SUB).pack(anchor="w",pady=(0,8))
        factor=.621371 if self.c.units=="mi" else 1;unit=self.c.units
        def dist(v):return "—" if v is None else f"{v*factor/1000:.2f} {unit}"
        def pair(a,b,factor=1,d=0):return f"{fmt(a*factor if a is not None else None,d)} / {fmt(b*factor if b is not None else None,d)}"
        metrics=tk.Frame(container,bg=BG);metrics.pack(fill="x")
        for col in range(4):metrics.columnconfigure(col,weight=1,uniform="sum")
        items=[("SENSOR DISTANCE",dist(s["distance"])),("ELAPSED",duration(s["elapsed_total"])),
               ("TIMER",duration(s["duration"])),("MOVING (SENSOR)",duration(s["moving_time"]) if s["moving_time"] is not None and s["speed_time"] else "—"),
               (f"SPEED AVG/MAX ({unit}/h)",pair(s["avg_speed"],s["max_speed"],factor,1)),
               ("CADENCE AVG/MAX (rpm)",pair(s["avg_cadence"],s["max_cadence"])),
               ("HEART AVG/MAX (bpm)",pair(s["avg_hr"],s["max_hr"])),
               ("VIRTUAL DISTANCE / GAIN",f"{dist(s['virtual_distance'])} / {fmt(s['elevation_gain'])} m")]
        for i,(title,value) in enumerate(items):
            cell=tk.Frame(metrics,bg=PANEL,padx=9,pady=7);cell.grid(row=i//4,column=i%4,sticky="nsew",padx=3,pady=3)
            self.label(cell,title,8,SUB,True).pack(anchor="w")
            self.label(cell,value,16,TEXT,True).pack(anchor="w")
        body=tk.Frame(container,bg=BG);body.pack(fill="both",expand=True,pady=(8,0))
        body.columnconfigure(0,weight=2,uniform="body");body.columnconfigure(1,weight=3,uniform="body")
        body.rowconfigure(0,weight=1)
        left=tk.Frame(body,bg=PANEL);left.grid(row=0,column=0,sticky="nsew",padx=(3,5))
        self.label(left,"Virtual route",13,TEXT,True).pack(anchor="w",padx=9,pady=(7,0))
        self.label(left,"Player path · not outdoor GPS",9,SUB).pack(anchor="w",padx=9)
        route=tk.Canvas(left,bg=PANEL,highlightthickness=0,height=230,width=280);route.pack(fill="both",expand=True,padx=6,pady=6)
        points=[(r["game_x"],r["game_y"],r["route_segment"]) for r in samples if r.get("game_x") is not None]
        route.bind("<Configure>",lambda _:draw_route(route,points))
        self.label(left,f"Player speed avg/max: {pair(s['avg_game_speed'],s['max_game_speed'],factor,1)} {unit}/h",9,SUB).pack(anchor="w",padx=9)
        self.label(left,"Virtual moving time: "+(duration(s["virtual_moving"]) if s["virtual_moving"] is not None else "—"),9,SUB).pack(anchor="w",padx=9)
        self.label(left,"Heart rate zones"+(f" · max HR {s['hr_max']}" if s["hr_max"] else ""),10,TEXT,True).pack(anchor="w",padx=9,pady=(7,0))
        zone=tk.Canvas(left,bg=PANEL,height=62,highlightthickness=0);zone.pack(fill="x",padx=5,pady=3)
        zone.bind("<Configure>",lambda _:draw_zones(zone,s["zones"]))
        graphs=tk.Frame(body,bg=BG);graphs.grid(row=0,column=1,sticky="nsew",padx=(0,3))
        for i,(title,key,color,units,fac) in enumerate([("Sensor speed · "+unit+"/h","speed_kmh",GREEN,unit+"/h",factor),("Cadence · RPM","cadence_rpm","#79c9ed","rpm",1),("Heart rate · BPM","heart_bpm","#ff9c91","bpm",1),("Virtual elevation · m","game_z","#c9b0ed","m",1)]):
            graphs.rowconfigure(i,weight=1,uniform="chart");graphs.columnconfigure(0,weight=1)
            panel=tk.Frame(graphs,bg=PANEL);panel.grid(row=i,column=0,sticky="nsew",pady=(0,4))
            self.label(panel,title,10,TEXT,True).pack(anchor="w",padx=8,pady=(3,0))
            canvas=tk.Canvas(panel,bg=PANEL,highlightthickness=0,height=60,width=260);canvas.pack(fill="both",expand=True)
            canvas.bind("<Configure>",lambda _,c=canvas,k=key,col=color,u=units,f=fac:draw_graph(c,samples,k,col,u,f))
        window.update_idletasks()
        return window
    def export(self):
        ids=self.history_tree.selection()
        if not ids:return
        self.emergency()
        path=filedialog.asksaveasfilename(defaultextension=".csv",initialfile="ViceCycle-ride.csv",filetypes=[("CSV","*.csv")])
        if path:
            try:self.db.export_csv(ids[0],path);self.pending_notice="Workout exported."
            except OSError as e:messagebox.showerror("Export failed",str(e))
    def overlay_failed(self,exc):
        # HUD failure is isolated from the independent cycling input guard.
        if self.overlay:
            try:self.overlay.destroy()
            except Exception:pass
        self.overlay=None;self.c.overlay_visible=False
        self.overlay_btn.config(text="Show HUD")
        self.pending_notice=f"HUD unavailable: {exc}. Cycling controls are unchanged."
    def overlay_changed(self,geometry,scale):
        self.c.overlay_geometry=geometry;self.c.overlay_scale=scale;self.c.overlay_position="Custom"
        self.setting_vars["overlay_scale"].set(str(scale))
        self.setting_vars["overlay_position"].set("Custom")
        # Persist on normal close or settings save, not during active input.
    def apply_overlay(self):
        if self.overlay:
            try:self.overlay.apply(self.c,self.target)
            except Exception as e:self.overlay_failed(e)
    def restore_overlay(self):
        if not self.closed and self.c.overlay_visible and not self.overlay:self.toggle_overlay()
    def toggle_overlay(self):
        try:
            if self.overlay:
                self.c.overlay_geometry=self.overlay.geometry()
                self.overlay.destroy();self.overlay=None
                self.c.overlay_visible=False;self.overlay_btn.config(text="Show HUD")
            else:
                self.overlay=create_hud(self.root,self.c,self.target,self.overlay_changed)
                self.c.overlay_visible=True;self.overlay_btn.config(text="Hide HUD")
                self.overlay.render(hud_data(self.read(time.monotonic()),self.db.summary(),self.c,
                                              bool(self.db.id),self.db.paused,self.sim_enabled.get()))
        except Exception as e:self.overlay_failed(e)
    def wizard(self):
        self.emergency()
        if getattr(self,"wizard_window",None) and self.wizard_window.winfo_exists():
            self.wizard_window.lift();return
        modal=tk.Toplevel(self.root);self.wizard_window=modal;modal.title("Welcome to ViceCycle");modal.configure(bg=BG);modal.geometry(f"560x400+{self.root.winfo_rootx()+max(0,(self.root.winfo_width()-560)//2)}+{self.root.winfo_rooty()+max(0,(self.root.winfo_height()-400)//2)}");modal.transient(self.root)
        page=tk.IntVar(value=0)
        title=self.label(modal,"",23,GREEN,True,wraplength=500,justify="left");title.pack(anchor="w",padx=22,pady=(22,10))
        copy=self.label(modal,"",12,TEXT,wraplength=510,justify="left");copy.pack(anchor="w",padx=22,pady=8)
        steps=[("Connect sensors","Set one S314 to speed and the other to cadence using Magene Utility. Spin both, scan and connect each. ViceCycle identifies them by distinct IDs and actual measurement flags. Garmin heart rate is optional."),
               ("Calibrate","Enter your real wheel circumference in Settings. For Darner, select its own Keyboard and mouse controls mode in F1, leave Input mode Auto, and restart if requested. Inspect the keyboard binding for RT and optionally A; verify them on a bicycle."),
               ("First ride","Use Demo sensors to verify input without hardware. Then switch it off, select the actual gameplay window, confirm bicycle mode, and enable cycling. Emergency stop: "+self.c.stop_key+". The real controller remains independent; simultaneous controller + keyboard acceptance depends on the runner.")]
        buttons=tk.Frame(modal,bg=BG);buttons.pack(side="bottom",fill="x",padx=22,pady=18)
        def render():
            i=page.get();title.config(text=steps[i][0]);copy.config(text=steps[i][1]);next_btn.config(text="Finish setup" if i==2 else "Next");back_btn.config(state="disabled" if i==0 else "normal")
        def next():
            if page.get()==2:
                self.prefs.initialized=True;self.prefs.save();modal.destroy();self.show("Devices");self.worker.scan()
            else:page.set(page.get()+1);render()
        def back():page.set(max(0,page.get()-1));render()
        back_btn=self.button(buttons,"Back",back);back_btn.pack(side="left")
        next_btn=self.button(buttons,"Next",next,True);next_btn.pack(side="right")
        render()
    def calibrate(self):
        self.emergency()
        modal=tk.Toplevel(self.root);modal.title("Calibration");modal.geometry("560x440");modal.configure(bg=BG)
        self.label(modal,"Calibration",23,GREEN,True).pack(anchor="w",padx=20,pady=(18,12))
        for line in ["1. Darner F1: choose Darner keyboard/mouse controls, Input mode Auto. Confirm which keyboard key sends RT (and A if faster pedaling is desired). Set the keys in ViceCycle.",
                     "2. Test sensors in Devices. Spin the wheel and crank independently; speed and cadence should update separately.",
                     "3. Select test mode, enable cycling and adjust the simulation sliders. Zero cadence and braking should release output.",
                     "4. Turn off test mode. In offline play, select your gameplay window, sit on a bicycle, and enable cycling. Adjust full-input speed and multiplier until the response feels natural.",
                     "This is open-loop input, not exact game speed. If the controller conflicts with keyboard input or ignores the pedal key, stop cycling."]:
            self.label(modal,line,11,TEXT,wraplength=516,justify="left").pack(anchor="w",padx=20,pady=5)
        self.button(modal,"Open settings",lambda:(modal.destroy(),self.show("Settings")),True).pack(anchor="e",padx=20,pady=10)
    def callback_error(self,typ,exc,tb):
        self.emergency(f"Application error: {exc} — cycling disabled")
        now=time.monotonic()
        if getattr(self,"last_error",("",0))[0]!=str(exc) or now-self.last_error[1]>15:
            self.last_error=(str(exc),now)
            try:
                with open(self.base/"errors.log","a",encoding="utf-8") as f:traceback.print_exception(typ,exc,tb,file=f)
            except OSError:pass
        self.pending_notice=f"Error: {exc}. Cycling disabled; see errors.log."
    def tick(self):
        if self.closed:return
        try:self._tick()
        except Exception as e:
            self.callback_error(type(e),e,e.__traceback__)
        finally:
            if not self.closed:self.root.after(50,self.tick)
    def _tick(self):
        now=time.monotonic();self.guard.pulse()
        self.sim.tick(now,self.sim_speed.get(),self.sim_cadence.get(),self.sim_hr.get(),self.c.wheel_mm)
        for i in range(500):
            try:event=self.events.get_nowait()
            except queue.Empty:break
            typ,*args=event
            if typ=="notice":self.pending_notice=args[0]
            elif typ=="availability":
                self.bluetooth_available=args[0]
                self.scan_btn.config(state="normal" if args[0] else "disabled")
            elif typ=="scan_state":self.scan_btn.config(text="Scanning…" if args[0] else "Scan Bluetooth",state="disabled" if args[0] else "normal")
            elif typ=="found":
                id,name,profile,rssi=args;self.discovered[id]=(name,profile)
            elif typ=="capabilities":self.capabilities[args[0]]=args[1]
            else:
                id=args[0];hub=self.simhub if id.startswith("sim-") else self.hub
                if hub is self.hub and id not in self.prefs.devices:continue
                if typ=="status":
                    _,name,state=args;hub.status(id,name,state)
                    # Only an explicit transport state change, not notification
                    # silence, disarms a required sensor. Include selected roles
                    # even while waiting for that sensor's first measurement.
                    if hub is self.active_hub() and state!="Connected" and (self.controller.enabled or self.armed_until):
                        selected=(self.c.speed_device,self.c.cadence_device) if hub is self.hub else ("sim-speed","sim-cadence")
                        required=selected+(getattr(self,"last_speed_source",""),getattr(self,"last_cadence_source",""))
                        if id in required:
                            roles=[label for label,device_id in zip(("Speed","Cadence"),selected) if device_id==id]
                            role=" / ".join(roles) or "Required"
                            self.emergency(f"{role} sensor disconnected ({state}) — re-enable cycling")
                            self.pending_notice=self.controller.reason
                elif typ=="data":
                    _,char,data,ts=args
                    d=hub.get(id)
                    if d.status=="Connected":d.receive(char,data,ts)
                elif typ=="battery":hub.get(id).battery=args[1]
        self.auto_roles()
        r=self.read(now);self.last_speed_source=r.speed_source;self.last_cadence_source=r.cadence_source
        testing=self.test_mode.get() or self.sim_enabled.get()
        focused=testing or self.bridge.focused(self.target)
        # An explicit test/stop hotkey is honored whether or not game has focus.
        for key,action in [(self.c.stop_key,lambda:self.emergency("Emergency stop — re-enable cycling")),(self.c.toggle_key,self.enable),(self.c.overlay_hotkey,self.toggle_overlay)]:
            held=self.bridge.key_pressed(key)
            if held and not self.key_state.get(key,False):
                if key in (self.c.stop_key,self.c.overlay_hotkey) or focused:action()
            self.key_state[key]=held
        if self.armed_until:
            if now>self.armed_until:self.emergency("Game window was not focused in time — re-enable cycling");self.pending_notice=self.controller.reason
            elif focused:
                self.armed_until=0;self.guard.arm(self.target,self.c.stop_key);self.controller.start()
        if self.controller.enabled and not testing and not self.guard.armed:
            self.controller.stop(self.guard.error or "Input guard disabled")
        # Input polling is needed only while the controller is active or the Game page is displayed.
        pad,brake=self.bridge.controller_status(self.c.brake,self.c.brake_deadzone) if self.controller.enabled or self.current=="Game" else (False,False)
        if self.sim_enabled.get():brake=self.demo_brake.get()
        if self.controller.enabled and not testing:
            if self.had_xinput and not pad:
                self.emergency("XInput controller disconnected — re-enable cycling");self.pending_notice=self.controller.reason
            self.had_xinput=pad
        self.controller.tick(r,self.c,now,focused,brake)
        if not self.controller.enabled and self.guard.armed:self.guard.disarm()
        # Read-only position is never used by CyclingController or InputGuard.
        self.position=None
        if self.route_enabled.get():
            pid=self.target.pid if self.target and not testing and focused and self.confirmed.get() else None
            self.position=self.telemetry.poll(pid,now)
        try:self.db.tick(r,now,self.c.wheel_mm,self.position)
        except (sqlite3.Error,OSError) as e:
            self.db.paused=True;self.emergency("Storage write failed — cycling disabled");self.pending_notice=f"Recording paused: storage write failed ({e}). Previously committed data is retained."
        if now-self.last_refresh<.2:return
        self.last_refresh=now
        stats=self.db.summary();factor=.621371 if self.c.units=="mi" else 1;unit="mi" if self.c.units=="mi" else "km"
        def scaled(v):return v*factor if v is not None else None
        def update(name,text,unit=None):
            self.values[name][0].config(text=text)
            if unit:self.values[name][1].config(text=unit)
        update("Speed",fmt(scaled(r.speed),1),unit+"/h");update("Cadence",fmt(r.cadence));update("Heart rate",fmt(r.hr))
        update("Distance",f'{stats.get("distance",0)*factor/1000:.2f}',unit);update("Timer",duration(stats.get("duration",0)))
        update("Avg speed",fmt(scaled(stats.get("avg_speed")),1),unit+"/h")
        update("Avg cadence",fmt(stats.get("avg_cadence")));update("Max speed",fmt(scaled(stats.get("max_speed")),1),unit+"/h")
        update("Avg heart rate",fmt(stats.get("avg_hr")))
        desc=[]
        for label,id,value in [("Speed",r.speed_source,r.speed),("Cadence",r.cadence_source,r.cadence),("HR","",r.hr)]:
            desc.append(f"{label}: "+("Live" if value is not None else "Waiting / stale"))
        self.connections.config(text="    •    ".join(desc))
        self.ride_time.config(text="Elapsed "+duration(stats.get("elapsed_total"))+"   ·   Moving "+(duration(stats.get("moving_time")) if stats.get("speed_time") else "—"))
        self.ride_route.config(text=self.route_status_text()+(f" · virtual {stats['virtual_distance']*factor/1000:.2f} {unit}" if stats.get("virtual_distance") is not None else ""))
        if self.current=="Route" and now-self.last_route_refresh>=1.5:
            self.last_route_refresh=now;self.refresh_route()
        self.update_cycling_status(testing,now)
        self.record_btn.config(text="End workout" if self.db.id else "Start workout")
        self.pause_btn.config(text="Resume" if self.db.paused else "Pause",state="normal" if self.db.id else "disabled")
        self.controller_status.config(text=f"Brake: {'ACTIVE' if brake else 'released'}  •  Focus: {'ready' if focused else 'not focused'}  •  "+("Test only" if testing else "XInput controller detected" if pad else "No XInput brake detection"))
        self.footer.config(text=self.pending_notice)
        if self.current=="Devices":self.refresh_devices()
        if self.overlay:
            try:self.overlay.render(hud_data(r,stats,self.c,bool(self.db.id),self.db.paused,self.sim_enabled.get()))
            except Exception as e:self.overlay_failed(e)
    def update_cycling_status(self,testing,now):
        c=self.controller
        if self.armed_until:
            state="ARMING — SWITCH TO GAME"
            reason=f"Waiting for selected game focus ({max(0,int(self.armed_until-now)+1)} s remaining)."
            button="Cancel arming"
        elif c.enabled:
            state="CYCLING ENABLED — ARMED"
            reason=c.reason
            if c.reason=="Pedaling" and not c.held:reason="Between pedal pulses — normal speed control"
            button="Disable cycling"
        else:
            state="CYCLING DISABLED"
            reason=c.reason
            button="Enable cycling"
        if testing:state+="  •  TEST ONLY"
        color=GREEN if c.enabled else WARN
        self.cycling_state.config(text=state,fg=color)
        self.enable_btn.config(text=button)
        self.mode_label.config(text=f"{state}  •  {reason}",fg=color,wraplength=700,justify="left")
        percent=f"{c.duty*100:.1f}%" if 0<c.duty<.01 else f"{c.duty*100:.0f}%"
        if 0<c.duty<.001:percent="<0.1%"
        key=("SIMULATED KEY" if testing else "KEY")+(" DOWN" if c.held else " UP")
        self.input_status.config(text=f'PEDAL OUTPUT  •  {percent}   {key}{"  •  SPRINT" if c.sprint_held else ""}')
        self.output_reason.config(text=reason,fg=GREEN if c.held else SUB)
        self.output_canvas.delete("all");self.output_canvas.create_rectangle(0,0,self.output_canvas.winfo_width()*c.duty,13,fill=GREEN,outline="")
    def close(self):
        if self.closed:return
        self.emergency();self.closed=True
        try:
            if self.overlay:
                try:self.c.overlay_geometry=self.overlay.geometry()
                except Exception:pass
                finally:
                    try:self.overlay.destroy()
                    except Exception:pass
                    self.overlay=None
            now=time.monotonic();self.db.tick(self.read(now),now,self.c.wheel_mm,None)
            self.prefs.save();self.db.close()
        finally:
            self.telemetry.close();self.guard.close();self.worker.close();self.root.destroy()

def main():
    root=tk.Tk();instance=WindowsInstance()
    if instance.already_running:
        root.withdraw();messagebox.showinfo("ViceCycle","ViceCycle is already running. Close the existing instance before launching another.")
        root.destroy();instance.close();return
    app=None
    try:
        app=ViceCycle(root);root.mainloop()
    finally:
        if app and not app.closed:app.close()
        instance.close()
if __name__=="__main__":main()
