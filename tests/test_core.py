import math,struct,unittest
from vicecycle.core import *
from vicecycle.bluetooth import SimulatedSensors
from queue import Queue

class ParserTests(unittest.TestCase):
    def test_combined_csc(self):
        self.assertEqual(parse_csc(struct.pack("<BIHHH",3,123,456,789,101)),((123,456),(789,101)))
    def test_wheel_only(self):
        self.assertEqual(parse_csc(struct.pack("<BIH",1,10,20)),((10,20),None))
    def test_cadence_only(self):
        self.assertEqual(parse_csc(struct.pack("<BHH",2,10,20)),(None,(10,20)))
    def test_invalid_packets(self):
        for data in (b"",b"\x00",b"\x01",b"\x03\x00"):
            with self.assertRaises(ValueError):parse_csc(data)
    def test_heart_rate_8_and_16_bits(self):
        self.assertEqual(parse_hr(b"\x00\x91"),145)
        self.assertEqual(parse_hr(b"\x01\x96\x00"),150)
        self.assertIsNone(parse_hr(b"\x04\x96"))
        self.assertIsNone(parse_hr(b"\x00\x00"))

class SensorTests(unittest.TestCase):
    def test_speed_cadence_and_distance(self):
        h=SensorHub();c=Config(wheel_mm=2000)
        h.status("w","Wheel","Connected");h.status("c","Crank","Connected")
        w=h.get("w");cr=h.get("c")
        w.receive(CSC,struct.pack("<BIH",1,100,1000),0)
        cr.receive(CSC,struct.pack("<BHH",2,50,1000),0)
        w.receive(CSC,struct.pack("<BIH",1,102,2024),1)
        cr.receive(CSC,struct.pack("<BHH",2,51,2024),1)
        r=h.reading(c,1);self.assertAlmostEqual(r.speed,14.4);self.assertEqual(r.cadence,60)
        self.assertEqual(r.wheel_total,2)
    def test_rollover(self):
        wheel=RevolutionChannel(32,16);wheel.ingest(2**32-1,65024,0)
        wheel.ingest(1,512,1)
        self.assertEqual(wheel.rate,2);self.assertEqual(wheel.total,2)
        crank=RevolutionChannel(16,4);crank.ingest(65535,65024,0)
        crank.ingest(0,512,1);self.assertEqual(crank.rate,1)
    def test_zero_cadence_and_stale(self):
        ch=RevolutionChannel(16,4);ch.ingest(4,0,0);ch.ingest(5,1024,1)
        ch.ingest(5,1024,4)
        self.assertEqual(ch.value(4,4,2),0)
        self.assertIsNone(ch.value(9,4,2))
    def test_stationary_initial(self):
        ch=RevolutionChannel(16,4);ch.ingest(5,1000,0);ch.ingest(5,1000,2.1)
        self.assertEqual(ch.value(2.1,4,2),0)
    def test_reject_spike(self):
        ch=RevolutionChannel(32,16);ch.ingest(40,100,0);ch.ingest(4000,101,1)
        self.assertIsNone(ch.value(1,4,2));self.assertEqual(ch.total,0)
    def test_counter_reset(self):
        ch=RevolutionChannel(32,16);ch.ingest(400,100,0);ch.ingest(0,200,1)
        self.assertIsNone(ch.value(1,4,2));self.assertEqual(ch.total,0)
    def test_bad_packet_does_not_refresh(self):
        d=Device("d","Sensor");d.receive(CSC,struct.pack("<BHH",2,1,0),0)
        self.assertFalse(d.receive(CSC,b"\x02",100));self.assertEqual(d.crank.receipt,0)
    def test_long_idle_rebaseline(self):
        ch=RevolutionChannel(16,4);ch.ingest(1,100,0);ch.ingest(2,1124,1)
        ch.ingest(2,1124,15);ch.ingest(3,2148,16)
        self.assertIsNone(ch.rate)
    def test_disconnection_reconnection_no_old_value(self):
        h=SensorHub();h.status("s","Sensor","Connected");d=h.get("s")
        d.receive(CSC,struct.pack("<BIH",1,20,0),0);d.receive(CSC,struct.pack("<BIH",1,21,1024),1)
        self.assertIsNotNone(h.reading(Config(),1).speed)
        h.status("s","Sensor","Disconnected");self.assertIsNone(h.reading(Config(),1.1).speed)
        h.status("s","Sensor","Connected");d.receive(CSC,struct.pack("<BIH",1,500,450),2)
        self.assertIsNone(h.reading(Config(),2).speed)
    def test_select_preferred_device(self):
        h=SensorHub();h.status("a","A","Connected");h.status("b","B","Connected")
        for id,s in [("a",1),("b",2)]:
            d=h.get(id);d.wheel.ingest(10,0,0);d.wheel.ingest(10+s,1024,1)
        self.assertEqual(h.reading(Config(speed_device="b"),1).speed_source,"b")
        self.assertIsNone(h.reading(Config(speed_device="missing"),1).speed)
    def test_simulated_payloads(self):
        q=Queue();sim=SimulatedSensors(q);sim.start();h=SensorHub()
        for i in range(200):
            now=i*.05;sim.tick(now,21.6,75,130,2000)
            while not q.empty():
                typ,id,*args=q.get()
                if typ=="status":h.status(id,*args)
                elif typ=="data":h.get(id).receive(*args)
        r=h.reading(Config(wheel_mm=2000),9.95)
        self.assertAlmostEqual(r.speed,21.6,delta=.3);self.assertAlmostEqual(r.cadence,75,delta=.3);self.assertEqual(r.hr,130)

