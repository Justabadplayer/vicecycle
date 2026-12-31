"""Local settings, profiles, workout persistence and CSV export."""
from __future__ import annotations
from dataclasses import asdict,fields
from pathlib import Path
import csv, json, os, sqlite3, time, uuid, tempfile
from datetime import datetime, timezone, timedelta
from .telemetry import RouteTracker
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
    """Journaled one-second samples and time-weighted aggregates.

    Existing databases are migrated in place. A crash ends an interrupted
    workout at its latest committed measurement/event, without inventing data.
    """
    SESSION_COLUMNS = {
        "elapsed_total": "REAL", "moving_time": "REAL", "max_cadence": "REAL",
        "hr_max": "INTEGER", "zone_seconds": "TEXT", "recovered": "INTEGER DEFAULT 0",
        "virtual_distance": "REAL", "elevation_gain": "REAL", "virtual_moving": "REAL",
        "game_speed_sum": "REAL", "game_speed_time": "REAL", "max_game_speed": "REAL",
    }
    SAMPLE_COLUMNS = {
        "wall_elapsed": "REAL", "moving_time": "REAL", "hr_zone": "INTEGER",
        "game_x": "REAL", "game_y": "REAL", "game_z": "REAL",
        "game_speed_kmh": "REAL", "virtual_distance_m": "REAL",
        "elevation_gain_m": "REAL", "route_segment": "INTEGER",
    }

    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS sessions(
          id TEXT PRIMARY KEY, started TEXT NOT NULL, ended TEXT, simulated INTEGER NOT NULL,
          duration REAL DEFAULT 0, distance REAL DEFAULT 0, speed_sum REAL DEFAULT 0,
          speed_time REAL DEFAULT 0, max_speed REAL, cadence_sum REAL DEFAULT 0,
          cadence_time REAL DEFAULT 0, hr_sum REAL DEFAULT 0, hr_time REAL DEFAULT 0, max_hr REAL, min_hr REAL);
        CREATE TABLE IF NOT EXISTS samples(
          id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
          timestamp TEXT NOT NULL, elapsed REAL NOT NULL, speed_kmh REAL, cadence_rpm REAL,
          heart_bpm INTEGER, distance_m REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS timer_events(
          id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
          timestamp TEXT NOT NULL, state TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS samples_session ON samples(session_id,id);
        CREATE INDEX IF NOT EXISTS events_session ON timer_events(session_id,id);
        """)
        for table, columns in (("sessions", self.SESSION_COLUMNS), ("samples", self.SAMPLE_COLUMNS)):
            existing={row["name"] for row in self.db.execute(f"PRAGMA table_info({table})")}
            for name, kind in columns.items():
                if name not in existing:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        self.db.execute("""UPDATE sessions SET recovered=1,
            ended=MAX(started,COALESCE((SELECT MAX(timestamp) FROM samples WHERE session_id=sessions.id),started),
                              COALESCE((SELECT MAX(timestamp) FROM timer_events WHERE session_id=sessions.id),started))
            WHERE ended IS NULL""")
        self.db.commit()
        self.id=None; self.paused=False
        self._reset()

    def _reset(self):
        self.last=self.last_flush=self.last_wheel=None;self.last_source=None
        self.origin=None; self.start_time=None; self.wall_elapsed=0.;self.latest_wall=0.
        self.duration=self.distance=self.moving=0.
        self.sums={k:0.0 for k in ("speed_sum","speed_time","cadence_sum","cadence_time","hr_sum","hr_time","game_speed_sum","game_speed_time")}
        self.max_speed=self.max_cadence=self.max_hr=self.min_hr=self.max_game_speed=None
        self.hr_max=200; self.zones=[0.0]*6
        self.latest=Reading();self.dirty=False;self.resume_pending=False
        self.route=RouteTracker();self.route_seen=False;self.latest_route=None

    def start(self,simulated=False,hr_max=200):
        if self.id:raise RuntimeError("Workout already active")
        self.id=uuid.uuid4().hex;self.paused=False;self._reset()
        self.hr_max=hr_max;self._is_simulated=bool(simulated)
        self.start_time=datetime.now(timezone.utc)
        started=self._timestamp()
        with self.db:
            self.db.execute("""INSERT INTO sessions(id,started,simulated,elapsed_total,moving_time,hr_max,zone_seconds)
                VALUES(?,?,?,?,?,?,?)""",(self.id,started,int(simulated),0,0,hr_max,json.dumps(self.zones)))
            self._event("start")

    def _timestamp(self, elapsed=None):
        return (self.start_time+timedelta(seconds=self.wall_elapsed if elapsed is None else elapsed)).isoformat(timespec="milliseconds")

    def _event(self,state,elapsed=None):
        self.db.execute("INSERT INTO timer_events(session_id,timestamp,state) VALUES(?,?,?)",
                        (self.id,self._timestamp(elapsed),state))

    def _clock(self,now):
        if self.origin is None:self.origin=now
        self.wall_elapsed=max(self.wall_elapsed,now-self.origin)

    def pause(self,now=None):
        if not self.id or self.paused:return
        if now is not None:self._clock(now)
        self._flush()
        with self.db:
            self._event("pause")
            self.db.execute("UPDATE sessions SET elapsed_total=? WHERE id=?",(self.wall_elapsed,self.id))
        self.paused=True;self.last=self.last_wheel=None;self.last_source=None
        self.route.gap();self.latest_route=None

    def resume(self):
        if not self.id or not self.paused:return
        self.paused=False;self.resume_pending=True
        self.last=self.last_wheel=None;self.last_source=None
        self.route.gap();self.latest_route=None

    def tick(self,r:Reading,now,wheel_mm,position=None):
        if not self.id:return
        self._clock(now)
        if self.paused:return
        source=(r.speed_source,r.speed_epoch)
        if self.last is None:
            self.last=now;self.last_flush=now;self.last_wheel=r.wheel_total;self.last_source=source
            if self.resume_pending:
                with self.db:
                    self._event("resume")
                    self.db.execute("UPDATE sessions SET elapsed_total=? WHERE id=?",(self.wall_elapsed,self.id))
                self.resume_pending=False
            if position is not None and not self.simulated:
                self.latest_route=self.route.update(position)
                self.route_seen=True
                self.latest=r;self.latest_wall=self.wall_elapsed;self.dirty=True
                self._flush()
            return
        dt=now-self.last
        if dt<=0:return
        self.last=now
        if dt>3:
            self._flush()
            with self.db:
                self._event("pause",self.wall_elapsed-dt);self._event("resume")
                self.db.execute("UPDATE sessions SET elapsed_total=? WHERE id=?",(self.wall_elapsed,self.id))
            self.last_wheel=r.wheel_total;self.last_source=source;self.last_flush=now
            self.route.gap();self.latest_route=None
            return
        self.duration+=dt
        if r.wheel_total is not None and self.last_wheel is not None and source==self.last_source:
            delta=(r.wheel_total-self.last_wheel)*wheel_mm/1000
            # The protocol layer independently rejects impossible revolution rates.
            if 0<=delta<=400:self.distance+=delta
        self.last_wheel=r.wheel_total;self.last_source=source
        self.latest=r;self.latest_wall=self.wall_elapsed
        if r.speed is not None and r.speed>=1:self.moving+=dt
        for key,value in (("speed",r.speed),("cadence",r.cadence),("hr",r.hr)):
            if value is not None:
                self.sums[key+"_sum"]+=value*dt;self.sums[key+"_time"]+=dt
        if r.speed is not None:self.max_speed=r.speed if self.max_speed is None else max(self.max_speed,r.speed)
        if r.cadence is not None:self.max_cadence=r.cadence if self.max_cadence is None else max(self.max_cadence,r.cadence)
        if r.hr is not None:
            self.max_hr=r.hr if self.max_hr is None else max(self.max_hr,r.hr)
            self.min_hr=r.hr if self.min_hr is None else min(self.min_hr,r.hr)
            self.zones[self.zone(r.hr)]+=dt
        self.latest_route=self.route.update(position if not self.simulated else None)
        if self.latest_route:
            self.route_seen=True
            if self.latest_route.speed is not None:
                value=self.latest_route.speed
                self.sums["game_speed_sum"]=self.route.distance*3.6;self.sums["game_speed_time"]=self.route.measured_time
                self.max_game_speed=value if self.max_game_speed is None else max(self.max_game_speed,value)
        self.dirty=True
        if now-self.last_flush>=1.0:
            self._flush();self.last_flush=now

    @property
    def simulated(self):
        return self._is_simulated

    def zone(self,hr):
        if hr is None:return None
        return sum(hr>=self.hr_max*threshold/100 for threshold in (50,60,70,80,90))

    def _values(self):
        return dict(self.sums,duration=self.duration,distance=self.distance,
                    elapsed_total=self.wall_elapsed,moving_time=self.moving,
                    max_speed=self.max_speed,max_cadence=self.max_cadence,max_hr=self.max_hr,min_hr=self.min_hr,
                    zone_seconds=json.dumps(self.zones), hr_max=self.hr_max,
                    virtual_distance=self.route.distance if self.route_seen else None,
                    elevation_gain=self.route.ascent if self.route_seen else None,
                    virtual_moving=min(self.duration,self.route.moving) if self.route_seen else None,
                    max_game_speed=self.max_game_speed)

    def _flush(self):
        if not self.id or not self.dirty:return
        values=self._values()
        r=self.latest;p=self.latest_route
        with self.db:
            self.db.execute("UPDATE sessions SET "+",".join(k+"=?" for k in values)+" WHERE id=?",(*values.values(),self.id))
            self.db.execute("""INSERT INTO samples(session_id,timestamp,elapsed,speed_kmh,cadence_rpm,heart_bpm,distance_m,
                wall_elapsed,moving_time,hr_zone,game_x,game_y,game_z,game_speed_kmh,virtual_distance_m,elevation_gain_m,route_segment)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (self.id,self._timestamp(self.latest_wall),self.duration,r.speed,r.cadence,r.hr,self.distance,
                 self.latest_wall,self.moving,self.zone(r.hr),p.x if p else None,p.y if p else None,p.z if p else None,
                 p.speed if p else None,self.route.distance if self.route_seen else None,
                 self.route.ascent if self.route_seen else None,p.segment if p else None))
        self.dirty=False

    def stop(self):
        if self.id:
            self._flush()
            session=self.id
            with self.db:
                self._event("stop")
                self.db.execute("UPDATE sessions SET ended=?,elapsed_total=? WHERE id=?",(self._timestamp(),self.wall_elapsed,session))
            self.id=None;self.paused=False
            return session
        return None

    def summary(self,id=None):
        id=id or self.id
        row=self.db.execute("SELECT * FROM sessions WHERE id=?",(id,)).fetchone()
        if not row:return {}
        d=dict(row)
        if id==self.id:d.update(self._values())
        if d["elapsed_total"] is None:d["elapsed_total"]=d["duration"] # old recording
        d["zones"]=json.loads(d["zone_seconds"]) if d["zone_seconds"] else None
        for name in ("speed","cadence","hr","game_speed"):
            d["avg_"+name]=d[name+"_sum"]/d[name+"_time"] if d[name+"_time"] else None
        return d

    def history(self):
        return [self.summary(row[0]) for row in self.db.execute("SELECT id FROM sessions ORDER BY started DESC")]

    def samples(self,id):
        if id==self.id:self._flush()
        return [dict(row) for row in self.db.execute("SELECT * FROM samples WHERE session_id=? ORDER BY id",(id,))]

    def route_points(self,id=None):
        id=id or self.id
        rows=self.db.execute("""SELECT game_x,game_y,route_segment FROM samples
            WHERE session_id=? AND game_x IS NOT NULL ORDER BY id""",(id,))
        return [tuple(row) for row in rows]

    def timer_events(self,id):
        return [dict(row) for row in self.db.execute("SELECT timestamp,state FROM timer_events WHERE session_id=? ORDER BY id",(id,))]

    def export_csv(self,id,path):
        summary=self.summary(id)
        if not summary:raise ValueError("Workout not found")
        columns=["timestamp","elapsed","speed_kmh","cadence_rpm","heart_bpm","distance_m",*self.SAMPLE_COLUMNS]
        names=["timestamp_utc","elapsed_seconds",*columns[2:]]
        with open(path,"w",newline="",encoding="utf-8") as f:
            w=csv.writer(f);w.writerow([*names,"simulated"])
            for row in self.samples(id):w.writerow([*(row[k] for k in columns),summary["simulated"]])

    def export_fit(self,id,path,virtual=False):
        from .fit_export import write_fit
        if id==self.id:raise ValueError("End the workout before exporting FIT.")
        summary=self.summary(id)
        if not summary:raise ValueError("Workout not found")
        write_fit(path,summary,self.samples(id),self.timer_events(id),virtual)

    def close(self):
        self.stop();self.db.close()
