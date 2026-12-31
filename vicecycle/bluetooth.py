"""BLE worker owns a single asyncio loop; all UI state flows through a queue."""
from __future__ import annotations
import asyncio, threading, queue, time
from .core import CSC, HR, POWER, BATTERY, FTMS_BIKE, uuid16

SERVICES = {uuid16("1816"):"Cycling speed/cadence",uuid16("180d"):"Heart rate",
            uuid16("1818"):"Cycling power",uuid16("1826"):"Fitness machine"}

class BluetoothWorker:
    def __init__(self, events:queue.Queue, saved:dict):
        self.events=events
        self.saved=dict(saved)
        self.ready=threading.Event()
        self.loop=None
        self.wanted=set(saved)
        self.tasks={}
        self.found={}
        self.scan_lock=None
        self.scan_requested=False
        self.available=False
        self.closing=False
        self.thread=threading.Thread(target=self._main,daemon=True)
        self.thread.start()
    def emit(self,*args): self.events.put(args)
    def _main(self):
        async def run():
            self.loop=asyncio.get_running_loop()
            self.scan_lock=asyncio.Lock()
            try:
                from bleak import BleakClient, BleakScanner
                self.Client,self.Scanner=BleakClient,BleakScanner
                self.available=True;self.emit("availability",True)
            except Exception as e:
                self.emit("availability",False)
                self.emit("notice",f"Bluetooth unavailable: {e}. Simulation still works.")
                return
            finally:self.ready.set()
            self.emit("notice","Bluetooth ready. Spin your sensors to wake them, then scan.")
            for id in list(self.wanted): self._ensure(id)
            while not self.closing: await asyncio.sleep(.2)
            for t in self.tasks.values(): t.cancel()
            await asyncio.gather(*list(self.tasks.values()),return_exceptions=True)
        try: asyncio.run(run())
        except Exception as e:
            self.available=False
            self.emit("availability",False)
            self.emit("notice",f"Bluetooth worker stopped: {e}")
            for id in self.wanted:self.emit("status",id,self.saved.get(id,id),"Disconnected")
    def submit(self, coro):
        if self.loop and self.loop.is_running() and not self.closing and self.available:
            asyncio.run_coroutine_threadsafe(coro,self.loop)
        else:
            coro.close(); self.emit("notice","Bluetooth worker unavailable. Check Bluetooth runtime and adapter.")
    def scan(self): self.submit(self._scan())
    async def _scan(self):
        if not hasattr(self,"Scanner"): return
        if self.scan_requested:return
        self.scan_requested=True
        self.emit("scan_state",True)
        try:
            async with self.scan_lock:
                self.emit("notice","Scanning for nearby BLE peripherals…")
                results=await self.Scanner.discover(timeout=6,return_adv=True)
                for id,(device,adv) in results.items():
                    name=adv.local_name or device.name or "Unnamed BLE device"
                    service=[SERVICES[s.lower()] for s in adv.service_uuids if s.lower() in SERVICES]
                    self.found[id]=device
                    self.emit("found",id,name,", ".join(service) or "Services not advertised",adv.rssi)
                self.emit("notice",f"Scan complete • {len(results)} peripheral(s). Select a cycling or heart-rate sensor.")
        except Exception as e:self.emit("notice",f"Scan failed: {e}. Check Windows Bluetooth and wake your sensors.")
        finally:self.scan_requested=False;self.emit("scan_state",False)
    def connect(self,id,name): self.submit(self._connect(id,name))
    async def _connect(self,id,name):
        self.saved[id]=name; self.wanted.add(id); self._ensure(id)
    def _ensure(self,id):
        if id not in self.tasks or self.tasks[id].done():
            self.tasks[id]=asyncio.create_task(self._keep_connected(id))
    def disconnect(self,id): self.submit(self._disconnect(id))
    async def _disconnect(self,id):
        self.wanted.discard(id)
        task=self.tasks.get(id)
        if task:
            task.cancel(); await asyncio.gather(task,return_exceptions=True)
        self.emit("status",id,self.saved.get(id,id),"Disconnected")
    async def _keep_connected(self,id):
        name=self.saved.get(id,id)
        delay=2
        while id in self.wanted and not self.closing:
            self.emit("status",id,name,"Connecting")
            connection=None
            try:
                device=self.found.get(id)
                if device is None:
                    async with self.scan_lock:
                        device=await self.Scanner.find_device_by_address(id,timeout=8)
                    if device is None: raise RuntimeError("Not found; wake sensor")
                    self.found[id]=device
                lost=asyncio.Event()
                loop=asyncio.get_running_loop()
                connection={"active": True, "ready": False, "buffer": []}
                def on_lost(_, state=connection, event=lost):
                    # Backends may invoke callbacks on a different thread.
                    def mark_lost():
                        if state["active"]:
                            state["active"]=False;event.set()
                            self.emit("status",id,name,"Disconnected")
                    loop.call_soon_threadsafe(mark_lost)
                async with self.Client(device,disconnected_callback=on_lost,timeout=12) as client:
                    names=[]
                    # A connected-but-unsupported device is never advertised as usable.
                    for short,label in [(CSC,"Speed/cadence"),(HR,"Heart rate"),(POWER,"Power")]:
                        if client.services.get_characteristic(uuid16(short)): names.append((short,label))
                    if not names:
                        msg="FTMS-only (not supported in this release)" if client.services.get_characteristic(uuid16(FTMS_BIKE)) else "No supported sensor services"
                        connection["active"]=False
                        self.emit("status",id,name,msg); self.wanted.discard(id); return
                    for short,label in names:
                        def receive(sender,data,typ=short,state=connection):
                            packet=("data",id,typ,bytes(data),time.monotonic())
                            def deliver():
                                if not state["active"]:return
                                if state["ready"]:self.emit(*packet)
                                elif len(state["buffer"])<32:state["buffer"].append(packet)
                            loop.call_soon_threadsafe(deliver)
                        await client.start_notify(uuid16(short),receive)
                    if not client.is_connected or lost.is_set():raise RuntimeError("Sensor disconnected during subscription")
                    connection["ready"]=True
                    self.emit("status",id,name,"Connected")
                    self.emit("capabilities",id,", ".join(n[1] for n in names))
                    for packet in connection["buffer"]:self.emit(*packet)
                    connection["buffer"].clear()
                    delay=2
                    while not lost.is_set():
                        if not client.is_connected: break
                        try:
                            battery=await asyncio.wait_for(client.read_gatt_char(uuid16(BATTERY)),timeout=4)
                            if battery and battery[0]<=100: self.emit("battery",id,int(battery[0]))
                        except Exception: pass
                        try: await asyncio.wait_for(lost.wait(),timeout=45)
                        except asyncio.TimeoutError: pass
            except asyncio.CancelledError: raise
            except Exception as e:
                self.emit("notice",f"{name}: {e}. Retrying in {delay}s.")
            finally:
                # Block notifications queued from a previous connection.
                if connection:connection["active"]=False
                self.found.pop(id,None)
                if id in self.wanted: self.emit("status",id,name,"Disconnected")
            if id in self.wanted:
                self.emit("status",id,name,"Reconnecting")
                await asyncio.sleep(delay); delay=min(delay*2,30)
    def close(self):
        self.closing=True
        if self.thread.is_alive():self.thread.join(timeout=2)

