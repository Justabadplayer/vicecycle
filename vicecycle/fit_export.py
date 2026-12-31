"""Minimal Garmin FIT activity writer (protocol 1.0, standard activity fields).

No external runtime dependency. Tests decode the output with Garmin's official
SDK. Sensor-only exports have no position/altitude; experimental virtual exports
use a separate, coherent game-distance stream, never physical wheel distance.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import math
import os
import struct
import tempfile

from .telemetry import virtual_coordinates

FIT_EPOCH = datetime(1989, 12, 31, tzinfo=timezone.utc)
ENUM, U8, U16, S32, U32 = 0x00, 0x02, 0x84, 0x85, 0x86
TYPES = {ENUM: ("B", 1, 255), U8: ("B", 1, 255), U16: ("H", 2, 65535),
         S32: ("i", 4, 2147483647), U32: ("I", 4, 4294967295)}
CYCLING, INDOOR_CYCLING, VIRTUAL_ACTIVITY = 2, 6, 58
TIMER, START, STOP, STOP_ALL = 0, 0, 1, 4


def crc16(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc


def timestamp(value):
    return int((datetime.fromisoformat(value) - FIT_EPOCH).total_seconds())


def scaled(value, scale=1, offset=0):
    if value is None or not math.isfinite(value):
        return None
    return round((value + offset) * scale)


def speed(value):
    return scaled(value, 1000 / 3.6)


def semicircles(degrees):
    return scaled(degrees, 2**31 / 180)


class FitWriter:
    def __init__(self):
        self.data = bytearray()
        self.definitions = {}

    def message(self, local, global_id, fields):
        # (field num, base type, value or sequence); absent values encoded using
        # the protocol invalid sentinel, not zero/fake sensor readings.
        schema = tuple((num, kind, len(v) if isinstance(v, (list, tuple)) else 1)
                       for num, kind, v in fields)
        if self.definitions.get(local) != (global_id, schema):
            self.data.extend(struct.pack("<BBBHB", 0x40 | local, 0, 0, global_id, len(schema)))
            for num, kind, count in schema:
                self.data.extend((num, TYPES[kind][1] * count, kind))
            self.definitions[local] = global_id, schema
        self.data.append(local)
        for _, kind, val in fields:
            fmt, _, invalid = TYPES[kind]
            for item in val if isinstance(val, (list, tuple)) else (val,):
                minimum = -(2**31) if kind == S32 else 0
                if item is None or not minimum <= item < invalid:
                    item = invalid
                self.data.extend(struct.pack("<" + fmt, item))

    def bytes(self):
        header = struct.pack("<BBHI4s", 14, 0x10, 21225, len(self.data), b".FIT")
        header += struct.pack("<H", crc16(header))
        content = header + self.data
        return content + struct.pack("<H", crc16(content))


def has_virtual_route(samples):
    previous = None
    for sample in samples:
        segment = sample.get("route_segment")
        if segment is not None and sample.get("game_x") is not None and sample.get("game_y") is not None:
            if previous == segment:
                return True
            previous = segment
        else:
            previous = None
    return False


def build_fit(summary, samples, events, virtual=False):
    if not samples:
        raise ValueError("Workout has no recorded samples.")
    if virtual and (summary["simulated"] or not has_virtual_route(samples)):
        raise ValueError("No measured continuous virtual route to export.")
    start = timestamp(summary["started"])
    end = max(start, timestamp(summary["ended"] or samples[-1]["timestamp"]))
    timer = scaled(summary.get("duration"), 1000)
    elapsed = scaled(summary.get("elapsed_total"), 1000)
    if elapsed is None:
        elapsed = max(timer or 0, (end - start) * 1000)
    elapsed = max(timer or 0, elapsed)
    sub_sport = VIRTUAL_ACTIVITY if virtual else INDOOR_CYCLING
    distance = summary.get("virtual_distance" if virtual else "distance")
    if not virtual and not summary.get("speed_time") and not distance:
        distance = None
    avg_speed = summary.get("avg_game_speed" if virtual else "avg_speed")
    max_speed = summary.get("max_game_speed" if virtual else "max_speed")
    moving = summary.get("virtual_moving" if virtual else "moving_time")
    if not virtual and not summary.get("speed_time"):
        moving = None

    w = FitWriter()
    w.message(0, 0, [(0, ENUM, 4), (1, U16, 255), (2, U16, 0), (4, U32, start)])
    # Consolidate sub-second records because FIT timestamps have one-second
    # resolution. Keep the latest record; never add artificial seconds.
    records = {}
    for row in samples:
        ts = timestamp(row["timestamp"])
        if start <= ts <= end:
            records[ts] = row
    if not records:
        raise ValueError("Workout has no valid timestamped samples.")
    timeline = [(t, 1, "record", r) for t, r in records.items()]
    timeline.append((start, -2, "event", START))
    for event in events:
        t = timestamp(event["timestamp"])
        if start <= t <= end and event["state"] in ("pause", "resume"):
            # Timer transitions appear in original order for same-second events.
            timeline.append((t, 0, "event", STOP if event["state"] == "pause" else START))
    timeline.append((end, 2, "event", STOP_ALL))
    for ts, _, typ, val in sorted(timeline, key=lambda v: (v[0], v[1])):
        if typ == "event":
            w.message(1, 21, [(253, U32, ts), (0, ENUM, TIMER), (1, ENUM, val)])
            continue
        r = val
        fields = [(253, U32, ts), (3, U8, scaled(r.get("heart_bpm"))),
                  (4, U8, scaled(r.get("cadence_rpm")))]
        if virtual:
            x, y, z = r.get("game_x"), r.get("game_y"), r.get("game_z")
            lat, lon = virtual_coordinates(x, y) if x is not None and y is not None else (None, None)
            fields += [(0, S32, semicircles(lat)), (1, S32, semicircles(lon)),
                       (78, U32, scaled(z, 5, 500)), (73, U32, speed(r.get("game_speed_kmh"))),
                       (5, U32, scaled(r.get("virtual_distance_m"), 100))]
        else:
            fields += [(73, U32, speed(r.get("speed_kmh"))),
                       (5, U32, scaled(r.get("distance_m"), 100) if distance is not None else None)]
        w.message(2, 20, fields)

    common = [(254, U16, 0), (253, U32, end), (1, ENUM, STOP), (2, U32, start),
              (7, U32, elapsed), (8, U32, timer), (9, U32, scaled(distance, 100))]
    metrics = [speed(avg_speed), speed(max_speed), scaled(summary.get("avg_hr")),
               scaled(summary.get("max_hr")), scaled(summary.get("avg_cadence")),
               scaled(summary.get("max_cadence"))]
    lap = common + [(0, ENUM, 9), (25, ENUM, CYCLING), (39, ENUM, sub_sport),
                    (52, U32, scaled(moving, 1000)), (63, U8, scaled(summary.get("min_hr")))]
    session = common + [(0, ENUM, 8), (5, ENUM, CYCLING), (6, ENUM, sub_sport),
                        (25, U16, 0), (26, U16, 1), (59, U32, scaled(moving, 1000)),
                        (64, U8, scaled(summary.get("min_hr")))]
    for i, value in enumerate(metrics):
        lap.append((13+i, U16 if i<2 else U8, value))
        session.append((14+i, U16 if i<2 else U8, value))
    if virtual:
        lap.append((21, U16, scaled(summary.get("elevation_gain"))))
        session.append((22, U16, scaled(summary.get("elevation_gain"))))
    zones=summary.get("zones")
    if zones is not None and summary.get("hr_time"):
        values=[scaled(v,1000) for v in zones]
        lap.append((57, U32, values));session.append((65, U32, values))
    w.message(3, 19, lap)
    w.message(4, 18, session)
    w.message(5, 34, [(253, U32, end), (0, U32, timer), (1, U16, 1),
                      (2, ENUM, 0), (3, ENUM, 26), (4, ENUM, STOP)])
    return w.bytes()


def write_fit(path, summary, samples, events, virtual=False):
    data = build_fit(summary, samples, events, virtual)
    path = Path(path)
    fd, temp = tempfile.mkstemp(prefix="vicecycle-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
