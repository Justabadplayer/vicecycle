"""Small retained cycling HUD model and renderer-independent drawing layout."""
from __future__ import annotations
from dataclasses import dataclass
import math,re

WIDTH,HEIGHT=356,186
BG="#10191E"; PANEL="#1B282F"; TEXT="#F2F6F7"; SUB="#B2C2C8"; ACCENT="#7FF1CE"
ZONE_COLORS=("#8CA6C0","#4FCADF","#70D98B","#FFD572","#FF726F")
POSITIONS=("Custom","Top left","Top right","Bottom left","Bottom right")

@dataclass(frozen=True)
class Zone:
    label:str
    position:float|None
    color:str

def heart_zone(hr,maximum):
    """Five display bands (50/60/70/80/90% of configurable max HR)."""
    if hr is None or not math.isfinite(hr) or hr<=0:return Zone("UNAVAILABLE",None,SUB)
    if not math.isfinite(maximum) or maximum<=0:return Zone("UNAVAILABLE",None,SUB)
    pct=hr/maximum
    if pct<.5:return Zone("BELOW Z1",0.,ZONE_COLORS[0])
    index=sum(hr>=maximum*threshold/100 for threshold in (60,70,80,90))
    return Zone(f"Z{index+1}  ·  {pct*100:.0f}%",min(1.,max(0.,(pct-.5)*2)),ZONE_COLORS[index])

@dataclass(frozen=True)
class HudData:
    speed:str="—"
    speed_unit:str="km/h"
    cadence:str="—"
    heart:str="—"
    zone:Zone=Zone("UNAVAILABLE",None,SUB)
    elapsed:str="00:00:00"
    distance:str="0.00"
    distance_unit:str="km"
    status:str="NO REC"

def hud_data(reading,stats,config,recording=False,paused=False,testing=False):
    factor=.621371 if config.units=="mi" else 1.
    def val(v,decimals=0):
        return f"{v:.{decimals}f}" if v is not None and math.isfinite(v) else "—"
    sec=max(0,int(stats.get("duration",0))) if recording else 0
    status=("PAUSED" if paused else "REC") if recording else "NO REC"
    if testing:status="DEMO · "+status
    return HudData(val(reading.speed*factor if reading.speed is not None else None,1),
                   config.units+"/h",val(reading.cadence),val(reading.hr),heart_zone(reading.hr,config.hr_max),
                   f"{sec//3600:02}:{sec//60%60:02}:{sec%60:02}",
                   f"{stats.get('distance',0)*factor/1000:.2f}" if recording else "0.00",config.units,status)

def size_for(scale):
    return round(WIDTH*scale),round(HEIGHT*scale)

def geometry_position(geometry):
    """Read both legacy Tk geometry and signed native screen coordinates."""
    m=re.fullmatch(r"\d+x\d+([+-]\d+)([+-]\d+)",geometry)
    return (int(m[1]),int(m[2])) if m else (40,40)

def geometry_string(x,y,w,h):return f"{w}x{h}{x:+d}{y:+d}"

def placement(config,workarea,virtual_area=None):
    """Corner presets use the game monitor; custom positions use virtual desktop."""
    w,h=size_for(config.overlay_scale)
    left,top,right,bottom=workarea
    if config.overlay_position=="Custom":
        x,y=geometry_position(config.overlay_geometry)
        l,t,r,b=virtual_area or workarea
        # Keep the grip and header reachable following monitor removal.
        x=max(l,min(x,r-w));y=max(t,min(y,b-h))
    else:
        x=right-w-18 if config.overlay_position.endswith("right") else left+18
        y=bottom-h-18 if config.overlay_position.startswith("Bottom") else top+18
    return x,y,w,h

def resized_scale(start_width,dx):
    return round(max(.75,min(2.5,(start_width+dx)/WIDTH)),2)

def layout(data:HudData,editable=False):
    """Primitive list shared by Tk preview and native Win32 GDI."""
    out=[]
    def box(x,y,w,h,color):out.append(("rect",x,y,w,h,color))
    def label(x,y,w,h,text,size,color=TEXT,bold=False,align="left"):
        out.append(("text",x,y,w,h,text,size,color,bold,align))
    box(0,0,WIDTH,HEIGHT,BG)
    box(0,0,WIDTH,3,ACCENT)
    # Three primary sensor columns, no fake power or other metrics.
    for x,w,title,value,unit,color,sz in [
        (12,133,"SPEED",data.speed,data.speed_unit,ACCENT,37),
        (157,86,"CADENCE",data.cadence,"RPM",TEXT,32),
        (255,89,"HEART RATE",data.heart,"BPM",data.zone.color if data.heart!="—" else TEXT,32)]:
        label(x,9,w,15,title,11,SUB,True)
        label(x,25,w,38,value,sz,color,True)
        label(x,65,w,13,unit.upper(),10,SUB,True)
    box(145,12,1,64,"#31434A");box(245,12,1,64,"#31434A")
    box(0,83,WIDTH,53,PANEL)
    label(12,87,160,15,"HEART RATE ZONE",10,SUB,True)
    label(172,87,172,15,data.zone.label,11,data.zone.color,True,"right")
    bx,by,bw,bh=12,105,332,10
    for i,c in enumerate(ZONE_COLORS):
        x=bx+round(i*bw/5);right=bx+round((i+1)*bw/5)
        box(x,by,right-x-2,bh,c)
        label(x,117,right-x-2,14,f"Z{i+1}",10,SUB,True,"center")
    if data.zone.position is not None:
        x=bx+round(data.zone.position*(bw-3))
        box(x-3,by-3,7,16,BG);box(x-1,by-2,3,14,TEXT)
    box(172,146,1,27,"#31434A")
    label(12,139,151,14,"ELAPSED  ·  "+data.status,9,SUB,True)
    label(12,153,155,29,data.elapsed,24,TEXT,True)
    label(187,139,155,14,"DISTANCE",10,SUB,True)
    label(187,153,113,29,data.distance,24,TEXT,True)
    label(304,158,36,22,data.distance_unit.upper(),11,SUB,True)
    if editable:
        # Resize handle in non-click-through mode.
        for i in range(3):box(345+i*3,179-i*3,2,5+i*3,SUB)
    return out
