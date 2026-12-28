"""Bounded color + binary STL transport. No import of projects or slicer settings."""
import struct

LIMIT = 84 * 16 + 50 * 150000 + 5 + 7 * 16


def encode(parts):
    raw = bytearray(b'FHC1')
    raw.append(len(parts))
    for color, mesh in parts:
        raw.extend(bytes.fromhex(color[1:]))
        raw.extend(struct.pack('<I', len(mesh)))
        raw.extend(mesh)
    return bytes(raw)


def decode(raw, mode):
    if len(raw) > LIMIT or raw[:4] != b'FHC1' or len(raw) < 5 or not 1 <= raw[4] <= 16:
        raise ValueError('Invalid plate')
    pos, triangles, parts = 5, 0, []
    for _ in range(raw[4]):
        if pos + 7 > len(raw):
            raise ValueError()
        color = '#' + raw[pos:pos + 3].hex().upper()
        length = struct.unpack_from('<I', raw, pos + 3)[0]
        pos += 7
        if length < 284 or pos + length > len(raw):
            raise ValueError()
        count = struct.unpack_from('<I', raw, pos + 80)[0]
        triangles += count
        if length != 84 + count * 50 or triangles > 150000:
            raise ValueError()
        parts.append((color, raw[pos:pos + length]))
        pos += length
    if pos != len(raw) or not ((mode == 'no-ams' and len(parts) == 1) or
                               (mode == 'ams' and 2 <= len({c for c, _ in parts}) <= 4)):
        raise ValueError()
    return parts
