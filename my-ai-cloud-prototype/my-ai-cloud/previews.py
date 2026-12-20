"""Explicit owner-attached GLB previews; no provider calls or client file paths."""
import struct
from common import Problem, strict_json, identifier

MAX_PREVIEW = 32 * 1024 * 1024
MAX_JSON = 2 * 1024 * 1024


def validate_glb(raw):
    """Bound and check the container, reject external dependencies/extensions.
    Geometry and rendering compatibility are checked by the browser viewer.
    """
    try:
        if not 28 <= len(raw) <= MAX_PREVIEW:
            raise ValueError()
        magic, version, length = struct.unpack_from('<4sII', raw)
        if (magic, version, length) != (b'glTF', 2, len(raw)):
            raise ValueError()
        n, kind = struct.unpack_from('<I4s', raw, 12)
        if kind != b'JSON' or n % 4 or not 0 < n <= MAX_JSON or 20+n+8 > len(raw):
            raise ValueError()
        doc = strict_json(raw[20:20+n])
        b, kind = struct.unpack_from('<I4s', raw, 20+n)
        if kind != b'BIN\0' or b % 4 or 28+n+b != len(raw):
            raise ValueError()
        if doc['asset']['version'] != '2.0' or doc.get('extensionsRequired'):
            raise ValueError()
        buffers = doc['buffers']
        if len(buffers) != 1 or not 0 <= b-buffers[0]['byteLength'] <= 3:
            raise ValueError()
        # No network or external file dependencies anywhere, including extensions.
        stack = [doc]
        while stack:
            value = stack.pop()
            if isinstance(value, dict):
                if 'uri' in value:
                    raise ValueError()
                stack.extend(value.values())
            elif isinstance(value, list):
                stack.extend(value)
        if not doc.get('meshes') or any(i.get('mimeType') not in ('image/png','image/jpeg') or 'bufferView' not in i for i in doc.get('images', [])):
            raise ValueError()
    except (ValueError, KeyError, TypeError, AttributeError, struct.error, RecursionError):
        raise Problem(400, 'Use a self-contained, uncompressed glTF 2.0 GLB with embedded PNG/JPEG textures and no required extensions.') from None


class Previews:
    def __init__(self, store):
        self.store = store
        with store.connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS asset_previews (workflow TEXT PRIMARY KEY, job TEXT NOT NULL, glb BLOB NOT NULL)')

    def job(self, workflow):
        w = self.store.get(identifier(workflow))
        a = w['tasks']['asset']
        if a['state'] != 'completed' or not a.get('jobId'):
            raise Problem(409, 'A confirmed completed asset job is required before attaching or viewing a preview.')
        return a['jobId']

    def info(self, workflow):
        job = self.job(workflow)
        with self.store.connection() as db:
            row = db.execute('SELECT length(glb) FROM asset_previews WHERE workflow=? AND job=?', (workflow, job)).fetchone()
        w = self.store.get(workflow)
        preview = w.get('preview', {})
        return {'attached': bool(row), 'bytes': row[0] if row else 0,
                'automatic': w.get('autoPreview', False),
                'state': 'ready' if row else preview.get('state', 'waiting'),
                'diagnostic': preview.get('diagnostic', '')}

    def attach(self, workflow, raw, expected_job=None):
        job = self.job(workflow)
        validate_glb(raw)
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            current = strict_json(db.execute('SELECT data FROM workflows WHERE id=?', (workflow,)).fetchone()[0])
            asset = current['tasks']['asset']
            if asset.get('jobId') != job or asset['state'] != 'completed' or (expected_job is not None and job != expected_job):
                raise Problem(409, 'Completed model identity changed. No model was attached.')
            if not db.execute('INSERT OR IGNORE INTO asset_previews VALUES (?,?,?)', (workflow, job, raw)).rowcount:
                raise Problem(409, 'This project already has an attached model. The existing file was preserved.')
        return {'attached': True, 'bytes': len(raw)}

    def read(self, workflow):
        job = self.job(workflow)
        with self.store.connection() as db:
            row = db.execute('SELECT glb FROM asset_previews WHERE workflow=? AND job=?', (workflow, job)).fetchone()
        if not row:
            raise Problem(404, 'No exported model has been attached to this project yet.')
        return row[0]
