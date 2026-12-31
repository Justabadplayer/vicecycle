import csv
from datetime import datetime
import math
from pathlib import Path
import socket
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from vicecycle.core import Reading
from vicecycle.fit_export import build_fit, has_virtual_route
from vicecycle.storage import Workouts
from vicecycle.telemetry import PACKET, Position, RouteTracker, TelemetryReceiver, decode_packet, virtual_coordinates

try:
    from garmin_fit_sdk import Decoder, Stream
except ImportError:
    Decoder = Stream = None


def pos(t, x, y=0, z=0, pid=42):
    return Position(pid, round(t*1000), x, y, z, t)


class RouteTests(unittest.TestCase):
    def test_packet_validation(self):
        data=PACKET.pack(b"VCP1",1,42,1000,10.,20.,30.)
        self.assertEqual(decode_packet(data,1,42,1100),pos(1,10,20,30))
        for bad in (data[:-1],PACKET.pack(b"VCP2",1,42,1000,1,2,3),
                    PACKET.pack(b"VCP1",2,42,1000,1,2,3),
                    PACKET.pack(b"VCP1",1,42,1000,math.nan,2,3),
                    PACKET.pack(b"VCP1",1,42,1000,1,200000,3)):
            self.assertIsNone(decode_packet(bad,1,42))
        self.assertIsNone(decode_packet(data,1,44))
        self.assertIsNone(decode_packet(data,1,42,3000))
        self.assertIsNone(decode_packet(data,1,42,999))
        self.assertIsNone(decode_packet(data,1,None))

    def test_real_loopback_receive_pid_order_and_stale(self):
        receiver=TelemetryReceiver()
        # Ephemeral port avoids interfering with another running instance.
        receiver.boot_clock=None
        with patch("vicecycle.telemetry.PORT",0):
            self.assertTrue(receiver.open(),receiver.error)
        sender=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        try:
            addr=receiver.sock.getsockname()
            self.assertEqual(addr[0],"127.0.0.1")
            sender.sendto(PACKET.pack(b"VCP1",1,42,500,1,2,3),addr)
            sender.sendto(PACKET.pack(b"VCP1",1,43,1100,9,9,9),addr)
            sender.sendto(PACKET.pack(b"VCP1",1,42,1000,4,5,6),addr)
            self.assertEqual(receiver.poll(42,10).x,4)
            sender.sendto(PACKET.pack(b"VCP1",1,42,900,90,90,90),addr)
            self.assertEqual(receiver.poll(42,10.5).x,4)
            self.assertIsNone(receiver.poll(42,12))
            self.assertIsNone(receiver.poll(None,12))
            self.assertIsNone(receiver.poll(42,12))
        finally:
            sender.close();receiver.close()

    def test_route_distance_speed_elevation_and_gaps(self):
        tracker=RouteTracker()
        a=tracker.update(pos(0,0))
        b=tracker.update(pos(1,3,4,0.3))
        self.assertEqual(b.distance,5)
        self.assertAlmostEqual(b.speed,18)
        self.assertEqual(b.ascent,0)
        c=tracker.update(pos(2,6,8,1.4))
        self.assertAlmostEqual(c.ascent,1.4)
        self.assertEqual(c.segment,a.segment)
        self.assertEqual(tracker.update(pos(2,6,8,1.4)),c) # duplicate
        self.assertEqual(tracker.distance,10)
        tracker.update(None)
        d=tracker.update(pos(3,100,100,10))
        self.assertEqual(d.distance,10);self.assertNotEqual(d.segment,c.segment)
        self.assertIsNone(d.speed)
        e=tracker.update(pos(4,900,100,100))
        self.assertEqual(e.distance,10);self.assertNotEqual(e.segment,d.segment)
        f=tracker.update(pos(8,901,100,100))
        self.assertNotEqual(f.segment,e.segment)
        g=tracker.update(pos(9,902,100,100,pid=43))
        self.assertNotEqual(g.segment,f.segment)
        self.assertEqual(tracker.moving,2)

    def test_virtual_projection_scale_is_fixed(self):
        a=virtual_coordinates(0,0)
        b=virtual_coordinates(1000,0)
        c=virtual_coordinates(0,1000)
        self.assertEqual(a,(-30,-140))
        self.assertAlmostEqual((b[1]-a[1])*math.pi/180*6371008.8*math.cos(math.radians(a[0])),1000)
        self.assertAlmostEqual((c[0]-a[0])*math.pi/180*6371008.8,1000)


