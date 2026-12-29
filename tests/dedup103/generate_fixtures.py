#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build wholly synthetic 0x0103 metadata; no volume or real file data needed."""
import struct
import uuid
import zlib
from pathlib import Path

GUID = uuid.UUID("11111111-2222-4333-8444-555555555555")
SINGLE_SIZE = 0x1357900
MULTI_SIZE = 0x110000000
SINGLE_ID = 0x101
MULTI_IDS = (0x201, 0x302, 0x203, 0x304, 0x205)

def chunk(magic, fields):
    table = bytearray()
    data = bytearray()
    cursor = 16 + 8 * len(fields)
    for typ, value in fields:
        if typ == 0:
            assert not value
            table += bytes(8)
        else:
            table += struct.pack("<HHI", typ, len(value), cursor)
            data += value
            cursor += len(value)
    inner = struct.pack("<IHH", cursor, 0, len(fields)) + table + data
    return magic + struct.pack("<I", zlib.crc32(inner)) + inner

def fixture(single):
    size = SINGLE_SIZE if single else MULTI_SIZE
    ids = (SINGLE_ID,) if single else MULTI_IDS
    streams = [0x10000 + (i % 2)*0x10000 for i in range(len(ids))]
    entries = bytearray()
    for i, seq in enumerate(ids):
        begin = i * 0x40000000
        end = min(size, (i+1)*0x40000000)
        # 64-byte stream descriptor: sequence, stream, address, opaque
        # fields, SMAP length, opaque fields, file end and start.
        entries += struct.pack("<12IQQ", seq, streams[i], 0x1000*(i+1),
                               0, 0, 0, 72, 0, 0, 0, 0, 0, end, begin)
    ddrp = chunk(b"DdRp", [(10, struct.pack("<I", 1)),
                           (14, struct.pack("<II", ids[0], streams[0])),
                           (13, entries)])
    rbrp = chunk(b"RbRp", [(10, bytes(4)), (9, bytes(4)), (9, bytes(4)),
                           (6, bytes(8)), (6, bytes(8)), (12, bytes(16)),
                           (0, b""), (0, b"")])
    ferp = chunk(b"FeRp", [(10, struct.pack("<I", 1)), (10, bytes(4)),
                           (12, GUID.bytes_le), (11, bytes(8)),
                           (6, struct.pack("<Q", size)), (5, bytes(4)),
                           (9, bytes(4)), (13, rbrp), (13, ddrp)])
    body = struct.pack("<HH", 0x0103, len(ferp)+8) + ferp
    payload = body + struct.pack("<I", zlib.crc32(body))
    return struct.pack("<IHH", 0x80000013, len(payload), 0) + payload

def write_fixtures(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    paths = [directory / "single-segment.reparse.bin",
             directory / "multi-segment.reparse.bin"]
    for single, path in zip((True, False), paths):
        path.write_bytes(fixture(single))
    return paths
