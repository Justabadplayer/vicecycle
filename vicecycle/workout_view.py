"""Dependency-free route and completed-workout visuals."""
from __future__ import annotations

import math
import tkinter as tk

from .hud import ZONE_COLORS

BG="#111719"; PANEL="#192225"; GRID="#314143"; TEXT="#edf2f1"; SUB="#9caeae"; GREEN="#9ee17e"


def _segments(items, limit=1800):
    """Bound render cost without ever joining disconnected segments."""
    groups=[]
    current=[];last=None
    for x,y,segment in items:
        if segment is None:
            if current:groups.append(current)
            current=[];last=None;continue
        if segment!=last and current:
            groups.append(current);current=[]
        current.append((x,y));last=segment
    if current:groups.append(current)
    stride=max(1,math.ceil(sum(map(len,groups))/limit))
    return [g[::stride]+([g[-1]] if (len(g)-1)%stride else []) for g in groups]


def draw_route(canvas,points):
    canvas.delete("all")
    w=max(2,canvas.winfo_width());h=max(2,canvas.winfo_height())
    for x in range(22,w,40):canvas.create_line(x,0,x,h,fill=GRID)
    for y in range(22,h,40):canvas.create_line(0,y,w,y,fill=GRID)
    groups=_segments(points)
    if not groups:
        canvas.create_text(w/2,h/2,text="No measured route yet",fill=SUB,font=("Segoe UI",12))
        return
    flat=[p for group in groups for p in group]
    xs,ys=zip(*flat);xmin,xmax=min(xs),max(xs);ymin,ymax=min(ys),max(ys)
    spanx=max(5,xmax-xmin);spany=max(5,ymax-ymin)
    scale=max(.0001,min(max(1,w-70)/spanx,max(1,h-70)/spany))
    cx=(xmin+xmax)/2;cy=(ymin+ymax)/2
    def project(p):return (w/2+(p[0]-cx)*scale,h/2-(p[1]-cy)*scale)
    for group in groups:
        projected=[project(p) for p in group]
        if len(projected)>1:
            canvas.create_line(*[v for p in projected for v in p],fill=GREEN,width=2.7,joinstyle="round")
        else:
            x,y=projected[0];canvas.create_oval(x-2,y-2,x+2,y+2,fill=GREEN,outline="")
    for point,color in ((flat[0],"#b3c4c4"),(flat[-1],GREEN)):
        x,y=project(point);canvas.create_oval(x-5,y-5,x+5,y+5,fill=color,outline=BG,width=2)
    # Distance reference, not an invented road or geographic basemap.
    metres=10**math.floor(math.log10(max(1,80/scale)))
    canvas.create_line(16,h-20,16+metres*scale,h-20,fill=SUB,width=2)
    canvas.create_text(16,h-29,text=f"{metres:g} m",anchor="sw",fill=SUB,font=("Segoe UI",8))
    canvas.create_text(w-12,12,text="VIRTUAL  ·  GAME X/Y",anchor="ne",fill=SUB,font=("Segoe UI",8,"bold"))


def draw_graph(canvas,samples,key,color,unit,factor=1):
    canvas.delete("all")
    w=max(2,canvas.winfo_width());h=max(2,canvas.winfo_height())
    def elapsed(r):return r.get("wall_elapsed") if r.get("wall_elapsed") is not None else r["elapsed"]
    valid=[(elapsed(r),r[key]*factor) for r in samples if r.get(key) is not None]
    if not valid:
        canvas.create_text(w/2,h/2,text="Unavailable",fill=SUB,font=("Segoe UI",10));return
    end=max(1,max(elapsed(r) for r in samples))
    lo=min(v for _,v in valid);hi=max(v for _,v in valid)
    min_span={"speed_kmh":5*factor,"cadence_rpm":10,"heart_bpm":10,"game_z":5}.get(key,5)
    if hi-lo<min_span:
        middle=(hi+lo)/2;lo=middle-min_span/2;hi=middle+min_span/2
        if key!="game_z" and lo<0:lo=0;hi=max(hi,min_span)
    left=42;right=max(left+1,w-10);top=12;bottom=max(top+1,h-23)
    for i in range(3):
        y=top+(bottom-top)*i/2;val=hi-(hi-lo)*i/2
        canvas.create_line(left,y,right,y,fill=GRID)
        canvas.create_text(left-5,y,text=f"{val:.1f}" if hi-lo<10 else f"{val:.0f}",fill=SUB,anchor="e",font=("Segoe UI",8))
    canvas.create_text(left,bottom+8,text="0",fill=SUB,anchor="nw",font=("Segoe UI",8))
    canvas.create_text(right,bottom+8,text=f"{int(end)//60}:{int(end)%60:02}",fill=SUB,anchor="ne",font=("Segoe UI",8))
    # Break on missing readings and pauses; no interpolation across gaps.
    groups=[];current=[];last=None;segment=None
    for r in samples:
        t=elapsed(r);v=r.get(key)
        route_segment=r.get("route_segment") if key=="game_z" else None
        if v is None or (last is not None and t-last>3.0) or (key=="game_z" and segment!=route_segment):
            if current:groups.append(current)
            current=[]
        if v is not None:
            current.append((left+(right-left)*t/end,bottom-(bottom-top)*(v*factor-lo)/(hi-lo)))
        last=t;segment=route_segment
    if current:groups.append(current)
    stride=max(1,math.ceil(len(valid)/1800))
    for group in groups:
        group=group[::stride]+([group[-1]] if (len(group)-1)%stride else [])
        if len(group)>1:canvas.create_line(*[v for p in group for v in p],fill=color,width=2,joinstyle="round")
        else:
            x,y=group[0];canvas.create_oval(x-2,y-2,x+2,y+2,fill=color,outline="")



def draw_zones(canvas,zones):
    canvas.delete("all");w=max(2,canvas.winfo_width());h=max(2,canvas.winfo_height())
    if not zones or not sum(zones):
        canvas.create_text(w/2,h/2,text="No heart rate zone data",fill=SUB);return
    total=sum(zones)
    colors=(SUB,*ZONE_COLORS)
    x=8;bar=max(1,w-16)
    for i,(seconds,color) in enumerate(zip(zones,colors)):
        size=bar*seconds/total
        if size>0:canvas.create_rectangle(x,8,x+size,25,fill=color,outline=PANEL)
        x+=size
    for i,(seconds,color) in enumerate(zip(zones,colors)):
        x=8+(w-16)*(i+.5)/6
        canvas.create_text(x,38,text="<Z1" if i==0 else f"Z{i}",fill=color,font=("Segoe UI",8,"bold"))
        canvas.create_text(x,53,text=f"{seconds/total:.0%}",fill=TEXT,font=("Segoe UI",8))