class WorkoutUpgradeTests(unittest.TestCase):
    def test_pause_moving_zones_missing_and_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"workouts.db"
            w=Workouts(path);w.start(hr_max=200);id=w.id
            w.tick(Reading(18,80,100,0,"w"),10,2000)
            w.tick(Reading(18,85,120,2,"w"),11,2000)
            w.tick(Reading(0,0,160,2,"w"),12,2000)
            w.pause(12)
            w.tick(Reading(18,85,180,200,"w"),17,2000)
            w.resume()
            w.tick(Reading(18,85,180,200,"w"),17,2000)
            w.tick(Reading(None,None,None,None,""),18,2000)
            w.tick(Reading(20,95,190,201,"w"),19,2000)
            s=w.summary()
            self.assertEqual(s["duration"],4)
            self.assertEqual(s["elapsed_total"],9)
            self.assertEqual(s["moving_time"],2)
            self.assertEqual(s["distance"],4)
            self.assertEqual(s["max_cadence"],95)
            self.assertEqual(s["zones"],[0,0,1,0,1,1])
            self.assertEqual(s["hr_time"],3)
            self.assertEqual([e["state"] for e in w.timer_events(id)],["start","pause","resume"])
            # Bypass normal stop to emulate a killed process after durable tick.
            w.db.close()
            w=Workouts(path);s=w.summary(id)
            self.assertTrue(s["recovered"]);self.assertIsNotNone(s["ended"])
            self.assertEqual(s["elapsed_total"],9)
            self.assertEqual(len(w.samples(id)),4)
            self.assertEqual(w.samples(id)[2]["heart_bpm"],None)
            w.close()

    def test_real_route_physical_distance_separate_and_pause_gap(self):
        w=Workouts(":memory:");w.start()
        for i in range(3):
            w.tick(Reading(18,80,140,i*2,"wheel"),i,2000,pos(i,i*5,0,i))
        w.pause(2)
        w.resume()
        w.tick(Reading(18,80,140,80,"wheel"),10,2000,pos(10,1000,0,50))
        w.tick(Reading(18,80,140,82,"wheel"),11,2000,pos(11,1005,0,51))
        w.tick(Reading(18,80,140,84,"wheel"),12,2000,None)
        w.tick(Reading(18,80,140,86,"wheel"),13,2000,pos(13,2000))
        s=w.summary()
        self.assertEqual(s["distance"],20)
        self.assertEqual(s["virtual_distance"],15)
        self.assertEqual(s["elevation_gain"],3)
        self.assertEqual(s["virtual_moving"],3)
        self.assertAlmostEqual(s["avg_game_speed"],18)
        id=w.stop();samples=w.samples(id)
        self.assertTrue(has_virtual_route(samples))
        self.assertIsNone(samples[-2]["game_x"])
        self.assertEqual(len(set(r["route_segment"] for r in samples if r["route_segment"] is not None)),3)
        w.close()

    def test_demo_never_records_position(self):
        w=Workouts(":memory:");w.start(True)
        for i in range(3):w.tick(Reading(18,80,140,i,"w"),i,2000,pos(i,i*5))
        s=w.summary();self.assertIsNone(s["virtual_distance"])
        id=w.stop();self.assertFalse(has_virtual_route(w.samples(id)))
        with self.assertRaisesRegex(ValueError,"No measured"):
            build_fit(w.summary(id),w.samples(id),w.timer_events(id),True)
        w.close()

    def test_stall_does_not_retimestamp_old_measurement(self):
        w=Workouts(":memory:");w.start()
        w.tick(Reading(18,80,140,0,"w"),0,2000)
        w.tick(Reading(18,80,140,1,"w"),.5,2000)
        w.tick(Reading(20,90,150,100,"w"),10,2000)
        id=w.stop()
        rows=w.samples(id)
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]["wall_elapsed"],.5)
        self.assertEqual(w.summary(id)["elapsed_total"],10)
        self.assertEqual(w.summary(id)["duration"],.5)
        self.assertEqual([e["state"] for e in w.timer_events(id)],["start","pause","resume","stop"])
        w.close()

    def test_legacy_database_migrates_without_inventing_new_fields(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"legacy.db"
            # Use original schema from an older installed copy.
            db=sqlite3.connect(path)
            db.executescript("""
            CREATE TABLE sessions(id TEXT PRIMARY KEY,started TEXT NOT NULL,ended TEXT,simulated INTEGER NOT NULL,
             duration REAL DEFAULT 0,distance REAL DEFAULT 0,speed_sum REAL DEFAULT 0,speed_time REAL DEFAULT 0,max_speed REAL,
             cadence_sum REAL DEFAULT 0,cadence_time REAL DEFAULT 0,hr_sum REAL DEFAULT 0,hr_time REAL DEFAULT 0,max_hr REAL,min_hr REAL);
            CREATE TABLE samples(id INTEGER PRIMARY KEY,session_id TEXT NOT NULL REFERENCES sessions(id),
             timestamp TEXT NOT NULL,elapsed REAL NOT NULL,speed_kmh REAL,cadence_rpm REAL,heart_bpm INTEGER,distance_m REAL NOT NULL);
            INSERT INTO sessions(id,started,ended,simulated,duration,distance,speed_sum,speed_time,max_speed)
                VALUES('old','2026-12-30T00:00:00+00:00','2026-12-30T00:00:02+00:00',0,2,10,36,2,18);
            INSERT INTO samples(session_id,timestamp,elapsed,speed_kmh,distance_m)
                VALUES('old','2026-12-30T00:00:02+00:00',2,18,10);
            """);db.close()
            w=Workouts(path);s=w.summary("old")
            self.assertEqual(s["distance"],10);self.assertEqual(s["elapsed_total"],2)
            self.assertIsNone(s["zones"]);self.assertIsNone(s["moving_time"])
            self.assertIsNone(s["virtual_distance"]);self.assertIsNone(w.samples("old")[0]["game_x"])
            w.close()


@unittest.skipIf(Decoder is None,"Install requirements-test.txt for Garmin SDK validation")
class IndependentFitTests(unittest.TestCase):
    def decoded(self,w,id,path,virtual=False):
        w.export_fit(id,path,virtual)
        self.assertTrue(Decoder(Stream.from_file(str(path))).check_integrity())
        messages,errors=Decoder(Stream.from_file(str(path))).read()
        self.assertEqual(errors,[])
        return messages
    def test_indoor_sensor_fit_no_fake_metrics(self):
        with tempfile.TemporaryDirectory() as d:
            w=Workouts(":memory:");w.start(hr_max=200)
            w.tick(Reading(18,80,120,0,"w"),0,2000)
            w.tick(Reading(18,80,120,2,"w"),1,2000)
            w.pause(1);w.resume()
            w.tick(Reading(18,80,120,10,"w"),6,2000)
            w.tick(Reading(None,None,None,None),7,2000)
            w.tick(Reading(36,90,160,20,"w"),8,2000)
            id=w.stop();m=self.decoded(w,id,Path(d)/"indoor.fit")
            s=m["session_mesgs"][0]
            self.assertEqual(s["sub_sport"],"indoor_cycling")
            self.assertEqual(s["sport"],"cycling")
            self.assertEqual(s["total_elapsed_time"],8)
            self.assertEqual(s["total_timer_time"],3)
            self.assertEqual(s["total_moving_time"],2)
            self.assertEqual(s["total_distance"],4)
            self.assertEqual(s["max_cadence"],90)
            self.assertEqual(len(m["lap_mesgs"]),1)
            self.assertEqual(m["file_id_mesgs"][0]["type"],"activity")
            self.assertEqual(m["activity_mesgs"][0]["num_sessions"],1)
            self.assertTrue(all("position_lat" not in r and "power" not in r and "enhanced_altitude" not in r for r in m["record_mesgs"]))
            self.assertNotIn("heart_rate",m["record_mesgs"][1])
            self.assertNotIn("cadence",m["record_mesgs"][1])
            self.assertEqual([r["event_type"] for r in m["event_mesgs"]],["start","stop","start","stop_all"])
            w.close()
    def test_virtual_coordinates_and_separate_distance(self):
        with tempfile.TemporaryDirectory() as d:
            w=Workouts(":memory:");w.start()
            for i in range(4):
                w.tick(Reading(18,80,140,i,"w"),i,2000,pos(i,i*5,0,i*2))
            w.tick(Reading(18,80,140,4,"w"),4,2000,None)
            w.tick(Reading(18,80,140,5,"w"),5,2000,pos(5,500,0,10))
            id=w.stop();m=self.decoded(w,id,Path(d)/"virtual.fit",True)
            s=m["session_mesgs"][0];self.assertEqual(s["sub_sport"],"virtual_activity")
            self.assertEqual(s["total_distance"],15);self.assertEqual(s["total_ascent"],6)
            self.assertEqual(w.summary(id)["distance"],10)
            records=m["record_mesgs"];self.assertEqual(records[0]["position_lat"],round(-30*2**31/180))
            self.assertAlmostEqual(records[2]["enhanced_speed"],5,places=3)
            self.assertNotIn("position_lat",records[-2]);self.assertNotIn("enhanced_altitude",records[-2])
            self.assertTrue(all("power" not in r for r in records))
            self.assertEqual(records[-1]["distance"],15)
            w.close()
    def test_corrupt_crc_detected(self):
        w=Workouts(":memory:");w.start()
        for i in range(3):w.tick(Reading(18,80,140,i,"w"),i,2000)
        id=w.stop();data=bytearray(build_fit(w.summary(id),w.samples(id),w.timer_events(id)))
        data[30]^=8
        self.assertFalse(Decoder(Stream.from_byte_array(data)).check_integrity());w.close()


if __name__=="__main__":unittest.main()
