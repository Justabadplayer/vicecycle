"""Opt-in, loopback-only position telemetry; never drives game inputs."""
from __future__ import annotations

from dataclasses import dataclass
import math
import socket
import struct
import sys
import time

PORT = 47616
PACKET = struct.Struct("<4sIIQfff")
STALE = 1.5
MAX_GAP = 2.0
MAX_SPEED = 35.0  # m/s, reject implausible discontinuities
EARTH_RADIUS = 6371008.8
# Fixed reference in the South Pacific, not a real GPS fix or map of Florida.
# Game x/east, y/north (assumed Cartesian axes; no real-world georeferencing).
VIRTUAL_ORIGIN = (-30.0, -140.0)


@dataclass(frozen=True)
class Position:
    pid: int
    tick_ms: int
    x: float
    y: float
    z: float
    received: float


def decode_packet(data, received, expected_pid, boot_ms=None):
    if len(data) != PACKET.size or not expected_pid:
        return None
    magic, version, pid, tick, x, y, z = PACKET.unpack(data)
    if magic != b"VCP1" or version != 1 or pid != expected_pid:
        return None
    if not all(math.isfinite(v) and abs(v) <= 100000 for v in (x, y, z)):
        return None
    if boot_ms is not None and not 0 <= boot_ms - tick <= STALE * 1000:
        return None
    return Position(pid, tick, x, y, z, received)


class TelemetryReceiver:
    def __init__(self):
        self.sock = None
        self.latest = None
        self.pid = None
        self.error = ""
        self.boot_clock = None
        if sys.platform == "win32":
            import ctypes
            self.boot_clock = ctypes.windll.kernel32.GetTickCount64
            self.boot_clock.restype = ctypes.c_uint64

    def open(self):
        if self.sock:
            return True
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            # No SO_REUSEADDR: fail closed if another program owns this port.
            if sys.platform == "win32":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(("127.0.0.1", PORT))
            sock.setblocking(False)
            self.sock = sock
            self.error = ""
            return True
        except OSError as exc:
            if 'sock' in locals():
                sock.close()
            self.error = str(exc)
            return False

    def poll(self, pid, now=None):
        now = time.monotonic() if now is None else now
        if pid != self.pid:
            self.latest = None
            self.pid = pid
        if not self.sock:
            return None
        # Bounded work per poll; drop stale, foreign and out-of-order packets.
        for _ in range(32):
            try:
                data, peer = self.sock.recvfrom(256)
            except BlockingIOError:
                break
            except OSError as exc:
                self.error = str(exc)
                self.close()
                return None
            if peer[0] != "127.0.0.1":
                continue
            p = decode_packet(data, now, pid, self.boot_clock() if self.boot_clock else None)
            if p and (not self.latest or p.tick_ms > self.latest.tick_ms):
                self.latest = p
        if self.latest and now - self.latest.received <= STALE:
            if self.boot_clock is None or self.boot_clock() - self.latest.tick_ms <= STALE * 1000:
                return self.latest
        return None

    def close(self):
        if self.sock:
            self.sock.close()
        self.sock = self.latest = self.pid = None


@dataclass(frozen=True)
class RoutePoint:
    x: float
    y: float
    z: float
    segment: int
    distance: float
    ascent: float
    speed: float | None


class RouteTracker:
    """Never bridge missing telemetry, time gaps, pauses, or implausible jumps."""
    def __init__(self):
        self.previous = None
        self.point = None
        self.distance = self.ascent = 0.0
        self.segment = 0
        self.elevation_reference = None
        self.moving = 0.0
        self.measured_time = 0.0

    def gap(self):
        self.previous = None
        self.point = None
        self.elevation_reference = None

    def update(self, p):
        if p is None:
            self.gap()
            return None
        old = self.previous
        if old and p.pid == old.pid and p.tick_ms == old.tick_ms:
            return self.point
        speed = None
        if old and p.pid == old.pid:
            dt = (p.tick_ms - old.tick_ms) / 1000
            dx, dy, dz = p.x - old.x, p.y - old.y, p.z - old.z
            length = math.hypot(dx, dy)
            if 0 < dt <= MAX_GAP and math.hypot(length, dz) <= MAX_SPEED * dt + 1:
                speed = length / dt * 3.6
                self.distance += length
                self.measured_time += dt
                if speed >= 1.0:
                    self.moving += dt
                # A 1 m deadband avoids accumulating tiny oscillations.
                if self.elevation_reference is not None:
                    change = p.z - self.elevation_reference
                    if abs(change) >= 1:
                        self.ascent += max(0, change)
                        self.elevation_reference = p.z
        if speed is None:
            self.segment += 1
            self.elevation_reference = p.z
        self.previous = p
        self.point = RoutePoint(p.x, p.y, p.z, self.segment,
                                self.distance, self.ascent, speed)
        return self.point


def virtual_coordinates(x, y):
    """Fixed local tangent projection: metre offsets -> virtual lat/lon.
    This preserves route shape/scale locally, NOT real geographic position.
    """
    lat0, lon0 = VIRTUAL_ORIGIN
    lat = lat0 + math.degrees(y / EARTH_RADIUS)
    lon = lon0 + math.degrees(x / (EARTH_RADIUS * math.cos(math.radians(lat0))))
    return lat, lon
