"""Read one completed local Shapecast prop for an explicitly enrolled handoff.

Never turn a provider path or an export URL into a request. Only the current
workflow dispatch can authorize reading from the loopback file endpoint.
"""
import hashlib
import http.client
import re

from common import Problem, identifier, strict_json
from previews import MAX_PREVIEW, validate_glb
from print_exports import prepare
from references import FILE, JOB, require

_SUCCESS = ('completed', 'succeeded')
_BINARY = ('model/gltf-binary', 'application/octet-stream', 'application/gltf-binary')
_CHANGED = 'The local Shapecast job or worker record changed. Review the project again.'
_MANUAL = 'Export this completed job as a self-contained GLB and use Attach exported model.'
_UNCLEAR = 'No single supported Shapecast GLB was identified. ' + _MANUAL


def _binding(previews, cloud, db, wid, job):
    require(cloud is not None and cloud.store is previews.store and not getattr(cloud, 'demo', False),
            'Automatic handoff requires the local Shapecast coordinator.')
    row = db.execute('SELECT data FROM workflows WHERE id=?', (wid,)).fetchone()
    require(row, _CHANGED)
    workflow = strict_json(row[0])
    asset = workflow['tasks']['asset']
    node = identifier(asset['nodeId'])
    dispatch = identifier(workflow['dispatchId'])
    require(workflow['id'] == wid and workflow['state'] != 'cancelled' and
            asset['state'] == 'completed' and asset['jobId'] == job and
            asset['engine'] == 'shapecast' and asset.get('acceptedBy', node) == node, _CHANGED)
    client = cloud.clients.get(node)
    require(client and client.spec['transport'] == 'local', _CHANGED)
    worker = client.worker
    require(worker.node_id == node and 'shapecast' in worker.capabilities, _CHANGED)
    with worker.connect() as ledger:
        record = ledger.execute('SELECT job,state FROM dispatches WHERE id=?', (dispatch,)).fetchone()
    require(record and record['state'] in _SUCCESS and record['job'] == job, _CHANGED)
    return worker, dispatch


def _model(manager, job):
    info = manager.call('shapecast', JOB.format(job_id=job))
    require(info.get('id') == job and info.get('status') in _SUCCESS and
            info.get('kind') == 'prop' and not info.get('error_code'), _CHANGED)
    files = info.get('files')
    require(isinstance(files, list) and 1 <= len(files) <= 256, _UNCLEAR)
    matches, seen = [], set()
    for entry in files:
        require(isinstance(entry, dict), _UNCLEAR)
        fid = identifier(entry.get('id'))
        require(fid not in seen and entry.get('job_id', job) == job, _UNCLEAR)
        seen.add(fid)
        kind = (entry.get('file_kind') or '').lower()
        mime = (entry.get('content_type') or '').split(';')[0].strip().lower()
        # An extension is a format hint only. Never open or transmit this path.
        name = re.split(r'[/\\]', entry.get('storage_key') or '')[-1].lower()
        if not (mime in ('model/gltf-binary', 'application/gltf-binary') or
                name.endswith('.glb') or 'glb' in re.split(r'[^a-z0-9]+', kind)):
            continue
        if re.search(r'\b(?:input|source|reference|preview|thumbnail|lod[1-9][0-9]*|draft|intermediate)\b',
                     (kind + ' ' + name).replace('_', ' ')):
            continue
        require(not mime or mime in _BINARY, _UNCLEAR)
        matches.append(entry)
    require(len(matches) == 1, _UNCLEAR)
    entry = matches[0]
    size = entry.get('size_bytes')
    require(type(size) is int and 28 <= size <= MAX_PREVIEW, _UNCLEAR)
    require(manager.token not in entry['id'], _UNCLEAR)
    return entry


def _download(token, entry):
    conn = http.client.HTTPConnection('127.0.0.1', 47607, timeout=20)
    try:
        conn.request('GET', FILE.format(file_id=entry['id']), headers={'Authorization': 'Bearer ' + token})
        response = conn.getresponse()
        require(response.status == 200 and
                response.getheader('Content-Type', '').split(';')[0].strip().lower() in _BINARY and
                response.getheader('Content-Encoding', 'identity').lower() == 'identity', _UNCLEAR)
        size = entry['size_bytes']
        require(response.getheader('Content-Length', str(size)) == str(size), _UNCLEAR)
        raw = response.read(size + 1)
        require(len(raw) == size and token.encode() not in raw, _UNCLEAR)
        if entry.get('sha256') is not None:
            require(hashlib.sha256(raw).hexdigest() == entry['sha256'].lower(), _UNCLEAR)
        return raw
    finally:
        conn.close()


def _capture(worker, job):
    try:
        manager = worker.manager()
        _, _, doc = manager.schema()
        require(doc.get('info', {}).get('title') == 'Shapecast Core' and
                all(isinstance(doc['paths'][p]['get'], dict) for p in (FILE, JOB)), _UNCLEAR)
        entry = _model(manager, job)
        raw = _download(manager.token, entry)
        require(_model(manager, job) == entry, _CHANGED)
    except Problem:
        raise
    except Exception:
        raise Problem(502, 'Could not verify the local Shapecast output. ' + _MANUAL) from None
    try:
        # A preview is immutable. Keep its slot open for a repaired copy if the
        # default-size topology check fails. Do not save any scaled geometry.
        prepare(raw, 'stl', 'x1c', 100, 1)
    except Exception:
        raise Problem(409, 'The model failed geometry checks. Repair a copy, then attach the exported GLB.') from None
    return raw


def ensure_asset(previews, wid, expected_job_id, *, cloud=None):
    """Return the immutable GLB for this exact job. No generation or export POST."""
    wid, job = identifier(wid), identifier(expected_job_id)
    if cloud is None:
        cloud = getattr(previews, 'cloud', None)
    store = previews.store
    try:
        with store.connection() as db:
            binding = _binding(previews, cloud, db, wid, job)
            saved = db.execute('SELECT job,glb FROM asset_previews WHERE workflow=?', (wid,)).fetchone()
        if saved:
            require(saved[0] == job, _CHANGED)
            validate_glb(saved[1])
            return saved[1]
        raw = _capture(binding[0], job)
        # Never hold the coordinator lock during provider calls. Recheck the
        # dispatch and protect the preview against a simultaneous owner upload.
        with store.lock, store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            require(_binding(previews, cloud, db, wid, job) == binding, _CHANGED)
            if not db.execute('INSERT OR IGNORE INTO asset_previews VALUES (?,?,?)',
                              (wid, job, raw)).rowcount:
                other = db.execute('SELECT job,glb FROM asset_previews WHERE workflow=?', (wid,)).fetchone()
                require(other == (job, raw), 'A different model was attached. Review it before continuing.')
        return raw
    except Problem:
        raise
    except Exception:
        raise Problem(409, _CHANGED) from None
