"""Regression coverage added during the hardware-specific audit."""
import asyncio, queue, struct, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
from vicecycle.core import Config, SensorHub, Reading, CyclingController, RevolutionChannel, CSC, HR, uuid16
from vicecycle.bluetooth import BluetoothWorker, SimulatedSensors
from vicecycle.storage import Workouts, Preferences
from vicecycle.windows import InputGuard

def wheel(n,t):return struct.pack("<BIH",1,n,t)
def crank(n,t):return struct.pack("<BHH",2,n,t)

class RoleTests(unittest.TestCase):
    def test_two_identical_s314_with_distinct_addresses(self):
        h=SensorHub()
        for addr in ("AA:BB:CC:00:00:01","AA:BB:CC:00:00:02"):h.status(addr,"Magene S314","Connected")
        w=h.get("AA:BB:CC:00:00:01");c=h.get("AA:BB:CC:00:00:02")
        for i in (0,1):
            w.receive(CSC,wheel(10+2*i,1024*i),i)
            c.receive(CSC,crank(10+i,1024*i),i)
        h.status("garmin","vívoactive 6","Connected");h.get("garmin").receive(HR,b"\x00\x82",1)
        r=h.reading(Config(wheel_mm=2000),1)
        self.assertEqual(r.speed_source,w.id);self.assertEqual(r.cadence_source,c.id)
        self.assertAlmostEqual(r.speed,14.4);self.assertEqual(r.cadence,60);self.assertEqual(r.hr,130)
        self.assertEqual(w.capabilities,{"Speed"});self.assertEqual(c.capabilities,{"Cadence"})
    def test_same_mode_requires_explicit_role_even_if_one_stale(self):
        h=SensorHub()
        for id in ("1","2"):
            h.status(id,"Magene S314","Connected")
            h.get(id).receive(CSC,wheel(1,0),0);h.get(id).receive(CSC,wheel(2,1024),1)
        h.get("2").receive(CSC,wheel(3,2048),5)
        self.assertIsNone(h.reading(Config(),5.5).speed)
        self.assertEqual(h.reading(Config(speed_device="2"),5.5).speed_source,"2")
        self.assertIsNone(h.reading(Config(speed_device="1"),5.5).speed)
    def test_optional_garmin_loss_does_not_change_bike_sources(self):
        h=SensorHub()
        h.status("s","S314","Connected");h.status("c","S314","Connected");h.status("g","Garmin","Connected")
        for i in (0,1):
            h.get("s").receive(CSC,wheel(2+i,1024*i),i);h.get("c").receive(CSC,crank(2+i,1024*i),i)
        h.get("g").receive(HR,b"\x00\x95",1);before=h.reading(Config(),1)
        h.status("g","Garmin","Disconnected");after=h.reading(Config(),1)
        self.assertEqual(before.speed_source,after.speed_source);self.assertEqual(before.cadence,after.cadence);self.assertIsNone(after.hr)
    def test_combined_sensor_alternating_flags(self):
        h=SensorHub();h.status("x","Combo","Connected");d=h.get("x")
        d.receive(CSC,wheel(1,0),0);d.receive(CSC,crank(1,0),0)
        d.receive(CSC,wheel(2,1024),1);d.receive(CSC,crank(2,1024),1)
        self.assertEqual(d.capabilities,{"Speed","Cadence"});self.assertEqual(h.reading(Config(),1).cadence,60)
    def test_stale_or_out_of_order_notification_not_applied(self):
        ch=RevolutionChannel(32,16);ch.ingest(1,0,0);ch.ingest(2,1024,1)
        ch.ingest(999,400,.5)
        self.assertEqual(ch.count,2);self.assertEqual(ch.rate,1)
    def test_reconnect_epoch_and_role_reset(self):
        h=SensorHub();h.status("s","S314","Connected");d=h.get("s")
        d.receive(CSC,wheel(1,0),0);d.receive(CSC,wheel(2,1024),1);old=h.reading(Config(),1)
        h.status("s","S314","Disconnected");h.status("s","S314","Connected")
        d=h.get("s");d.receive(CSC,crank(1,0),2);d.receive(CSC,crank(2,1024),3)
        now=h.reading(Config(),3)
        self.assertEqual(d.capabilities,{"Cadence"});self.assertIsNone(now.speed)
        self.assertNotEqual(old.speed_epoch,now.cadence_epoch)
    def test_initial_distance_baseline_even_before_speed(self):
        h=SensorHub();h.status("x","S314","Connected");h.get("x").receive(CSC,wheel(20,10),1)
        r=h.reading(Config(),1);self.assertIsNone(r.speed);self.assertEqual(r.wheel_total,0)

