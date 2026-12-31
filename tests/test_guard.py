import time, unittest
from vicecycle.windows import InputGuard
class FakeBridge:
    def __init__(self):self.is_focused=True;self.pressed=set();self.events=[]
    def focused(self,_):return self.is_focused
    def key_pressed(self,k):return k in self.pressed
    def send(self,k,down):self.events.append((k,down))
class GuardTests(unittest.TestCase):
    def setUp(self):self.b=FakeBridge();self.g=InputGuard(self.b);self.g.arm(object(),"F12")
    def tearDown(self):self.g.close()
    def test_other_input_not_synthesized(self):
        self.g.output("W",True);self.g.output("W",False)
        self.assertEqual(self.b.events,[("W",True),("W",False)])
    def test_physical_key_conflict(self):
        self.b.pressed.add("W")
        with self.assertRaises(RuntimeError):self.g.output("W",True)
        self.assertEqual(self.b.events,[])
    def test_watchdog_focus_loss(self):
        self.g.output("W",True);self.b.is_focused=False
        time.sleep(.12);self.assertEqual(self.b.events[-1],("W",False));self.assertFalse(self.g.armed)
    def test_watchdog_emergency(self):
        self.g.output("W",True);self.b.pressed.add("F12")
        time.sleep(.12);self.assertEqual(self.b.events[-1],("W",False));self.assertFalse(self.g.armed)
    def test_watchdog_timeout(self):
        self.g.output("W",True)
        time.sleep(.55);self.assertEqual(self.b.events[-1],("W",False));self.assertFalse(self.g.armed)
