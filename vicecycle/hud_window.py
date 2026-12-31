"""Native non-activating Windows overlay; Tk preview on non-Windows hosts.

The HUD never calls focus/activation APIs on Windows. It is an independent
layered tool window, not a game hook and not an input device.
"""
from __future__ import annotations
import ctypes as C
from ctypes import wintypes as W
import sys
from .hud import HudData, WIDTH, HEIGHT, layout, placement, resized_scale, size_for, geometry_string

def colorref(rgb):
    return int(rgb[1:3],16) | int(rgb[3:5],16)<<8 | int(rgb[5:7],16)<<16

class NativeHud:
    # WS_EX_NOACTIVATE, TOOLWINDOW, LAYERED, TOPMOST, optional TRANSPARENT
    BASE_EX=0x08000000 | 0x80 | 0x80000 | 0x8
    def __init__(self,root,config,target,changed):
        self.config=config;self.changed=changed;self.data=HudData()
        self.error=None;self.drag=None;self.hwnd=None;self.closed=False
        self.brushes={};self.fonts={}
        self.u=C.WinDLL("user32",use_last_error=True)
        self.g=C.WinDLL("gdi32",use_last_error=True)
        self.k=C.WinDLL("kernel32",use_last_error=True)
        self._bind()
        self.instance=self.k.GetModuleHandleW(None)
        self.class_name=f"ViceCycleHUD_{id(self):x}"
        self.proc=self.WNDPROC(self._wndproc)
        wc=self.WNDCLASSW(0,self.proc,0,0,self.instance,None,None,None,None,self.class_name)
        if not self.u.RegisterClassW(C.byref(wc)):raise C.WinError(C.get_last_error())
        try:
            ex=self.BASE_EX | (0x20 if config.overlay_clickthrough else 0)
            x,y,w,h=self._place(config,target)
            self.hwnd=self.u.CreateWindowExW(ex,self.class_name,"ViceCycle cycling HUD",0x80000000,
                                             x,y,w,h,None,None,self.instance,None)
            if not self.hwnd:raise C.WinError(C.get_last_error())
            self.apply(config,target)
            # Never use Tk deiconify or SetForegroundWindow here.
            self.u.ShowWindow(self.hwnd,4)  # SW_SHOWNOACTIVATE
            self._position(x,y,w,h,show=True)
        except BaseException:
            self.destroy()
            raise
    def _bind(self):
        H=W.HANDLE; I=C.c_int; U=W.UINT; D=W.DWORD; B=W.BOOL
        P=C.c_void_p; R=C.POINTER(W.RECT)
        self.WNDPROC=C.WINFUNCTYPE(C.c_ssize_t,W.HWND,U,W.WPARAM,W.LPARAM)
        class WC(C.Structure):
            _fields_=[("style",U),("lpfnWndProc",self.WNDPROC),("cbClsExtra",I),("cbWndExtra",I),
                      ("hInstance",H),("hIcon",H),("hCursor",H),("hbrBackground",H),
                      ("lpszMenuName",W.LPCWSTR),("lpszClassName",W.LPCWSTR)]
        self.WNDCLASSW=WC
        class PAINT(C.Structure):
            _fields_=[("hdc",H),("fErase",B),("rcPaint",W.RECT),("fRestore",B),
                      ("fIncUpdate",B),("rgbReserved",C.c_byte*32)]
        self.PAINT=PAINT
        class MONITOR(C.Structure):
            _fields_=[("cbSize",D),("rcMonitor",W.RECT),("rcWork",W.RECT),("dwFlags",D)]
        self.MONITOR=MONITOR
        def bind(dll,name,result,*args):
            f=getattr(dll,name);f.restype=result;f.argtypes=list(args)
        bind(self.k,"GetModuleHandleW",H,W.LPCWSTR)
        bind(self.u,"RegisterClassW",W.ATOM,C.POINTER(WC))
        bind(self.u,"UnregisterClassW",B,W.LPCWSTR,H)
        bind(self.u,"CreateWindowExW",W.HWND,D,W.LPCWSTR,W.LPCWSTR,D,I,I,I,I,W.HWND,H,H,P)
        bind(self.u,"DefWindowProcW",C.c_ssize_t,W.HWND,U,W.WPARAM,W.LPARAM)
        bind(self.u,"DestroyWindow",B,W.HWND)
        bind(self.u,"ShowWindow",B,W.HWND,I)
        bind(self.u,"SetWindowPos",B,W.HWND,W.HWND,I,I,I,I,U)
        bind(self.u,"GetWindowLongPtrW",C.c_ssize_t,W.HWND,I)
        bind(self.u,"SetWindowLongPtrW",C.c_ssize_t,W.HWND,I,C.c_ssize_t)
        bind(self.u,"SetLayeredWindowAttributes",B,W.HWND,D,W.BYTE,D)
        bind(self.u,"GetWindowRect",B,W.HWND,R)
        bind(self.u,"GetClientRect",B,W.HWND,R)
        bind(self.u,"GetCursorPos",B,C.POINTER(W.POINT))
        bind(self.u,"SetCapture",W.HWND,W.HWND)
        bind(self.u,"ReleaseCapture",B)
        bind(self.u,"MonitorFromWindow",H,W.HWND,D)
        bind(self.u,"GetMonitorInfoW",B,H,C.POINTER(MONITOR))
        bind(self.u,"GetSystemMetrics",I,I)
        bind(self.u,"BeginPaint",H,W.HWND,C.POINTER(PAINT))
        bind(self.u,"EndPaint",B,W.HWND,C.POINTER(PAINT))
        bind(self.u,"InvalidateRect",B,W.HWND,R,B)
        bind(self.u,"UpdateWindow",B,W.HWND)
        bind(self.u,"FillRect",I,H,R,H)
        bind(self.u,"DrawTextW",I,H,W.LPCWSTR,I,R,U)
        bind(self.u,"GetForegroundWindow",W.HWND)
        bind(self.u,"IsWindowVisible",B,W.HWND)
        bind(self.u,"SendMessageW",C.c_ssize_t,W.HWND,U,W.WPARAM,W.LPARAM)
        bind(self.g,"CreateCompatibleDC",H,H)
        bind(self.g,"CreateCompatibleBitmap",H,H,I,I)
        bind(self.g,"SelectObject",H,H,H)
        bind(self.g,"DeleteObject",B,H)
        bind(self.g,"DeleteDC",B,H)
        bind(self.g,"BitBlt",B,H,I,I,I,I,H,I,I,D)
        bind(self.g,"CreateSolidBrush",H,D)
        bind(self.g,"SetTextColor",D,H,D)
        bind(self.g,"SetBkMode",I,H,I)
        bind(self.g,"CreateFontW",H,I,I,I,I,I,D,D,D,D,D,D,D,D,W.LPCWSTR)
    def _place(self,c,target):
        # Coordinates are in the same native DPI coordinate space as the window.
        monitor=self.u.MonitorFromWindow(getattr(target,"handle",None),2)
        info=self.MONITOR();info.cbSize=C.sizeof(info)
        if monitor and self.u.GetMonitorInfoW(monitor,C.byref(info)):
            a=info.rcWork;work=(a.left,a.top,a.right,a.bottom)
        else:work=(0,0,self.u.GetSystemMetrics(0),self.u.GetSystemMetrics(1))
        x,y=self.u.GetSystemMetrics(76),self.u.GetSystemMetrics(77)
        virtual=(x,y,x+self.u.GetSystemMetrics(78),y+self.u.GetSystemMetrics(79))
        return placement(c,work,virtual)
    def _position(self,x,y,w,h,show=False):
        # HWND_TOPMOST, SWP_NOACTIVATE | optionally SWP_SHOWWINDOW.
        if not self.u.SetWindowPos(self.hwnd,W.HWND(-1),x,y,w,h,0x10 | (0x40 if show else 0)):
            raise C.WinError(C.get_last_error())
    def apply(self,config,target=None):
        self.config=config
        style=self.u.GetWindowLongPtrW(self.hwnd,-20)
        updated=(style | self.BASE_EX)
        updated=(updated | 0x20) if config.overlay_clickthrough else (updated & ~0x20)
        if updated!=style:
            C.set_last_error(0)
            result=self.u.SetWindowLongPtrW(self.hwnd,-20,updated)
            if result==0 and C.get_last_error():raise C.WinError(C.get_last_error())
        if not self.u.SetLayeredWindowAttributes(self.hwnd,0,round(config.overlay_opacity*255),2):
            raise C.WinError(C.get_last_error())
        self._position(*self._place(config,target))
        self.u.InvalidateRect(self.hwnd,None,False)
    def render(self,data):
        if self.error:raise RuntimeError(f"HUD window: {self.error}")
        if data!=self.data:
            self.data=data;self.u.InvalidateRect(self.hwnd,None,False)
    def geometry(self):
        x,y,w,h=self.rect()
        return geometry_string(x,y,w,h)
    def rect(self):
        r=W.RECT()
        if not self.u.GetWindowRect(self.hwnd,C.byref(r)):raise C.WinError(C.get_last_error())
        return r.left,r.top,r.right-r.left,r.bottom-r.top
    def foreground(self):return self.u.GetForegroundWindow()
    def _point(self):
        p=W.POINT();self.u.GetCursorPos(C.byref(p));return p.x,p.y
    def _wndproc(self,h,msg,wp,lp):
        try:
            if msg==0x21:return 3 # WM_MOUSEACTIVATE: MA_NOACTIVATE, no focus
            if msg==0x84:return -1 if self.config.overlay_clickthrough else 1  # WM_NCHITTEST
            if msg==0x14:return 1 # WM_ERASEBKGND; double-buffered paint
            if msg==0x0f:
                self._paint(h);return 0
            if msg==0x05:
                self.u.InvalidateRect(h,None,False)
            if msg==0x201 and not self.config.overlay_clickthrough: # left button
                px,py=self._point();x,y,w,hh=self.rect()
                resize=px>=x+w-max(14,round(17*w/WIDTH)) and py>=y+hh-max(14,round(17*w/WIDTH))
                self.drag=(px,py,x,y,w,hh,resize)
                self.u.SetCapture(h);return 0
            if msg==0x200 and self.drag:
                sx,sy,x,y,w,hh,resize=self.drag;px,py=self._point()
                if resize:
                    nw,nh=size_for(resized_scale(w,px-sx));self._position(x,y,nw,nh)
                else:self._position(x+px-sx,y+py-sy,w,hh)
                return 0
            if msg in (0x202,0x215) and self.drag: # up or capture lost
                self.drag=None
                if msg==0x202:self.u.ReleaseCapture()
                x,y,w,hh=self.rect()
                self.changed(geometry_string(x,y,w,hh),resized_scale(w,0))
                return 0
            if msg==0x0010:return 0 # visibility is controlled by app/hotkey
        except Exception as e:
            self.error=str(e)
        return self.u.DefWindowProcW(h,msg,wp,lp)
    def _brush(self,color):
        if color not in self.brushes:
            brush=self.g.CreateSolidBrush(colorref(color))
            if not brush:raise RuntimeError("CreateSolidBrush failed")
            self.brushes[color]=brush
        return self.brushes[color]
    def _font(self,size,bold):
        key=size,bold
        if key not in self.fonts:
            font=self.g.CreateFontW(-size,0,0,0,700 if bold else 400,0,0,0,1,0,0,5,0,"Segoe UI")
            if not font:raise RuntimeError("CreateFontW failed")
            # Bound cache even during continuous drag-resize.
            if len(self.fonts)>160:
                for f in self.fonts.values():self.g.DeleteObject(f)
                self.fonts.clear()
            self.fonts[key]=font
        return self.fonts[key]
    def _paint(self,h):
        ps=self.PAINT();dc=self.u.BeginPaint(h,C.byref(ps))
        mem=bmp=oldbmp=None
        try:
            rc=W.RECT();self.u.GetClientRect(h,C.byref(rc))
            w,hh=rc.right,rc.bottom
            if w<=0 or hh<=0 or not dc:return
            mem=self.g.CreateCompatibleDC(dc);bmp=self.g.CreateCompatibleBitmap(dc,w,hh)
            if not mem or not bmp:raise RuntimeError("HUD drawing buffer unavailable")
            oldbmp=self.g.SelectObject(mem,bmp)
            sx,sy=w/WIDTH,hh/HEIGHT
            self.g.SetBkMode(mem,1)
            for item in layout(self.data,not self.config.overlay_clickthrough):
                typ,x,y,bw,bh,*rest=item
                r=W.RECT(round(x*sx),round(y*sy),round((x+bw)*sx),round((y+bh)*sy))
                if typ=="rect":self.u.FillRect(mem,C.byref(r),self._brush(rest[0]))
                else:
                    text,size,color,bold,align=rest
                    font=self._font(max(8,round(size*sy)),bold);oldfont=self.g.SelectObject(mem,font)
                    try:
                        self.g.SetTextColor(mem,colorref(color))
                        flags=0x20|0x4|0x800 | {"left":0,"center":1,"right":2}[align] # SINGLELINE, VCENTER, NOPREFIX
                        self.u.DrawTextW(mem,text,-1,C.byref(r),flags)
                    finally:self.g.SelectObject(mem,oldfont)
            self.g.BitBlt(dc,0,0,w,hh,mem,0,0,0x00CC0020)
        finally:
            if mem and oldbmp:self.g.SelectObject(mem,oldbmp)
            if bmp:self.g.DeleteObject(bmp)
            if mem:self.g.DeleteDC(mem)
            self.u.EndPaint(h,C.byref(ps))
    def destroy(self):
        if self.closed:return
        self.closed=True
        if self.hwnd:self.u.DestroyWindow(self.hwnd);self.hwnd=None
        for obj in list(self.brushes.values())+list(self.fonts.values()):self.g.DeleteObject(obj)
        self.brushes.clear();self.fonts.clear()
        self.u.UnregisterClassW(self.class_name,self.instance)

