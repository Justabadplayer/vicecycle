import asyncio, queue, unittest
from unittest.mock import patch
from vicecycle.bluetooth import BluetoothWorker
from vicecycle.core import CSC,BATTERY,uuid16

class FakeServices:
    def get_characteristic(self,id):
        return object() if id==uuid16(CSC) else None

class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_connection_loss_retries_and_resubscribes(self):
        # Instantiate the worker state directly to exercise the real coroutine
        # without starting a platform BLE adapter or another thread.
        worker=BluetoothWorker.__new__(BluetoothWorker)
        worker.events=queue.Queue();worker.saved={"sensor":"Cadence"};worker.wanted={"sensor"}
        worker.found={"sensor":object()};worker.scan_lock=asyncio.Lock();worker.closing=False
        connects=[];subs=[]
        class Scanner:
            @staticmethod
            async def find_device_by_address(id,timeout):return object()
        class Client:
            def __init__(self,device,disconnected_callback,timeout):
                self.lost=disconnected_callback;self.services=FakeServices();self.is_connected=True
            async def __aenter__(self):connects.append(1);return self
            async def __aexit__(self,*args):return False
            async def start_notify(self,id,cb):
                subs.append(id);cb(None,bytearray([2,1,0,0,0]))
            async def read_gatt_char(self,id):
                self.is_connected=False;self.lost(self)
                if len(connects)==2:worker.wanted.discard("sensor")
                return bytearray([90])
        worker.Scanner=Scanner;worker.Client=Client
        async def skip_backoff(_):return None
        with patch("vicecycle.bluetooth.asyncio.sleep",skip_backoff):
            await asyncio.wait_for(worker._keep_connected("sensor"),timeout=1)
        events=list(worker.events.queue);states=[e[-1] for e in events if e[0]=="status"]
        self.assertEqual(len(connects),2);self.assertEqual(subs,[uuid16(CSC)]*2)
        self.assertIn("Reconnecting",states);self.assertIn("Disconnected",states);self.assertEqual(states.count("Connected"),2)
        self.assertEqual(len([e for e in events if e[0]=="data"]),2)
        self.assertEqual(len([e for e in events if e[0]=="battery"]),2)
