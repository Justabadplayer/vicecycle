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

class CoastingRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.h=SensorHub()
        self.h.status("s","Magene S314","Connected")
        self.h.status("c","Magene S314","Connected")
        self.cfg=Config(wheel_mm=2000,speed_device="s",cadence_device="c",
                        smoothing_seconds=0,target_full_kmh=10,stale_seconds=4,coast_seconds=2)
        self.events=[]
        self.controller=CyclingController(lambda k:self.events.append(("pedal",k)),
                                         lambda k:self.events.append(("sprint",k)))
        self.cfg.sprint_key="SPACE";self.cfg.sprint_kmh=10
        self.controller.start()
        self.ingest(0,10,10,0);self.ingest(1,12,11,1024)
        self.tick(1)
        self.assertTrue(self.controller.held);self.assertTrue(self.controller.sprint_held)
    def ingest(self,now,w,c,t):
        self.h.get("s").receive(CSC,wheel(w,t),now)
        self.h.get("c").receive(CSC,crank(c,t),now)
    def tick(self,now,focus=True,brake=False):
        r=self.h.reading(self.cfg,now)
        self.controller.tick(r,self.cfg,now,focus,brake)
        return r
    def test_both_s314_silent_keep_armed_then_resume(self):
        r=self.tick(6)
        self.assertIsNone(r.speed);self.assertIsNone(r.cadence)
        self.assertEqual(r.speed_source,"s");self.assertEqual(r.cadence_source,"c")
        self.assertIn("stale",r.speed_state)
        self.assertFalse(self.controller.held);self.assertFalse(self.controller.sprint_held)
        self.assertEqual(self.controller.duty,0);self.assertTrue(self.controller.enabled)
        self.assertIn("Speed: stale",self.controller.reason);self.assertIn("Cadence: stale",self.controller.reason)
        self.ingest(7,24,17,7168);self.tick(7)
        self.assertTrue(self.controller.enabled);self.assertTrue(self.controller.held)
        self.assertEqual(self.events,[("pedal",True),("sprint",True),("sprint",False),("pedal",False),("pedal",True),("sprint",True)])
    def test_cadence_only_silent_and_braked_when_resumes(self):
        self.h.get("s").receive(CSC,wheel(24,7168),7)
        self.tick(7)
        self.assertTrue(self.controller.enabled);self.assertIn("Cadence: stale",self.controller.reason)
        self.assertNotIn("Speed: stale",self.controller.reason);self.assertFalse(self.controller.held)
        self.h.get("c").receive(CSC,crank(17,7168),7)
        self.tick(7.1,brake=True);self.assertEqual(self.controller.reason,"Braking")
        self.assertFalse(self.controller.held)
        self.tick(7.2);self.assertTrue(self.controller.held)
    def test_long_silence_rebaseline_before_resuming(self):
        self.tick(40);self.assertTrue(self.controller.enabled)
        self.ingest(41,50,35,42000);self.tick(41)
        self.assertFalse(self.controller.held);self.assertTrue(self.controller.enabled)
        self.ingest(42,52,36,43024);self.tick(42)
        self.assertFalse(self.controller.held)
        self.ingest(43,54,37,44048);self.tick(43)
        self.assertTrue(self.controller.held)
    def test_actual_disconnect_while_stale_latches_off(self):
        self.tick(6);self.assertTrue(self.controller.enabled)
        self.h.status("c","Magene S314","Disconnected");self.tick(6.1)
        self.assertFalse(self.controller.enabled)
        self.h.status("c","Magene S314","Connected")
        self.ingest(7,24,17,7168);self.ingest(8,26,18,8192);self.tick(8)
        self.assertFalse(self.controller.held);self.assertFalse(self.controller.enabled)
    def test_connection_epoch_change_while_waiting_for_new_data(self):
        self.tick(6)
        self.h.status("c","Magene S314","Disconnected")
        self.h.status("c","Magene S314","Connected")
        self.h.get("c").receive(CSC,crank(1,0),7)
        self.tick(7)
        self.assertFalse(self.controller.enabled)
        self.assertIn("connection changed",self.controller.reason)
    def test_focus_loss_while_stale_latches_off(self):
        self.tick(6);self.tick(6.1,focus=False)
        self.assertFalse(self.controller.enabled)
        self.ingest(7,24,17,7168);self.tick(7)
        self.assertFalse(self.controller.held)
    def test_emergency_stop_while_stale_prevents_resume(self):
        self.tick(6);self.controller.stop("Emergency stop")
        self.ingest(7,24,17,7168);self.tick(7)
        self.assertFalse(self.controller.enabled);self.assertFalse(self.controller.held)
    def test_duplicate_packet_after_stale_does_not_revive_previous_rate(self):
        self.cfg.stale_seconds=2;self.cfg.coast_seconds=6
        self.tick(3.1);self.assertFalse(self.controller.held)
        self.ingest(3.2,12,11,1024);r=self.tick(3.2)
        self.assertEqual(r.speed,0);self.assertEqual(r.cadence,0)
        self.assertTrue(self.controller.enabled);self.assertFalse(self.controller.held)
        self.assertIn("cadence 0 RPM",self.controller.reason)
    def test_distinct_zero_speed_and_low_cadence_reasons(self):
        self.controller.tick(Reading(0,80,None,2,"s","c",1,1),self.cfg,1.1,True)
        self.assertIn("wheel speed is zero",self.controller.reason)
        self.controller.tick(Reading(14,5,None,2,"s","c",1,1),self.cfg,1.2,True)
        self.assertIn("cadence 5 RPM below",self.controller.reason)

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