class InputTests(unittest.TestCase):
    def setUp(self):
        self.events=[];self.controller=CyclingController(self.events.append);self.c=Config(smoothing_seconds=0)
    def tick(self,r=Reading(32,90,120),now=.001,focus=True,brake=False):
        self.controller.tick(r,self.c,now,focus,brake)
    def test_wait_then_pedal(self):
        self.controller.start();self.tick(Reading());self.assertEqual(self.events,[])
        self.tick();self.assertEqual(self.events,[True])
    def test_zero_cadence_releases(self):
        self.controller.start();self.tick();self.tick(Reading(30,0),.05)
        self.assertEqual(self.events,[True,False]);self.assertTrue(self.controller.enabled)
    def test_emergency_releases(self):
        self.controller.start();self.tick();self.controller.stop()
        self.assertEqual(self.events,[True,False]);self.assertFalse(self.controller.enabled)
    def test_stale_data_releases_but_resumes_when_fresh(self):
        self.controller.start();self.tick();self.tick(Reading(None,80),.05)
        self.assertEqual(self.events,[True,False]);self.assertTrue(self.controller.enabled)
        self.assertEqual(self.controller.duty,0)
        self.assertIn("Speed",self.controller.reason)
        self.tick(now=.4)
        self.assertEqual(self.events,[True,False,True]);self.assertTrue(self.controller.enabled)
    def test_focus_loss(self):
        self.controller.start();self.tick();self.tick(focus=False,now=.05)
        self.assertEqual(self.events,[True,False]);self.assertFalse(self.controller.enabled)
    def test_brake_no_competing_pedal(self):
        self.controller.start();self.tick();self.tick(brake=True,now=.05)
        self.assertEqual(self.events,[True,False]);self.assertTrue(self.controller.enabled)
    def test_smoothing(self):
        self.c=Config(smoothing_seconds=1)
        self.controller.start();self.tick()
        self.assertGreater(self.controller.duty,0);self.assertLess(self.controller.duty,.1)
        self.tick(now=.2);self.assertLess(self.controller.duty,.5)
    def test_output_error(self):
        def fail(down):
            if down:raise OSError("Input rejected")
            self.events.append(down)
        self.controller=CyclingController(fail);self.controller.start();self.tick()
        self.assertFalse(self.controller.enabled);self.assertEqual(self.events,[False])
    def test_config_validation(self):
        for c in [Config(wheel_mm=0),Config(speed_multiplier=float("nan")),Config(stop_key="W"),Config(brake="BAD")]:
            with self.assertRaises(ValueError):c.validate()
if __name__=="__main__":unittest.main()
