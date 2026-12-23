"""Builds tiny FIT files, so the tests need no real recording."""

import io
import struct
import zipfile
from datetime import UTC, datetime

from fitdecode.utils import compute_crc

FIT_EPOCH = datetime(1989, 12, 31, tzinfo=UTC)
START = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)

# Field number, size, FIT base type, struct format, scale.
RECORD = {
    "timestamp": (253, 4, 0x86, "I", 1),
    "distance": (5, 4, 0x86, "I", 100),
    "speed": (6, 2, 0x84, "H", 1000),
    "heart_rate": (3, 1, 0x02, "B", 1),
    "cadence": (4, 1, 0x02, "B", 1),
}
LAP = {
    "start_time": (2, 4, 0x86, "I", 1),
    "total_timer_time": (8, 4, 0x86, "I", 1000),
    "total_distance": (9, 4, 0x86, "I", 100),
    "avg_speed": (13, 2, 0x84, "H", 1000),
    "avg_heart_rate": (15, 1, 0x02, "B", 1),
}


def seconds(offset: int) -> int:
    return int((START - FIT_EPOCH).total_seconds()) + offset


def _messages(local: int, number: int, layout: dict, rows: list[dict]) -> bytes:
    definition = struct.pack("<BBBHB", 0x40 | local, 0, 0, number, len(layout))
    for field, size, base_type, _, _ in layout.values():
        definition += struct.pack("BBB", field, size, base_type)
    data = b""
    for row in rows:
        data += bytes([local])
        for name, (_, _, _, code, scale) in layout.items():
            data += struct.pack(f"<{code}", round(row[name] * scale))
    return definition + data


def fit_file(records: list[dict], laps: list[dict]) -> bytes:
    body = _messages(0, 20, RECORD, records) + _messages(1, 19, LAP, laps)
    header = struct.pack("<BBHI4s", 14, 0x20, 2100, len(body), b".FIT")
    header += struct.pack("<H", compute_crc(header))
    content = header + body
    return content + struct.pack("<H", compute_crc(content))


def archive(*entries: tuple[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as files:
        for name, content in entries:
            files.writestr(name, content)
    return buffer.getvalue()


def run_file(duration: int = 600) -> bytes:
    """A run at 3 m/s with two laps of equal length."""
    records = [
        {
            "timestamp": seconds(offset),
            "distance": offset * 3,
            "speed": 3,
            "heart_rate": 140 if offset < duration / 2 else 160,
            "cadence": 80,
        }
        for offset in range(duration)
    ]
    half = duration // 2
    laps = [
        {
            "start_time": seconds(start),
            "total_timer_time": half,
            "total_distance": half * 3,
            "avg_speed": 3,
            "avg_heart_rate": heart_rate,
        }
        for start, heart_rate in ((0, 140), (half, 160))
    ]
    return fit_file(records, laps)
