"""Local settings, profiles, workout persistence and CSV export."""
from __future__ import annotations
from dataclasses import asdict,fields
from pathlib import Path
import csv, json, os, sqlite3, time, uuid, tempfile
from datetime import datetime, timezone
from .core import Config, Reading, parse_hotkey

def data_dir():
    base=Path(os.environ.get("LOCALAPPDATA",Path.home()/".local/share"))
    p=base/"ViceCycle"; p.mkdir(parents=True,exist_ok=True); return p

def load_json(path,default):
    try:return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError):return default

def atomic_json(path,value):
    fd,tmp=tempfile.mkstemp(prefix="settings-",suffix=".tmp",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(value,f,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

class Preferences:
    def __init__(self,base):
        self.path=base/"settings.json"
        self.saved=load_json(self.path,{})
        if not isinstance(self.saved,dict):self.saved={}
        self.devices=self.saved.get("devices",{})
        if not isinstance(self.devices,dict):self.devices={}
        self.devices={k:v for k,v in self.devices.items() if isinstance(k,str) and isinstance(v,str)}
        self.profiles=self.saved.get("profiles",{})
        if not isinstance(self.profiles,dict):self.profiles={}
        self.initialized=bool(self.saved.get("initialized",False))
        self.config=self.parse(self.saved.get("config",{}))
    @staticmethod
    def parse(d):
        try:
            vals={k:v for k,v in d.items() if k in {f.name for f in fields(Config)}}
            # Upgrading old settings must not reset a working pedal mapping
            # merely because the newly introduced default HUD chord overlaps.
            if "overlay_hotkey" not in vals:
                defaults=Config()
                used={parse_hotkey(vals.get(k,getattr(defaults,k)))[-1] for k in ("toggle_key","stop_key")}
                used.update(vals.get(k,getattr(defaults,k)) for k in ("pedal_key","sprint_key"))
                vals["overlay_hotkey"]=next("CTRL+ALT+"+k for k in ("F9","F10","F11","F7","F6","F5") if k not in used)
            return Config(**vals).validate()
        except (AttributeError,TypeError,ValueError,StopIteration):return Config()
    def save(self):
        atomic_json(self.path,dict(config=asdict(self.config),devices=self.devices,
                                  profiles=self.profiles,initialized=self.initialized))

def iso_now():return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

class Workouts:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS sessions(
          id TEXT PRIMARY KEY, started TEXT NOT NULL, ended TEXT, simulated INTEGER NOT NULL,
          duration REAL DEFAULT 0, distance REAL DEFAULT 0, speed_sum REAL DEFAULT 0,
          speed_time REAL DEFAULT 0, max_speed REAL, cadence_sum REAL DEFAULT 0,
          cadence_time REAL DEFAULT 0, hr_sum REAL DEFAULT 0, hr_time REAL DEFAULT 0, max_hr REAL, min_hr REAL);
        CREATE TABLE IF NOT EXISTS samples(
          id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
          timestamp TEXT NOT NULL, elapsed REAL NOT NULL, speed_kmh REAL, cadence_rpm REAL,
          heart_bpm INTEGER, distance_m REAL NOT NULL);
        """)
        self.db.execute("CREATE INDEX IF NOT EXISTS samples_session ON samples(session_id,id)")
        self.db.execute("UPDATE sessions SET ended=COALESCE(ended,(SELECT MAX(timestamp) FROM samples WHERE session_id=sessions.id),started) WHERE ended IS NULL")
        self.db.commit()
        self.id=None; self.paused=False
        self._reset()
    def _reset(self):
        self.last=self.last_flush=self.last_wheel=None;self.last_source=None
        self.duration=self.distance=0.
        self.sums={k:0.0 for k in ("speed_sum","speed_time","cadence_sum","cadence_time","hr_sum","hr_time")}
        self.max_speed=self.max_hr=self.min_hr=None
        self.latest=Reading();self.dirty=False
    def start(self,simulated=False):
        if self.id:raise RuntimeError("Workout already active")
        self.id=uuid.uuid4().hex;self.paused=False;self._reset()
        self.db.execute("INSERT INTO sessions(id,started,simulated) VALUES(?,?,?)",(self.id,iso_now(),int(simulated)));self.db.commit()
    def pause(self):
        self._flush();self.paused=True;self.last=self.last_wheel=None;self.last_source=None
    def resume(self):
        self.paused=False;self.last=self.last_wheel=None;self.last_source=None
    def tick(self,r:Reading,now,wheel_mm):
        if not self.id or self.paused:return
        source=(r.speed_source,r.speed_epoch)
        if self.last is None:
            self.last=now;self.last_flush=now;self.last_wheel=r.wheel_total;self.last_source=source
            return
        dt=now-self.last
        if dt<=0:return
        self.last=now
        # An app sleep/stall has no measured samples in the gap.
        if dt>3:
            self.last_wheel=r.wheel_total;self.last_source=source
            return
        self.duration+=dt
        if r.wheel_total is not None and self.last_wheel is not None and source==self.last_source:
            delta=(r.wheel_total-self.last_wheel)*wheel_mm/1000
            # The protocol layer independently rejects impossible revolution rates.
            if 0<=delta<=400:self.distance+=delta
        self.last_wheel=r.wheel_total;self.last_source=source
        self.latest=r
        for key,value in (("speed",r.speed),("cadence",r.cadence),("hr",r.hr)):
            if value is not None:
                self.sums[key+"_sum"]+=value*dt;self.sums[key+"_time"]+=dt
        if r.speed is not None:self.max_speed=r.speed if self.max_speed is None else max(self.max_speed,r.speed)
        if r.hr is not None:
            self.max_hr=r.hr if self.max_hr is None else max(self.max_hr,r.hr)
            self.min_hr=r.hr if self.min_hr is None else min(self.min_hr,r.hr)
        self.dirty=True
        if now-self.last_flush>=1.0:
            self._flush();self.last_flush=now
    def _flush(self):
        if not self.id or not self.dirty:return
        self.db.execute("""UPDATE sessions SET duration=?,distance=?,speed_sum=?,speed_time=?,max_speed=?,
          cadence_sum=?,cadence_time=?,hr_sum=?,hr_time=?,max_hr=?,min_hr=? WHERE id=?""",
          (self.duration,self.distance,self.sums["speed_sum"],self.sums["speed_time"],self.max_speed,
           self.sums["cadence_sum"],self.sums["cadence_time"],self.sums["hr_sum"],self.sums["hr_time"],
           self.max_hr,self.min_hr,self.id))
        r=self.latest
        self.db.execute("INSERT INTO samples(session_id,timestamp,elapsed,speed_kmh,cadence_rpm,heart_bpm,distance_m) VALUES(?,?,?,?,?,?,?)",
                         (self.id,iso_now(),self.duration,r.speed,r.cadence,r.hr,self.distance));self.db.commit()
        self.dirty=False
    def stop(self):
        if self.id:
            self._flush()
            self.db.execute("UPDATE sessions SET ended=? WHERE id=?",(iso_now(),self.id));self.db.commit()
            self.id=None;self.paused=False
    def summary(self,id=None):
        id=id or self.id
        row=self.db.execute("SELECT * FROM sessions WHERE id=?",(id,)).fetchone()
        if not row:return {}
        d=dict(row)
        if id==self.id:
            d.update(self.sums)
            d.update(duration=self.duration,distance=self.distance,max_speed=self.max_speed,max_hr=self.max_hr,min_hr=self.min_hr)
        for name in ("speed","cadence","hr"):d["avg_"+name]=d[name+"_sum"]/d[name+"_time"] if d[name+"_time"] else None
        return d
    def history(self):
        return [self.summary(row[0]) for row in self.db.execute("SELECT id FROM sessions ORDER BY started DESC")]
    def export_csv(self,id,path):
        if id==self.id:self._flush()
        summary=self.summary(id)
        if not summary:raise ValueError("Workout not found")
        samples=self.db.execute("SELECT timestamp,elapsed,speed_kmh,cadence_rpm,heart_bpm,distance_m FROM samples WHERE session_id=? ORDER BY id",(id,))
        with open(path,"w",newline="",encoding="utf-8") as f:
            w=csv.writer(f);w.writerow(["timestamp_utc","elapsed_seconds","speed_kmh","cadence_rpm","heart_bpm","distance_m","simulated"])
            for row in samples:w.writerow([*row,summary["simulated"]])
    def close(self):
        self.stop();self.db.close()
