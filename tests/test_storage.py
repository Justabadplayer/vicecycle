import tempfile, unittest, csv
from pathlib import Path
from vicecycle.core import Reading,Config
from vicecycle.storage import Workouts,Preferences
class StorageTests(unittest.TestCase):
    def test_stats_persistence_and_export(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);w=Workouts(p/"test.db");w.start()
            id=w.id;w.tick(Reading(18,70,120,0,"w"),0,2000)
            w.tick(Reading(18,70,120,2,"w"),1,2000)
            w.tick(Reading(36,90,140,7,"w"),2,2000)
            w.tick(Reading(None,None,None,None,""),3,2000)
            s=w.summary();self.assertEqual(s["duration"],3);self.assertEqual(s["distance"],14)
            self.assertEqual(s["avg_speed"],27);self.assertEqual(s["avg_cadence"],80);self.assertEqual(s["avg_hr"],130)
            self.assertEqual(s["max_speed"],36);self.assertEqual(s["max_hr"],140);self.assertEqual(s["min_hr"],120)
            w.stop();w.close();w=Workouts(p/"test.db");self.assertEqual(w.summary(id)["distance"],14)
            w.export_csv(id,p/"out.csv")
            with open(p/"out.csv") as f: rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),3);self.assertEqual(rows[-1]["speed_kmh"],"");w.close()
    def test_pause_and_device_switch_no_distance_jump(self):
        with tempfile.TemporaryDirectory() as d:
            w=Workouts(Path(d)/"db");w.start(True)
            w.tick(Reading(18,80,120,1,"a"),0,2000);w.tick(Reading(18,80,120,3,"a"),1,2000)
            w.pause();w.tick(Reading(18,80,120,50,"a"),50,2000)
            w.resume();w.tick(Reading(18,80,120,60,"a"),60,2000);w.tick(Reading(18,80,120,62,"a"),61,2000)
            w.tick(Reading(18,80,120,10000,"b"),62,2000)
            self.assertEqual(w.summary()["distance"],8);self.assertEqual(w.summary()["duration"],3)
            self.assertEqual(w.summary()["simulated"],1);w.close()
    def test_config_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);prefs=Preferences(p);prefs.config=Config(wheel_mm=2150);prefs.devices={"abc":"Cadence"}
            prefs.initialized=True;prefs.save();other=Preferences(p)
            self.assertEqual(other.config.wheel_mm,2150);self.assertEqual(other.devices,{"abc":"Cadence"})
            self.assertTrue(other.initialized)
    def test_interrupted_workout_recovered(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"db";w=Workouts(p);w.start();id=w.id;w.db.close()
            w=Workouts(p);self.assertIsNotNone(w.summary(id)["ended"]);w.close()
