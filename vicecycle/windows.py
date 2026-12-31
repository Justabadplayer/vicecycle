"""Read-only window discovery, XInput brake polling and Win32 SendInput.
No injected DLLs, hooks, virtual drivers, or game file operations."""
from __future__ import annotations
import ctypes as C, os, sys
from ctypes import wintypes as W
from dataclasses import dataclass
from .core import KEYS, parse_hotkey

@dataclass(frozen=True)
class Window:
    handle:int
    pid:int
    title:str
    executable:str
    def label(self): return f"{self.title}  —  {self.executable or 'Unknown process'} ({self.pid})"

class WindowsBridge:
    supported=sys.platform=="win32"
    def __init__(self):
        if not self.supported: return
        self.user=C.WinDLL("user32",use_last_error=True)
        self.kernel=C.WinDLL("kernel32",use_last_error=True)
        self.user.GetForegroundWindow.restype=W.HWND
        self.user.GetWindowThreadProcessId.argtypes=[W.HWND,C.POINTER(W.DWORD)]
        self.user.IsWindow.argtypes=[W.HWND]
        self.user.IsWindowVisible.argtypes=[W.HWND]
        self.user.GetWindowTextLengthW.argtypes=[W.HWND]
        self.user.GetWindowTextW.argtypes=[W.HWND,W.LPWSTR,C.c_int]
        self.user.GetAsyncKeyState.argtypes=[C.c_int]
        self.user.GetAsyncKeyState.restype=C.c_short
        self.user.MapVirtualKeyW.argtypes=[W.UINT,W.UINT]
        self.kernel.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD]
        self.kernel.OpenProcess.restype=W.HANDLE
        self.kernel.QueryFullProcessImageNameW.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
        self.kernel.CloseHandle.argtypes=[W.HANDLE]
        self.xinput=None
        for dll in ("xinput1_4","xinput9_1_0","xinput1_3"):
            try: self.xinput=C.WinDLL(dll); break
            except OSError: pass
        self.owned_key=None
        self._controller_cache=(0.0,[])
    def _pid(self,h):
        p=W.DWORD(); self.user.GetWindowThreadProcessId(h,C.byref(p)); return p.value
    def _exe(self,pid):
        h=self.kernel.OpenProcess(0x1000,False,pid)
        if not h:return ""
        try:
            buf=C.create_unicode_buffer(32768); n=W.DWORD(len(buf))
            if self.kernel.QueryFullProcessImageNameW(h,0,buf,C.byref(n)):return os.path.basename(buf.value)
            return ""
        finally:self.kernel.CloseHandle(h)
    def windows(self):
        if not self.supported:return []
        found=[]
        cbtype=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
        @cbtype
        def cb(h,l):
            if self.user.IsWindowVisible(h):
                n=self.user.GetWindowTextLengthW(h)
                if n:
                    buf=C.create_unicode_buffer(n+1); self.user.GetWindowTextW(h,buf,n+1)
                    p=self._pid(h)
                    if p!=os.getpid(): found.append(Window(int(h),p,buf.value,self._exe(p)))
            return True
        self.user.EnumWindows.argtypes=[cbtype,W.LPARAM]
        self.user.EnumWindows(cb,0)
        return sorted(found,key=lambda w:w.title.lower())
    def focused(self,target):
        return bool(self.supported and target and self.user.IsWindow(target.handle)
                    and self._pid(target.handle)==target.pid
                    and int(self.user.GetForegroundWindow() or 0)==target.handle)
    def key_pressed(self,name):
        return bool(self.supported and all(self.user.GetAsyncKeyState(KEYS[k]) & 0x8000 for k in parse_hotkey(name)))
    def send(self,key,down):
        if not self.supported:raise RuntimeError("Windows input unavailable")
        # Full INPUT union size matters especially on x64.
        class Keyboard(C.Structure):
            _fields_=[("wVk",W.WORD),("wScan",W.WORD),("dwFlags",W.DWORD),("time",W.DWORD),("dwExtraInfo",C.c_size_t)]
        class Mouse(C.Structure):
            _fields_=[("dx",W.LONG),("dy",W.LONG),("mouseData",W.DWORD),("dwFlags",W.DWORD),("time",W.DWORD),("dwExtraInfo",C.c_size_t)]
        class Hardware(C.Structure):
            _fields_=[("uMsg",W.DWORD),("wParamL",W.WORD),("wParamH",W.WORD)]
        class Union(C.Union):_fields_=[("ki",Keyboard),("mi",Mouse),("hi",Hardware)]
        class Input(C.Structure):_fields_=[("type",W.DWORD),("u",Union)]
        vk=KEYS[key]
        scan=self.user.MapVirtualKeyW(vk,0)
        flags=8 | (0 if down else 2) | (1 if key in ("UP","DOWN","LEFT","RIGHT") else 0)
        value=Input(1,Union(ki=Keyboard(0,scan,flags,0,0)))
        self.user.SendInput.argtypes=[W.UINT,C.POINTER(Input),C.c_int]
        self.user.SendInput.restype=W.UINT
        if self.user.SendInput(1,C.byref(value),C.sizeof(Input))!=1:
            raise RuntimeError("SendInput rejected (focus, elevation or runner input path)")
    def controller_status(self, mapping, deadzone):
        """Read physical XInput only; never write to the controller."""
        if not self.supported or self.xinput is None:return False,False
        class Pad(C.Structure):
            _fields_=[("buttons",W.WORD),("lt",C.c_ubyte),("rt",C.c_ubyte),
                      ("lx",C.c_short),("ly",C.c_short),("rx",C.c_short),("ry",C.c_short)]
        class State(C.Structure):_fields_=[("packet",W.DWORD),("pad",Pad)]
        connected=False; braking=False
        masks={"LB":256,"RB":512,"A":4096,"B":8192,"X":16384,"Y":32768}
        for i in range(4):
            st=State()
            if self.xinput.XInputGetState(i,C.byref(st))==0:
                connected=True;p=st.pad
                braking |= bool((mapping=="LT" and p.lt/255>=deadzone) or
                    (mapping=="RT" and p.rt/255>=deadzone) or
                    (mapping in masks and p.buttons & masks[mapping]))
        return connected,braking
    def brake(self,mapping,deadzone):
        return self.controller_status(mapping,deadzone)[1]
    def overlay_clickthrough(self,handle,enabled):
        if not self.supported:return
        # For Tk, frame is usually the parent HWND, rather than content HWND.
        self.user.GetParent.argtypes=[W.HWND]; self.user.GetParent.restype=W.HWND
        h=self.user.GetParent(handle) or handle
        get=self.user.GetWindowLongPtrW; put=self.user.SetWindowLongPtrW
        get.argtypes=[W.HWND,C.c_int]; get.restype=C.c_ssize_t
        put.argtypes=[W.HWND,C.c_int,C.c_ssize_t]; put.restype=C.c_ssize_t
        style=get(h,-20)
        style=(style | 0x20 | 0x08000000 | 0x80000) if enabled else (style & ~0x20 & ~0x08000000)
        put(h,-20,style)

