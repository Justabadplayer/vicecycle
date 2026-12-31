import math,tempfile,unittest
from pathlib import Path
from vicecycle.core import Config,Reading
from vicecycle.hud import heart_zone,hud_data,layout,placement,size_for,geometry_string,geometry_position,resized_scale,WIDTH,HEIGHT
from vicecycle.storage import Preferences

class ZoneTests(unittest.TestCase):
    def test_zone_boundaries(self):
        for bpm,expected in [(99,"BELOW"),(100,"Z1"),(119,"Z1"),(120,"Z2"),(139,"Z2"),
                             (140,"Z3"),(159,"Z3"),(160,"Z4"),(179,"Z4"),(180,"Z5"),(200,"Z5"),(220,"Z5")]:
            zone=heart_zone(bpm,200)
            self.assertTrue(zone.label.startswith(expected),(bpm,zone))
            self.assertTrue(0<=zone.position<=1)
        self.assertEqual(heart_zone(200,200).position,1)
    def test_configurable_reference(self):
        self.assertTrue(heart_zone(150,180).label.startswith("Z4"))
        self.assertTrue(heart_zone(150,220).label.startswith("Z2"))
    def test_no_missing_or_invalid_zone(self):
        for hr in (None,0,float("nan"),float("inf"),-1):
            z=heart_zone(hr,200)
            self.assertIsNone(z.position);self.assertEqual(z.label,"UNAVAILABLE")

class ModelTests(unittest.TestCase):
    def test_live_and_recorded_measurements(self):
        d=hud_data(Reading(25,83,142),{"duration":3671.2,"distance":4354},Config(),True)
        self.assertEqual((d.speed,d.cadence,d.heart),("25.0","83","142"))
        self.assertEqual(d.elapsed,"01:01:11");self.assertEqual(d.distance,"4.35");self.assertEqual(d.status,"REC")
        self.assertTrue(d.zone.label.startswith("Z3"))
    def test_missing_values_no_marker(self):
        d=hud_data(Reading(),{},Config())
        self.assertEqual((d.speed,d.cadence,d.heart),("—","—","—"))
        self.assertIsNone(d.zone.position)
        self.assertEqual(d.status,"NO REC")
        text=" ".join(item[5] for item in layout(d) if item[0]=="text")
        self.assertNotIn("WATT",text);self.assertNotIn("POWER",text);self.assertIn("UNAVAILABLE",text)
    def test_zero_is_not_missing(self):
        d=hud_data(Reading(0,0,None),{},Config())
        self.assertEqual((d.speed,d.cadence,d.heart),("0.0","0","—"))
    def test_imperial_pause_demo(self):
        d=hud_data(Reading(20,75,123),{"duration":60.9,"distance":1609.344},Config(units="mi"),True,True,True)
        self.assertEqual(d.speed,"12.4");self.assertEqual(d.speed_unit,"mi/h")
        self.assertEqual(d.distance,"1.00");self.assertEqual(d.distance_unit,"mi")
        self.assertEqual(d.elapsed,"00:01:00");self.assertIn("PAUSED",d.status);self.assertIn("DEMO",d.status)
    def test_layout_contains_only_bounded_elements(self):
        d=hud_data(Reading(99.9,200,200),{},Config())
        for item in layout(d,True):
            _,x,y,w,h,*_=item
            self.assertGreaterEqual(x,0);self.assertGreaterEqual(y,0)
            self.assertLessEqual(x+w,WIDTH);self.assertLessEqual(y+h,HEIGHT)
    def test_marker_only_with_current_hr(self):
        a=layout(hud_data(Reading(),{},Config()))
        b=layout(hud_data(Reading(hr=140),{},Config()))
        self.assertEqual(len(b),len(a)+2)

class PlacementTests(unittest.TestCase):
    def test_corner_presets_game_monitor(self):
        c=Config(overlay_scale=1.5,overlay_position="Bottom right")
        w,h=size_for(1.5)
        self.assertEqual(placement(c,(-1920,0,0,1040)),(-18-w,1040-18-h,w,h))
    def test_custom_geometry_after_monitor_removed(self):
        c=Config(overlay_geometry="356x186-1000+100",overlay_scale=1)
        self.assertEqual(placement(c,(0,0,1920,1080)),(0,100,WIDTH,HEIGHT))
        self.assertEqual(placement(c,(0,0,1920,1080),(-1920,0,1920,1080)),(-1000,100,WIDTH,HEIGHT))
    def test_resize_limits_and_roundtrip(self):
        self.assertEqual(resized_scale(WIDTH,-1000),.75)
        self.assertEqual(resized_scale(WIDTH,1000),2.5)
        self.assertEqual(geometry_position(geometry_string(-420,-30,300,170)),(-420,-30))
        self.assertEqual(geometry_position("bad"),(40,40))
    def test_hud_settings_roundtrip(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp);prefs=Preferences(base)
            prefs.config=Config(overlay_opacity=.66,overlay_scale=1.4,overlay_position="Top right",
                                overlay_visible=True,overlay_hotkey="CTRL+ALT+F10",hr_max=187,overlay_clickthrough=False)
            prefs.save();self.assertEqual(Preferences(base).config,prefs.config)
    def test_upgrade_preserves_legacy_hotkeys(self):
        c=Preferences.parse({"pedal_key":"UP","wheel_mm":2098,"speed_device":"s","toggle_key":"CTRL+ALT+F9"})
        self.assertEqual(c.pedal_key,"UP");self.assertEqual(c.speed_device,"s")
        self.assertEqual(c.wheel_mm,2098);self.assertNotEqual(c.overlay_hotkey,c.toggle_key)
    def test_bad_or_conflicting_hud_settings(self):
        for cfg in (Config(overlay_hotkey="F8"),Config(overlay_hotkey="CTRL+W"),Config(overlay_scale=.5),
                    Config(overlay_position="Elsewhere"),Config(hr_max=0)):
            with self.assertRaises(ValueError):cfg.validate()

if __name__=="__main__":unittest.main()
