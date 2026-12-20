"""Job-bound Shapecast GLB export. No provider URLs or filesystem paths from clients."""
import base64
import hashlib
import http.client
import json
from pathlib import Path
import re

from common import Problem, identifier, strict_json
from previews import MAX_PREVIEW, validate_glb
from shapecast_adapter import schema_digest

CHUNK = 256 * 1024
UUID = r'[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}'
REVIEWED = strict_json(Path(__file__).with_name('shapecast-export-0.3.33.json').read_text(encoding='utf-8'))


def provider_id(value):
    if not isinstance(value, str) or not re.fullmatch(UUID, value):
        raise Problem(502, 'Shapecast returned an unsupported model identity.')
    return value


def check_contract(doc):
    try:
        selected = {'info': doc['info'], 'paths': {}, 'schemas': {}}
        for path, methods in REVIEWED['paths'].items():
            selected['paths'][path] = {method: doc['paths'][path][method] for method in methods}
            if any(k in doc['paths'][path] for k in ('servers', 'parameters')):
                raise ValueError()
        for name in REVIEWED['schemas']:
            selected['schemas'][name] = doc['components']['schemas'][name]
        if doc.get('servers') or schema_digest(selected) != schema_digest(REVIEWED):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise Problem(409, 'Automatic preview needs the reviewed Shapecast 0.3.33 export API. Ask the operator to check worker compatibility.') from None


class ExportTransport:
    """Fixed authenticated loopback routes, bounded reads, no redirects or proxies."""
    def __call__(self, path, token, body=None, binary=False):
        if body is not None:
            allowed = not binary and re.fullmatch('/v1/assets/' + UUID + '/export', path) and body == {'formats': ['glb']}
            if re.fullmatch('/v1/jobs/' + UUID + '/select-variant', path):
                allowed = not binary and isinstance(body, dict) and set(body) == {'file_id','review_views'} and body['review_views'] is False and isinstance(body['file_id'], str) and re.fullmatch(UUID, body['file_id'])
        elif binary:
            allowed = re.fullmatch('/v1/files/' + UUID + '/download', path)
        else:
            allowed = (path in ('/openapi.json', '/v1/assets?limit=500') or
                       re.fullmatch('/v1/jobs/' + UUID, path) or re.fullmatch('/v1/assets/' + UUID, path))
        if not allowed:
            raise Problem(400, 'Model export route is not allowed.')
        conn = http.client.HTTPConnection('127.0.0.1', 47607, timeout=120 if body else 20)
        try:
            headers = {'Authorization': 'Bearer ' + token, 'Accept': 'model/gltf-binary' if binary else 'application/json'}
            data = None
            if body is not None:
                headers['Content-Type'] = 'application/json'; data = json.dumps(body).encode()
            conn.request('POST' if body is not None else 'GET', path, data, headers)
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                raise Problem(502, 'Shapecast model request failed. No redirect or automatic export retry was followed.')
            mime = response.getheader('Content-Type', '').split(';')[0].strip().lower()
            if (not binary and mime != 'application/json') or (binary and mime not in ('model/gltf-binary', 'application/octet-stream')):
                raise Problem(502, 'Shapecast returned an unsupported model response type.')
            limit = MAX_PREVIEW if binary else 2 * 1024 * 1024
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise Problem(413, 'Model response exceeds the supported transfer size.')
            if binary:
                return raw
            result = strict_json(raw)
            if token in json.dumps(result):
                raise Problem(502, 'Credential material refused in a model response.')
            return result
        except Problem:
            raise
        except (OSError, http.client.HTTPException, ValueError):
            raise Problem(502, 'Shapecast model transfer was interrupted. The existing export record was retained.') from None
        finally:
            conn.close()

    def verify_export_auth(self, token, asset):
        statuses = []
        for credential in ('', 'flashhook-invalid-export-probe', token):
            conn = http.client.HTTPConnection('127.0.0.1', 47607, timeout=8)
            try:
                conn.request('OPTIONS', '/v1/assets/' + provider_id(asset) + '/export', headers={'Authorization': 'Bearer ' + credential} if credential else {})
                statuses.append(conn.getresponse().status)
            except (OSError, http.client.HTTPException):
                return False
            finally:
                conn.close()
        return statuses[0] in (401, 403) and statuses[1] in (401, 403) and statuses[2] in (200, 204, 405)