class InputGuard:
    """Owns only synthetic key-downs, releases all on any unsafe state."""
    def __init__(self,bridge):
        import threading
        self.bridge=bridge;self.lock=threading.RLock()
        self.keys=set();self.target=None;self.stop_key="CTRL+ALT+F12";self.heartbeat=0.
        self.armed=False;self.error="";self.closed=False
        self.thread=threading.Thread(target=self._monitor,daemon=True);self.thread.start()
    def arm(self,target,stop_key):
        import time
        with self.lock:
            self.release()
            if self.keys: raise RuntimeError("Previous input release failed")
            self.target=target;self.stop_key=stop_key
            self.heartbeat=time.monotonic();self.error="";self.armed=True
    def pulse(self):
        import time
        with self.lock:self.heartbeat=time.monotonic()
    def output(self,key,down):
        import time
        with self.lock:
            if not down:
                self.release(key);return
            if not self.armed or not self.bridge.focused(self.target) or time.monotonic()-self.heartbeat>.4:
                self.disarm();raise RuntimeError("Input guard is not armed or game lost focus")
            if key in self.keys:return
            if self.bridge.key_pressed(key):
                self.disarm();raise RuntimeError("Mapped key is already physically held")
            # Claim before sending so even an unexpected failure gets a release attempt.
            self.keys.add(key)
            try:self.bridge.send(key,True)
            except Exception:
                self.disarm();raise
    def release(self,key=None):
        with self.lock:
            for k in list(self.keys if key is None else self.keys & {key}):
                try:self.bridge.send(k,False);self.keys.discard(k)
                except Exception as e:self.error=f"Key release failed: {e}";self.armed=False
    def disarm(self):
        with self.lock:self.armed=False;self.release()
    def _monitor(self):
        import time
        while not self.closed:
            try:
                with self.lock:
                    if self.armed:
                        why=""
                        if time.monotonic()-self.heartbeat>.4:why="Input watchdog: dashboard stalled"
                        elif not self.bridge.focused(self.target):why="Game lost focus"
                        elif self.bridge.key_pressed(self.stop_key):why="Emergency stop"
                        if why:self.error=why;self.disarm()
                    elif self.keys:self.release()
            except Exception as e:
                with self.lock:self.error=f"Input watchdog error: {e}";self.disarm()
            time.sleep(.025)
    def close(self):
        import time
        self.disarm()
        # A transient release failure is retried before the watchdog terminates.
        deadline=time.monotonic()+.3
        while self.keys and time.monotonic()<deadline:
            self.release();time.sleep(.025)
        self.closed=True;self.thread.join(timeout=.5)

class WindowsInstance:
    """One normal desktop instance per Windows logon session."""
    def __init__(self):
        self.handle=None;self.already_running=False
        if sys.platform!="win32":return
        self.kernel=C.WinDLL("kernel32",use_last_error=True)
        self.kernel.CreateMutexW.argtypes=[C.c_void_p,W.BOOL,W.LPCWSTR]
        self.kernel.CreateMutexW.restype=W.HANDLE
        self.kernel.CloseHandle.argtypes=[W.HANDLE]
        self.handle=self.kernel.CreateMutexW(None,False,r"Local\ViceCycle.Desktop.v1")
        if not self.handle:raise C.WinError(C.get_last_error())
        self.already_running=C.get_last_error()==183
    def close(self):
        if self.handle:self.kernel.CloseHandle(self.handle);self.handle=None
