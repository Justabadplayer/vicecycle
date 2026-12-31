"""Platform-independent Bluetooth parsing, sample validity and input control."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
import math, struct, time
from typing import Optional

CSC = "2a5b"
HR = "2a37"
BATTERY = "2a19"
POWER = "2a63"
FTMS_BIKE = "2ad2"

def uuid16(short: str) -> str:
    return f"0000{short}-0000-1000-8000-00805f9b34fb"

def parse_csc(data: bytes):
    if not data:
        raise ValueError("Empty CSC measurement")
    flags = data[0]
    if flags & 3 == 0:
        raise ValueError("CSC has no measurements")
    off = 1
    wheel = crank = None
    if flags & 1:
        if len(data) < off+6: raise ValueError("Truncated wheel data")
        wheel = struct.unpack_from("<IH", data, off); off += 6
    if flags & 2:
        if len(data) < off+4: raise ValueError("Truncated crank data")
        crank = struct.unpack_from("<HH", data, off)
    return wheel, crank

def parse_hr(data: bytes):
    if not data: raise ValueError("Empty heart rate measurement")
    if data[0] & 4 and not data[0] & 2:
        return None  # sensor contact supported, but no contact detected
    length = 2 if data[0] & 1 else 1
    if len(data) < 1+length: raise ValueError("Truncated heart rate measurement")
    value = int.from_bytes(data[1:1+length], "little")
    return value if 25 <= value <= 250 else None

@dataclass
class Config:
    wheel_mm: int = 2105
    speed_multiplier: float = 1.0
    target_full_kmh: float = 32.0
    minimum_rpm: float = 12.0
    smoothing_seconds: float = .45
    stale_seconds: float = 4.0
    coast_seconds: float = 2.0
    pedal_key: str = "W"
    sprint_key: str = ""  # optional, only after confirming the runner binding
    sprint_kmh: float = 25.0
    brake: str = "LT"
    brake_deadzone: float = .20
    toggle_key: str = "CTRL+ALT+F8"
    stop_key: str = "CTRL+ALT+F12"
    units: str = "km"
    overlay_opacity: float = .86
    overlay_geometry: str = "356x186+40+40"
    overlay_clickthrough: bool = True
    overlay_scale: float = 1.0
    overlay_position: str = "Custom"
    overlay_hotkey: str = "CTRL+ALT+F9"
    overlay_visible: bool = False
    hr_max: int = 200  # configurable zone reference, not a measured max HR
    route_capture: bool = False  # opt-in local position stream
    game_dir: str = ""
    window_hint: str = ""
    speed_device: str = ""
    cadence_device: str = ""
    hr_device: str = ""
    def validate(self):
        ranges = {"wheel_mm":(500,3500),"speed_multiplier":(.1,5),"target_full_kmh":(5,100),
                  "sprint_kmh":(5,100),"minimum_rpm":(1,100),"smoothing_seconds":(0,3),"stale_seconds":(2,15),
                  "coast_seconds":(.5,6),"brake_deadzone":(.05,.95),"overlay_opacity":(.25,1),"overlay_scale":(.75,2.5),"hr_max":(100,240)}
        for name,(low,high) in ranges.items():
            v = getattr(self,name)
            if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not low <= v <= high:
                raise ValueError(f"{name}: expected {low}–{high}")
        if self.units not in ("km","mi"): raise ValueError("Choose km or mi")
        if self.brake not in ("None","LT","RT","LB","RB","A","B","X","Y"): raise ValueError("Invalid brake")
        if self.pedal_key not in KEYS or (self.sprint_key and self.sprint_key not in KEYS):
            raise ValueError("Unsupported pedal or sprint key")
        if self.pedal_key == self.sprint_key: raise ValueError("Pedal and sprint keys must differ")
        hotkeys=(self.toggle_key,self.stop_key,self.overlay_hotkey)
        for hotkey in hotkeys: parse_hotkey(hotkey)
        if len({parse_hotkey(h)[-1] for h in hotkeys})!=len(hotkeys):
            raise ValueError("Cycling, emergency and overlay hotkeys must differ")
        # Avoid a hotkey triggered by one of our own synthetic keys.
        if any(k in parse_hotkey(h) for k in (self.pedal_key,self.sprint_key) if k for h in hotkeys):
            raise ValueError("Output keys cannot be part of a hotkey")
        for key in ("speed_device","cadence_device","hr_device","game_dir","window_hint","overlay_geometry"):
            if not isinstance(getattr(self,key),str): raise ValueError(f"{key} must be text")
        if not isinstance(self.overlay_clickthrough,bool) or not isinstance(self.overlay_visible,bool): raise ValueError("Invalid overlay setting")
        if not isinstance(self.route_capture,bool):raise ValueError("Invalid route capture setting")
        if self.overlay_position not in ("Custom","Top left","Top right","Bottom left","Bottom right"):raise ValueError("Invalid overlay position")
        return self

KEYS = {**{chr(i): i for i in range(65,91)}, **{str(i): 48+i for i in range(10)},
        **{f"F{i}":111+i for i in range(1,13)}, "SPACE":32, "UP":38, "DOWN":40,
        "LEFT":37, "RIGHT":39, "SHIFT":16, "CTRL":17, "ALT":18, "ENTER":13, "TAB":9}

def parse_hotkey(key: str):
    if not isinstance(key,str): raise ValueError("Invalid hotkey")
    keys=tuple(key.split("+"))
    if any(k not in KEYS for k in keys) or len(set(keys)) != len(keys) or len(keys)>3:
        raise ValueError("Invalid hotkey")
    if len(keys)>1 and (any(k not in ("CTRL","ALT","SHIFT") for k in keys[:-1]) or keys[-1] in ("CTRL","ALT","SHIFT")):
        raise ValueError("Use modifiers followed by one key")
    return keys

@dataclass
class RevolutionChannel:
    bits: int
    max_rate: float
    count: Optional[int] = None
    event: Optional[int] = None
    receipt: float = -math.inf
    motion: float = -math.inf
    baseline: float = -math.inf
    needs_motion_baseline: bool = False
    rate: Optional[float] = None
    total: float = 0.0  # accepted revolutions
    def ingest(self, count: int, event: int, now: float, max_gap: float = 12.0):
        if not math.isfinite(now) or now < self.receipt: return
        if self.count is None or now-self.receipt > max_gap:
            self.needs_motion_baseline = self.count is not None
            self.count, self.event, self.receipt = count, event, now
            self.rate = None
            self.motion = -math.inf; self.baseline = now
            return
        dc = (count-self.count) % (1<<self.bits)
        dt = (event-self.event) % 65536
        if dc == 0 and dt == 0:
            self.receipt = now
            return
        elapsed = dt/1024
        # If the prior event is too old, its 16-bit clock can have wrapped
        # more than once. Rebaseline rather than infer a false speed.
        if self.needs_motion_baseline or now-max(self.motion,self.baseline) > max_gap:
            self.count,self.event,self.receipt=count,event,now
            self.rate=None;self.baseline=now;self.motion=-math.inf;self.needs_motion_baseline=False
            return
        # Backward sensor resets yield huge unsigned deltas. Ignore spikes,
        # re-baseline, and make the current sample unusable until a new event.
        if dc == 0 or dt == 0 or dc/elapsed > self.max_rate or elapsed > max_gap:
            self.count, self.event, self.receipt = count,event,now
            self.rate = None; self.motion = -math.inf; self.baseline=now
            return
        self.count, self.event, self.receipt = count,event,now
        self.rate = dc/elapsed
        self.total += dc
        self.motion = now
    def value(self, now: float, stale: float, coast: float):
        if now-self.receipt > stale: return None
        if self.rate is None: return 0.0 if now-self.baseline >= coast else None
        # For slow cadences allow one recently measured revolution interval,
        # while bounding the wait using the configured coast timeout.
        # A duplicate notification after a silent period must not revive an
        # old moving rate. Never treat motion older than the freshness limit
        # as acceleration, even with a longer configured coast interval.
        stop_after = min(stale, max(coast, min(5, 1.3/self.rate))) if self.rate > 0 else min(stale,coast)
        return 0.0 if now-self.motion >= stop_after else self.rate

@dataclass
class Device:
    id: str
    name: str
    status: str = "Disconnected"
    battery: Optional[int] = None
    wheel: RevolutionChannel = field(default_factory=lambda: RevolutionChannel(32,16))
    crank: RevolutionChannel = field(default_factory=lambda: RevolutionChannel(16,4))
    hr: Optional[int] = None
    hr_time: float = -math.inf
    power: Optional[int] = None
    power_time: float = -math.inf
    capabilities: set = field(default_factory=set)
    epoch: int = 0
    def reset_data(self):
        self.epoch += 1
        self.capabilities.clear()
        self.wheel = RevolutionChannel(32,16)
        self.crank = RevolutionChannel(16,4)
        self.hr = self.power = None
        self.hr_time = self.power_time = -math.inf
    def receive(self, typ: str, payload: bytes, now: float):
        try:
            if typ == CSC:
                wheel, crank = parse_csc(payload)
                if wheel: self.wheel.ingest(*wheel,now); self.capabilities.add("Speed")
                if crank: self.crank.ingest(*crank,now); self.capabilities.add("Cadence")
            elif typ == HR:
                self.hr = parse_hr(payload); self.hr_time = now; self.capabilities.add("Heart rate")
            elif typ == POWER:
                if len(payload)<4: raise ValueError("Invalid power measurement")
                watts = struct.unpack_from("<h",payload,2)[0]
                self.power = watts if 0<=watts<=3000 else None
                self.power_time = now; self.capabilities.add("Power")
        except (ValueError,struct.error):
            return False
        return True

@dataclass(frozen=True)
class Reading:
    speed: Optional[float] = None
    cadence: Optional[float] = None
    hr: Optional[int] = None
    wheel_total: Optional[float] = None
    speed_source: str = ""
    cadence_source: str = ""
    speed_epoch: int = 0
    cadence_epoch: int = 0
    hr_source: str = ""
    speed_state: str = "unavailable"
    cadence_state: str = "unavailable"

class SensorHub:
    def __init__(self): self.devices: dict[str,Device] = {}
    def get(self, id, name=""):
        if id not in self.devices: self.devices[id] = Device(id,name or id)
        elif name: self.devices[id].name = name
        return self.devices[id]
    def status(self,id,name,status):
        d=self.get(id,name)
        if status != "Connected" or d.status != "Connected": d.reset_data()
        d.status=status
    def reading(self, c:Config, now:float) -> Reading:
        pool=[d for d in self.devices.values() if d.status=="Connected"]
        def choose(pref, supports):
            # Never switch roles just because another device's data is fresher.
            matches=[d for d in pool if (not pref or d.id==pref) and supports(d)]
            return matches[0] if len(matches)==1 else None
        sd=choose(c.speed_device,lambda d:d.wheel.count is not None)
        cd=choose(c.cadence_device,lambda d:d.crank.count is not None)
        hd=choose(c.hr_device,lambda d:"Heart rate" in d.capabilities)
        sp=sd.wheel.value(now,c.stale_seconds,c.coast_seconds) if sd else None
        ca=cd.crank.value(now,c.stale_seconds,c.coast_seconds) if cd else None
        hr=hd.hr if hd and now-hd.hr_time<=c.stale_seconds else None
        speed=sp*c.wheel_mm*.0036 if sp is not None else None
        if speed is not None and speed>110:speed=None
        total=sd.wheel.total if sd and now-sd.wheel.receipt<=c.stale_seconds and (sp is None or speed is not None) else None
        def channel_state(pref, device, attr, value):
            if device is None:
                if pref:
                    assigned=self.devices.get(pref)
                    if not assigned or assigned.status!="Connected":return "not connected"
                    return "waiting for first measurement"
                candidates=[d for d in pool if getattr(d,attr).count is not None]
                return "multiple devices — assign role" if len(candidates)>1 else "waiting for sensor"
            ch=getattr(device,attr)
            if now-ch.receipt>c.stale_seconds:return "stale — no recent notifications"
            if value is None:
                return "invalid speed" if attr=="wheel" and sp is not None else "waiting for valid revolution interval"
            return "stationary" if value==0 else "live"
        return Reading(speed,ca*60 if ca is not None else None,hr,total,sd.id if sd else "",cd.id if cd else "",
                       sd.epoch if sd else 0,cd.epoch if cd else 0,hd.id if hd else "",
                       channel_state(c.speed_device,sd,"wheel",speed),channel_state(c.cadence_device,cd,"crank",ca))

class CyclingController:
    """Open-loop pulse-width modulation. Only the pedal key is owned here."""
    def __init__(self, output, sprint_output=None):
        self.output=output
        self.sprint_output=sprint_output
        self.sprint_held=False
        self.sources=None
        self.credit=0.;self.on_until=0.
        self.enabled=False
        self.duty=0.
        self.last=None
        self.held=False
        self.reason="Disabled"
    def release(self):
        try:
            if self.sprint_held:
                try: self.sprint_output(False)
                finally: self.sprint_held=False
        finally:
            if self.held:
                try: self.output(False)
                finally: self.held=False
    def stop(self,reason="Disabled"):
        self.enabled=False; self.duty=0.; self.last=None; self.credit=0.;self.on_until=0.; self.reason=reason
        self.release()
    def start(self):
        self.stop(); self.sources=None; self.enabled=True; self.reason="Waiting for speed and cadence"
    def tick(self,r:Reading,c:Config,now:float, focused:bool, brake:bool=False):
        dt=.05 if self.last is None else min(.2,max(0,now-self.last)); self.last=now
        if not self.enabled: self.release(); return
        def idle(reason):
            self.duty=0;self.credit=0.;self.on_until=0.; self.reason=reason; self.release()
        if not focused: self.stop("Game lost focus — re-enable cycling"); return
        # A quiet BLE link is not a disconnected link. Source IDs and
        # connection epochs stay stable through silent periods; real link
        # changes must still latch the controller off, even without data.
        sources=(r.speed_source,r.speed_epoch,r.cadence_source,r.cadence_epoch)
        if self.sources is not None and sources!=self.sources:
            self.stop("Sensor source or connection changed — re-enable cycling");return
        disconnected=[label for label,state in (("Speed",r.speed_state),("Cadence",r.cadence_state)) if state=="not connected"]
        if disconnected:
            self.stop(" / ".join(disconnected)+" sensor not connected — re-enable cycling");return
        if brake: idle("Braking"); return
        if r.speed is None or r.cadence is None:
            waiting=[f"{label}: {state}" for label,value,state in
                     (("Speed",r.speed,r.speed_state),("Cadence",r.cadence,r.cadence_state)) if value is None]
            idle("Waiting for fresh sensor data — "+"; ".join(waiting));return
        self.sources=sources
        if not math.isfinite(r.speed) or not math.isfinite(r.cadence) or not 0<=r.speed<=110 or not 0<=r.cadence<=240:
            self.stop("Invalid measurement — re-enable cycling");return
        if r.cadence < c.minimum_rpm:
            idle(f"Coasting — cadence {r.cadence:.0f} RPM below {c.minimum_rpm:g} RPM minimum");return
        if r.speed<=0: idle("Coasting — wheel speed is zero"); return
        target=max(0.,min(1.,r.speed*c.speed_multiplier/c.target_full_kmh))
        blend=1 if c.smoothing_seconds==0 else 1-math.exp(-dt/c.smoothing_seconds)
        self.duty += (target-self.duty)*blend
        # Quantized pulse density: even very low duty eventually generates a
        # perceptible 100ms press instead of aliasing against the UI tick.
        # At high duty, avoid unnecessary key transitions.
        pulse=.10
        if self.duty>=.98:
            self.credit=0.;self.on_until=now+pulse;pressed=True
        else:
            self.credit=min(.2,self.credit+self.duty*dt)
            if now>=self.on_until and self.credit>=pulse:
                self.credit-=pulse;self.on_until=now+pulse
            pressed=now<self.on_until
        sprint=bool(pressed and c.sprint_key and self.sprint_output and r.speed*c.speed_multiplier>=c.sprint_kmh)
        try:
            if self.sprint_held and not sprint:
                self.sprint_output(False);self.sprint_held=False
            if pressed != self.held:
                self.output(pressed);self.held=pressed
            if sprint and not self.sprint_held:
                self.sprint_output(True);self.sprint_held=True
        except Exception:
            # Attempt both releases even if key-down failed before bookkeeping.
            if self.sprint_output:
                try:self.sprint_output(False)
                except Exception:pass
            try:self.output(False)
            except Exception:pass
            self.sprint_held=self.held=self.enabled=False;self.duty=0;self.reason="Input error — disabled"
            return
        self.reason="Pedaling"