class CyclingAudit(unittest.TestCase):
    def test_pulse_at_very_low_duty(self):
        events=[];c=CyclingController(events.append);c.start()
        for i in range(100):c.tick(Reading(1.5,70),Config(smoothing_seconds=0),i*.05,True)
        self.assertIn(True,events);self.assertIn(False,events)
    def test_sprint_and_pedal_release(self):
        events=[];c=CyclingController(lambda k:events.append(("pedal",k)),lambda k:events.append(("sprint",k)))
        cfg=Config(smoothing_seconds=0,sprint_key="SPACE",sprint_kmh=20)
        c.start();c.tick(Reading(35,90),cfg,0,True);self.assertTrue(c.sprint_held)
        c.tick(Reading(35,90),cfg,.05,False);self.assertFalse(c.held);self.assertFalse(c.sprint_held)
        self.assertEqual(events,[("pedal",True),("sprint",True),("sprint",False),("pedal",False)])
    def test_reconnect_requires_rearm_even_same_device_id(self):
        events=[];c=CyclingController(events.append);cfg=Config(smoothing_seconds=0)
        c.start();c.tick(Reading(32,80,None,1,"s","c",1,1),cfg,0,True)
        c.tick(Reading(32,80,None,5,"s","c",2,1),cfg,.05,True)
        self.assertFalse(c.enabled);self.assertEqual(events,[True,False])
    def test_invalid_nan_releases(self):
        events=[];c=CyclingController(events.append);cfg=Config(smoothing_seconds=0)
        c.start();c.tick(Reading(32,80),cfg,0,True);c.tick(Reading(float("nan"),80),cfg,.05,True)
        self.assertFalse(c.enabled);self.assertFalse(c.held)
    def test_chord_validation(self):
        Config().validate()
        for c in (Config(pedal_key="CTRL"),Config(sprint_key="W"),Config(toggle_key="CTRL+W"),Config(stop_key="CTRL+CTRL+F8")):
            with self.assertRaises(ValueError):c.validate()

class MemoryStorageAudit(unittest.TestCase):
    def test_final_partial_second_and_epoch(self):
        with tempfile.TemporaryDirectory() as d:
            w=Workouts(Path(d)/"db");w.start()
            w.tick(Reading(20,80,100,0,"w","c",1),0,2000)
            w.tick(Reading(20,80,100,1,"w","c",1),.3,2000)
            w.tick(Reading(20,80,100,5,"w","c",2),.5,2000)
            w.tick(Reading(20,80,100,6,"w","c",2),.75,2000)
            id=w.id;self.assertEqual(w.summary()["distance"],4)
            w.stop();self.assertEqual(w.summary(id)["duration"],.75);self.assertEqual(w.summary(id)["distance"],4);w.close()
    def test_invalid_preferences_isolated(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"settings.json").write_text('{"config":{"wheel_mm":"bad"},"devices":{"a":false,"b":"S314"}}')
            prefs=Preferences(p);self.assertEqual(prefs.config.wheel_mm,2105);self.assertEqual(prefs.devices,{"b":"S314"})

class FakeBridge:
    def __init__(self):self.events=[];self.focus=True;self.fail_once=False
    def focused(self,_):return self.focus
    def key_pressed(self,_):return False
    def send(self,key,down):
        if not down and self.fail_once:self.fail_once=False;raise RuntimeError("transient")
        self.events.append((key,down))

