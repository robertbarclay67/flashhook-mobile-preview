"""Read one completed local Shapecast prop for an explicitly enrolled handoff.

Never turn a provider path or an export URL into a request. Only the current
workflow dispatch can authorize reading from the loopback file endpoint.
"""
import hashlib
import http.client
import re

from common import Problem, fingerprint, identifier, strict_json
from bridge import shapecast_status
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


def _candidates(manager, job):
    """Only consider local file records from the exact confirmed prop job."""
    info = manager.call('shapecast', JOB.format(job_id=job))
    require(info.get('id') == job and info.get('job_id', job) == job and
            shapecast_status(info, job) in _SUCCESS and info.get('kind') == 'prop' and
            all(info.get(k) in (None, '') for k in ('error', 'error_code')), _CHANGED)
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
        # Use the basename for format and role hints only. Never open or send it.
        name = re.split(r'[/\\]', entry.get('storage_key') or '')[-1].lower()
        if not (mime in ('model/gltf-binary', 'application/gltf-binary') or
                name.endswith('.glb') or 'glb' in re.split(r'[^a-z0-9]+', kind)):
            continue
        words = set(re.split(r'[^a-z0-9]+', kind + ' ' + name))
        if any(re.fullmatch(r'(?:input|source|reference|preview|thumbnail|lod|draft|intermediate)[0-9]*',
                            w) for w in words):
            continue
        matches.append((entry, 'final' in words))
    return matches


def _eligible(manager, entry):
    size = entry.get('size_bytes')
    mime = (entry.get('content_type') or '').split(';')[0].strip().lower()
    digest = entry.get('sha256')
    return (type(size) is int and 28 <= size <= MAX_PREVIEW and
            (not mime or mime in _BINARY) and manager.token not in entry['id'] and
            (digest is None or (isinstance(digest, str) and re.fullmatch('[a-fA-F0-9]{64}', digest) is not None)))


def _model(manager, job):
    matches = _candidates(manager, job)
    require(len(matches) <= 1, 'Multiple GLBs are available. Choose a Shapecast model under Print files.')
    require(matches and _eligible(manager, matches[0][0]), _UNCLEAR)
    return matches[0][0]


def _download(token, entry):
    size = entry['size_bytes']
    conn = http.client.HTTPConnection('127.0.0.1', 47607, timeout=20)
    try:
        conn.request('GET', FILE.format(file_id=identifier(entry['id'])),
                     headers={'Authorization': 'Bearer ' + token})
        response = conn.getresponse()
        require(response.status == 200, 'Shapecast could not serve this GLB (HTTP %d).' % response.status)
        require(response.getheader('Content-Type', '').split(';')[0].strip().lower() in _BINARY,
                'Shapecast returned an unsupported or missing GLB content type.')
        require(response.getheader('Content-Encoding', 'identity').lower() == 'identity',
                'This GLB uses an unsupported transfer encoding.')
        length = response.getheader('Content-Length')
        transfer = response.getheader('Transfer-Encoding', '').lower()
        require(transfer in ('', 'chunked') and not (transfer and length is not None),
                'The GLB response has ambiguous transfer metadata.')
        require(length is None or length == str(size),
                'The GLB response length differs from the Shapecast file record.')
        raw = response.read(size + 1)
        require(len(raw) == size, 'Received %d of %d expected GLB bytes. Check the file again.' % (len(raw), size))
        require(token.encode() not in raw, 'The GLB failed a private content check.')
        if entry.get('sha256') is not None:
            require(hashlib.sha256(raw).hexdigest() == entry['sha256'].lower(),
                    'The GLB checksum differs from the Shapecast file record.')
        return raw
    except TimeoutError:
        raise Problem(504, 'The local Shapecast file download timed out.') from None
    except (OSError, http.client.HTTPException):
        raise Problem(502, 'The local Shapecast file download was interrupted.') from None
    finally:
        conn.close()