class SimulatedSensors:
    """Emit actual BLE payload structures so tests and UI use the same parser."""
    def __init__(self,events):
        self.events=events; self.active=False; self.last=None
        self.wheel=self.crank=0; self.wfrac=self.cfrac=0.; self.wevent=self.cevent=0
        self.connected=set()
    def start(self):
        self.active=True; self.last=None
        self.wheel=self.crank=0; self.wfrac=self.cfrac=0.; self.wevent=self.cevent=0
        self.connected={"sim-speed","sim-cadence","sim-hr"}
        for id,name in [("sim-speed","Magene S314 (demo)"),("sim-cadence","Magene S314 (demo)"),("sim-hr","vívoactive 6 (demo)")]:
            self.events.put(("status",id,name,"Connected")); self.events.put(("battery",id,90))
    def stop(self):
        self.active=False
        self.connected.clear()
        for id in ("sim-speed","sim-cadence","sim-hr"): self.events.put(("status",id,"","Disconnected"))
    def toggle_link(self,id):
        if not self.active or id not in ("sim-speed","sim-cadence","sim-hr"):return
        if id in self.connected:
            self.connected.remove(id);self.events.put(("status",id,"","Disconnected"))
        else:
            self.connected.add(id);self.events.put(("status",id,"","Connected"))
    def tick(self, now, speed, rpm, hr, wheel_mm):
        import struct
        if not self.active: return
        if self.last is None: self.last=now
        dt=now-self.last
        if dt<.20: return
        self.last=now
        for rate,count,frac,evt,bits in [(speed/(wheel_mm*.0036),"wheel","wfrac","wevent",32),
                                         (rpm/60,"crank","cfrac","cevent",16)]:
            accum=getattr(self,frac)+max(0,rate)*dt
            n=int(accum); setattr(self,frac,accum-n)
            if n:
                setattr(self,count,(getattr(self,count)+n)%(1<<bits))
                # Interpolate last completed event, not packet arrival.
                timestamp=now-(accum-n)/rate
                setattr(self,evt,int(timestamp*1024)%65536)
        if "sim-speed" in self.connected:self.events.put(("data","sim-speed",CSC,struct.pack("<BIH",1,self.wheel,self.wevent),now))
        if "sim-cadence" in self.connected:self.events.put(("data","sim-cadence",CSC,struct.pack("<BHH",2,self.crank,self.cevent),now))
        if "sim-hr" in self.connected:self.events.put(("data","sim-hr",HR,bytes([0,max(0,min(255,int(hr)))]),now))