class WorkerExports:
    def __init__(self, worker, transport=None):
        self.worker = worker
        self.transport = transport or ExportTransport()
        with worker.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS model_exports (dispatch TEXT PRIMARY KEY, job TEXT NOT NULL, asset TEXT, state TEXT NOT NULL, model BLOB, digest TEXT)')

    def record(self, dispatch):
        with self.worker.connect() as db:
            row = db.execute('SELECT * FROM dispatches WHERE id=?', (identifier(dispatch),)).fetchone()
            if not row or row['state'] not in ('completed', 'succeeded') or not row['job']:
                raise Problem(409, 'A confirmed completed worker dispatch is required for automatic preview.')
            return dict(row)

    @staticmethod
    def glb(files):
        if not isinstance(files, list) or len(files) > 500:
            raise Problem(502, 'Shapecast returned an unsupported file list.')
        candidates = []
        for f in files:
            if not isinstance(f, dict):
                raise Problem(502, 'Shapecast returned invalid file metadata.')
            # storage_key is classification metadata only; never open it as a path.
            if f.get('content_type') == 'model/gltf-binary' or str(f.get('storage_key', '')).lower().endswith('.glb'):
                fid = provider_id(f.get('id'))
                if fid not in [x['id'] for x in candidates]:
                    candidates.append(f)
        # Native jobs retain shape and texture working files as well as the
        # library's completed export. Only final_glb identifies that finished
        # model; intermediate file names or list order must not choose it.
        finals = [f for f in candidates if f.get('file_kind') == 'final_glb']
        candidates = finals or [f for f in candidates if f.get('file_kind') not in ('shape_glb', 'textured_glb')]
        if len(candidates) > 1:
            raise Problem(409, 'Multiple GLB files belong to this asset. An operator must select the supported export; no file was guessed.')
        if not candidates:
            return None
        selected = candidates[0]
        if type(selected.get('size_bytes')) is not int or not 28 <= selected['size_bytes'] <= MAX_PREVIEW:
            raise Problem(413, 'The exported model must be at most 32 MiB.')
        return selected

    def manifest(self, dispatch):
        record = self.record(dispatch); job = provider_id(record['job'])
        with self.worker.connect() as db:
            saved = db.execute('SELECT job,state,length(model) AS bytes,digest FROM model_exports WHERE dispatch=?', (dispatch,)).fetchone()
            if not saved and db.execute('SELECT COUNT(*) FROM model_exports').fetchone()[0] >= 100:
                raise Problem(409, 'Worker preview cache is full. Ask the operator to archive worker state before preparing more models.')
        if saved and saved['job'] != job:
            raise Problem(409, 'Worker model identity changed; existing attachment was preserved.')
        if saved and saved['state'] == 'ready':
            return {'state': 'ready', 'jobId': job, 'bytes': saved['bytes'], 'sha256': saved['digest'], 'chunkBytes': CHUNK}
        token = self.worker.token_loader()
        call = lambda path, **kwargs: self.transport(path, token, **kwargs)
        check_contract(call('/openapi.json'))
        current = call('/v1/jobs/' + job)
        if current.get('id') != job or current.get('status') not in ('complete', 'completed', 'succeeded'):
            raise Problem(409, 'Shapecast has not confirmed this exact job as completed.')
        file = self.glb(current.get('files', []))
        if not file:
            assets = call('/v1/assets?limit=500')
            if not isinstance(assets, list) or len(assets) > 500:
                raise Problem(502, 'Shapecast returned an unsupported asset list.')
            matches = [a for a in assets if isinstance(a, dict) and a.get('job_id') == job]
            if len(matches) != 1:
                raise Problem(409, 'A unique library asset for this completed job is not available yet.')
            asset = provider_id(matches[0].get('id'))
            detail = call('/v1/assets/' + asset)
            if detail.get('id') != asset or detail.get('job_id') != job:
                raise Problem(409, 'Shapecast asset does not match the completed job.')
            file = self.glb(detail.get('files', []))
            if not file:
                if not self.transport.verify_export_auth(token, asset):
                    raise Problem(409, 'Shapecast export authentication could not be verified. Export was not requested.')
                with self.worker.connect() as db:
                    # Commit before the POST: a lost response must never repeat an export.
                    started = db.execute('INSERT OR IGNORE INTO model_exports(dispatch,job,asset,state) VALUES (?,?,?,?)', (dispatch, job, asset, 'exporting')).rowcount
                if started:
                    call('/v1/assets/' + asset + '/export', body={'formats': ['glb']})
                detail = call('/v1/assets/' + asset)
                if detail.get('id') != asset or detail.get('job_id') != job:
                    raise Problem(409, 'Shapecast export identity changed.')
                file = self.glb(detail.get('files', []))
                if not file:
                    return {'state': 'preparing', 'jobId': job, 'diagnostic': 'Waiting for the existing GLB export. No generation or export was repeated.'}
        raw = call('/v1/files/' + provider_id(file['id']) + '/download', binary=True)
        if len(raw) != file['size_bytes']:
            raise Problem(502, 'Model download size does not match the job file metadata.')
        validate_glb(raw)
        digest = hashlib.sha256(raw).hexdigest()
        with self.worker.connect() as db:
            db.execute('INSERT INTO model_exports(dispatch,job,state,model,digest) VALUES (?,?,?,?,?) ON CONFLICT(dispatch) DO UPDATE SET state=excluded.state,model=excluded.model,digest=excluded.digest', (dispatch, job, 'ready', raw, digest))
        return {'state': 'ready', 'jobId': job, 'bytes': len(raw), 'sha256': digest, 'chunkBytes': CHUNK}

    def chunk(self, dispatch, offset):
        record = self.record(dispatch)
        if type(offset) is not int or offset < 0 or offset % CHUNK:
            raise Problem(400, 'Invalid model chunk offset.')
        with self.worker.connect() as db:
            row = db.execute('SELECT job,state,length(model) AS bytes,digest,substr(model,?,?) AS chunk FROM model_exports WHERE dispatch=?', (offset + 1, CHUNK, dispatch)).fetchone()
        if not row or row['state'] != 'ready' or row['job'] != record['job'] or offset >= row['bytes']:
            raise Problem(409, 'The job-bound model is not ready at this offset.')
        return {'jobId': row['job'], 'offset': offset, 'bytes': row['bytes'], 'sha256': row['digest'], 'data': base64.b64encode(row['chunk']).decode('ascii')}