def _manager(worker):
    manager = worker.manager()
    _, _, doc = manager.schema()
    paths = doc.get('paths', {})
    require(doc.get('info', {}).get('title') == 'Shapecast Core' and
            all(isinstance(paths.get(p, {}).get('get'), dict) for p in (FILE, JOB)),
            'The installed Shapecast API does not document the required job and file endpoints.')
    return manager


def _validate(raw):
    validate_glb(raw)
    try:
        # Test topology only. Each version is scaled separately at build time.
        prepare(raw, 'stl', 'x1c', 100, 1)
    except Exception:
        raise Problem(409, 'This GLB failed geometry checks. Choose another source or attach a repaired copy.') from None
    return raw


def _capture(worker, job):
    try:
        manager = _manager(worker)
        entry = _model(manager, job)
        raw = _download(manager.token, entry)
        require(_model(manager, job) == entry, _CHANGED)
    except Problem:
        raise
    except Exception:
        raise Problem(502, 'Could not verify the local Shapecast output. ' + _MANUAL) from None
    return _validate(raw)


def _source_binding(previews, cloud, wid, job):
    """Recheck the active dispatch and owner attachment without reserving a slot."""
    with previews.store.lock, previews.store.connection() as db:
        db.execute('BEGIN')
        binding = _binding(previews, cloud, db, wid, job)
        saved = db.execute('SELECT job,glb FROM asset_previews WHERE workflow=?', (wid,)).fetchone()
    if saved:
        require(saved[0] == job, _CHANGED)
        validate_glb(saved[1])
        return None
    return binding


def _choices(manager, binding, wid, job):
    worker, dispatch = binding
    choices = {}
    for entry, final in _candidates(manager, job):
        if _eligible(manager, entry):
            # The browser receives no file ID, provider path, or credential.
            # The key only identifies a selection. Authorization belongs to the
            # owner session, and each use revalidates the current job and ledger.
            key = fingerprint(['shapecast-glb-v1', wid, job, worker.node_id, dispatch, entry])
            choices[key] = (entry, final)
    require(choices, 'No eligible GLB with valid file metadata was found. ' + _MANUAL)
    return choices


def source_choices(previews, wid, job, *, cloud):
    """List selectable GLBs without downloading or automatically attaching any."""
    wid, job = identifier(wid), identifier(job)
    try:
        binding = _source_binding(previews, cloud, wid, job)
        if binding is None:
            return []
        choices = _choices(_manager(binding[0]), binding, wid, job)
        require(_source_binding(previews, cloud, wid, job) == binding, _CHANGED)
        result = []
        for final, title in ((True, 'Final GLB'), (False, 'GLB')):
            group = sorted((key, entry['size_bytes']) for key, (entry, role) in choices.items() if role == final)
            for index, (key, size) in enumerate(group, 1):
                result.append(dict(key=key, name=title if len(group)==1 else f'{title} {index}',
                                   sizeBytes=size, final=final))
        return result
    except Problem:
        raise
    except Exception:
        raise Problem(409, 'Could not verify the local Shapecast model list. Check the job again.') from None


def read_choice(previews, wid, job, key, *, cloud):
    """Read only the chosen model into memory, leaving the attachment slot unchanged."""
    wid, job = identifier(wid), identifier(job)
    stale = 'The selected GLB is missing or changed. Check Shapecast files again.'
    require(isinstance(key, str) and re.fullmatch('[a-f0-9]{64}', key), stale)
    try:
        binding = _source_binding(previews, cloud, wid, job)
        require(binding is not None, 'An owner model was attached. Refresh before continuing.')
        manager = _manager(binding[0])
        choices = _choices(manager, binding, wid, job)
        require(key in choices, stale)
        raw = _validate(_download(manager.token, choices[key][0]))
        require(key in _choices(manager, binding, wid, job), stale)
        require(_source_binding(previews, cloud, wid, job) == binding, _CHANGED)
        return raw
    except Problem:
        raise
    except Exception:
        raise Problem(409, 'Could not verify the chosen Shapecast GLB. Check the job again.') from None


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