class TkHud:
    """Only a development preview; Windows uses the native non-activating window."""
    def __init__(self,root,config,target,changed):
        import tkinter as tk
        self.root=root;self.changed=changed;self.data=HudData();self.config=config;self.drag=None
        self.win=tk.Toplevel(root);self.win.withdraw();self.win.overrideredirect(True)
        self.canvas=tk.Canvas(self.win,highlightthickness=0,borderwidth=0,bg="#10191e")
        self.canvas.pack(fill="both",expand=True)
        self.win.attributes("-topmost",True)
        self.canvas.bind("<Configure>",lambda e:self._draw())
        self.canvas.bind("<ButtonPress-1>",self._down)
        self.canvas.bind("<B1-Motion>",self._move)
        self.canvas.bind("<ButtonRelease-1>",self._up)
        self.apply(config,target);self.win.deiconify()
    def apply(self,config,target=None):
        self.config=config
        x,y,w,h=placement(config,(0,0,self.root.winfo_screenwidth(),self.root.winfo_screenheight()))
        self.win.geometry(geometry_string(x,y,w,h))
        self.win.attributes("-alpha",config.overlay_opacity);self._draw()
    def render(self,data):
        if data!=self.data:self.data=data;self._draw()
    def _draw(self):
        w,h=self.canvas.winfo_width(),self.canvas.winfo_height()
        if w<10 or h<10:return
        sx,sy=w/WIDTH,h/HEIGHT;self.canvas.delete("all")
        for item in layout(self.data,not self.config.overlay_clickthrough):
            typ,x,y,bw,bh,*rest=item
            if typ=="rect":self.canvas.create_rectangle(x*sx,y*sy,(x+bw)*sx,(y+bh)*sy,fill=rest[0],outline="")
            else:
                text,size,c,bold,align=rest
                self.canvas.create_text((x+({"left":0,"center":bw/2,"right":bw}[align]))*sx,(y+bh/2)*sy,
                   text=text,fill=c,font=("DejaVu Sans",-max(8,round(size*sy)),"bold" if bold else "normal"),
                   anchor={"left":"w","center":"center","right":"e"}[align])
    def geometry(self):return geometry_string(self.win.winfo_x(),self.win.winfo_y(),self.win.winfo_width(),self.win.winfo_height())
    def _down(self,e):
        if self.config.overlay_clickthrough:return
        w,h=self.win.winfo_width(),self.win.winfo_height()
        self.drag=(e.x_root,e.y_root,self.win.winfo_x(),self.win.winfo_y(),w,h,e.x>w-18 and e.y>h-18)
    def _move(self,e):
        if not self.drag:return
        sx,sy,x,y,w,h,resize=self.drag
        if resize:w,h=size_for(resized_scale(w,e.x_root-sx))
        else:x+=e.x_root-sx;y+=e.y_root-sy
        self.win.geometry(geometry_string(x,y,w,h))
    def _up(self,e):
        if self.drag:
            self.drag=None;self.changed(self.geometry(),resized_scale(self.win.winfo_width(),0))
    def destroy(self):self.win.destroy()

def create_hud(root,config,target,changed):
    return NativeHud(root,config,target,changed) if sys.platform=="win32" else TkHud(root,config,target,changed)
