"""Editable parts catalog. Each object still gets its own single-filament plate."""
import io
import zipfile

from color_solids import MAX_PARTS
from print_exports import MAX_FILE, bad, pack_3mf
from print_previews import bounds

GAP_MM = 6


def _rows(boxes, columns):
    """Place in plate order with a gap between adjacent bounding boxes."""
    positions = []
    width = height = 0
    for start in range(0, len(boxes), columns):
        x = row_height = 0
        for low, high in boxes[start:start + columns]:
            positions.append((x, height))
            x += high[0] - low[0] + GAP_MM
            row_height = max(row_height, high[1] - low[1])
        width = max(width, x - GAP_MM)
        height += row_height + GAP_MM
    height -= GAP_MM
    return (max(width, height), width * height), positions


def layout(parts):
    """Lay out verified color_solids.build output by translation only, in mm.

    Pick a compact row count, even when the catalog would exceed one bed.
    Geometry and object order match the individually sliced plates.
    """
    if not 1 <= len(parts) <= MAX_PARTS:
        bad('Choose between 1 and 16 parts for the No-AMS catalog.')
    boxes = [bounds(vertices) for _, vertices, _ in parts]
    _, positions = min(_rows(boxes, n) for n in range(1, len(parts) + 1))
    placed, names = [], []
    for n, ((color, vertices, faces), (low, _), (x, y)) in enumerate(zip(parts, boxes, positions), 1):
        names.append(f'Part {n:03d} {color}')
        translated = [(a - low[0] + x, b - low[1] + y, c - low[2]) for a, b, c in vertices]
        placed.append((color, translated, faces))

    # Normalize ZIP timestamps so identical review and download bytes hash alike.
    result = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(pack_3mf(placed, names=names))) as source, zipfile.ZipFile(result, 'w') as out:
        for name in source.namelist():
            out.writestr(zipfile.ZipInfo(name), source.read(name), compress_type=zipfile.ZIP_DEFLATED)
    if result.tell() > MAX_FILE:
        bad('The No-AMS catalog exceeds the download limit. Simplify a copy first.')
    return result.getvalue()