class MultiKeyGuardTests(unittest.TestCase):
    def test_watchdog_releases_two_keys_and_retries(self):
        b=FakeBridge();g=InputGuard(b)
        try:
            g.arm(object(),"F12");g.output("W",True);g.output("SPACE",True)
            b.fail_once=True;b.focus=False
            time.sleep(.15)
            self.assertFalse(g.keys);self.assertFalse(g.armed)
            self.assertIn(("W",False),b.events);self.assertIn(("SPACE",False),b.events)
        finally:g.close()
    def test_close_releases_all(self):
        b=FakeBridge();g=InputGuard(b)
        g.arm(object(),"F12");g.output("W",True);g.output("SPACE",True);g.close()
        self.assertEqual(g.keys,set());self.assertIn(("SPACE",False),b.events)

class BleAudit(unittest.IsolatedAsyncioTestCase):
    def setup_worker(self):
        w=BluetoothWorker.__new__(BluetoothWorker);w.events=queue.Queue();w.saved={};w.wanted=set()
        w.found={};w.scan_lock=asyncio.Lock();w.closing=False;w.scan_requested=False
        return w
    async def test_discovery_preserves_identical_names_by_address(self):
        w=self.setup_worker()
        class Adv:
            local_name="Magene S314";service_uuids=[uuid16("1816")];rssi=-40
        class Scanner:
            @staticmethod
            async def discover(**kwargs):return {"A":(object(),Adv()),"B":(object(),Adv())}
        w.Scanner=Scanner;await w._scan()
        found=[e for e in w.events.queue if e[0]=="found"]
        self.assertEqual(len(found),2);self.assertEqual({e[1] for e in found},{"A","B"})
    async def test_three_simultaneous_notification_subscriptions(self):
        w=self.setup_worker();w.saved={k:k for k in ("speed","cadence","hr")};w.wanted=set(w.saved)
        w.found={k:k for k in w.saved};active=set();max_active=0
        subscribed=asyncio.Event();subs=[]
        class Services:
            def __init__(self,id):self.id=id
            def get_characteristic(self,uuid):return true_obj if uuid==uuid16(HR if self.id=="hr" else CSC) else None
        true_obj=object()
        class Client:
            def __init__(self,device,disconnected_callback,timeout):
                self.id=device;self.services=Services(device);self.lost=disconnected_callback;self.is_connected=True
            async def __aenter__(self):
                nonlocal max_active
                active.add(self.id);max_active=max(max_active,len(active));return self
            async def __aexit__(self,*args):active.remove(self.id)
            async def start_notify(self,uuid,cb):
                subs.append((self.id,uuid))
                if len(subs)==3:subscribed.set()
                await subscribed.wait()
                cb(None,bytearray(b"\x00\x82" if self.id=="hr" else wheel(1,0) if self.id=="speed" else crank(1,0)))
            async def read_gatt_char(self,id):
                w.wanted.discard(self.id);self.lost(self);return bytes([90])
        w.Client=Client
        await asyncio.wait_for(asyncio.gather(*(w._keep_connected(k) for k in ("speed","cadence","hr"))),2)
        self.assertEqual(max_active,3);self.assertEqual(len(subs),3)
        self.assertEqual({e[1] for e in w.events.queue if e[0]=="data"},{"speed","cadence","hr"})
    async def test_unsupported_device_not_retried(self):
        w=self.setup_worker();w.saved={"x":"Not a sensor"};w.wanted={"x"};w.found={"x":object()}
        class Services:
            def get_characteristic(self,id):return None
        class Client:
            def __init__(self,*a,**kw):self.services=Services()
            async def __aenter__(self):return self
            async def __aexit__(self,*args):return False
        w.Client=Client;await asyncio.wait_for(w._keep_connected("x"),1)
        self.assertNotIn("x",w.wanted);self.assertIn("No supported sensor services",[e[-1] for e in w.events.queue if e[0]=="status"])
