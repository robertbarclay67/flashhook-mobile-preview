"""Continue an already approved job with its first generated reference."""
import json
from pathlib import Path
from common import Problem, fingerprint, identifier, strict_json
from exports import ExportTransport, provider_id
from shapecast_adapter import schema_digest

REVIEWED = strict_json(Path(__file__).with_name('shapecast-reference-0.3.33.json').read_text(encoding='utf-8-sig'))


def check_contract(doc):
    try:
        selected = {'info': doc['info'], 'paths': {}, 'schemas': {}}
        for path, methods in REVIEWED['paths'].items():
            if any(k in doc['paths'][path] for k in ('servers', 'parameters')):
                raise ValueError()
            selected['paths'][path] = {method: doc['paths'][path][method] for method in methods}
        selected['schemas'] = {name: doc['components']['schemas'][name] for name in REVIEWED['schemas']}
        if doc.get('servers') or schema_digest(selected) != schema_digest(REVIEWED):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise Problem(409, 'Reference continuation requires the reviewed Shapecast 0.3.33 API.') from None


def advance(worker, dispatch, payload, approved, transport=None):
    if approved is not True or not isinstance(payload, dict) or payload.get('concept_auto') is not True or payload.get('rig') is not False:
        raise Problem(403, 'Automatic reference selection must be explicitly approved for this static asset.')
    dispatch = identifier(dispatch)
    with worker.connect() as db:
        record = db.execute('SELECT * FROM dispatches WHERE id=?', (dispatch,)).fetchone()
        if not record or record['hash'] != fingerprint(payload) or record['state'] in ('completed','succeeded','failed','cancelled','uncertain'):
            raise Problem(409, 'The reference approval does not match an active confirmed dispatch.')
        job = provider_id(record['job'])
        db.execute('CREATE TABLE IF NOT EXISTS reference_selections (dispatch TEXT PRIMARY KEY, job TEXT NOT NULL, file TEXT NOT NULL, state TEXT NOT NULL)')
    token = worker.token_loader()
    api = transport or ExportTransport()
    call = lambda path, **kwargs: api(path, token, **kwargs)
    check_contract(call('/openapi.json'))
    detail = call('/v1/jobs/' + job)
    if detail.get('id') != job:
        raise Problem(409, 'Reference job identity mismatch; nothing was selected.')
    if detail.get('status') != 'awaiting_selection':
        return {'jobId':job, 'continued':False}
    files = detail.get('files')
    if not isinstance(files, list) or len(files) > 500:
        raise Problem(502, 'Unsupported reference file metadata.')
    refs = [f for f in files if isinstance(f, dict) and f.get('file_kind') == 'ref_variant' and f.get('content_type') == 'image/png']
    if not refs:
        raise Problem(409, 'The job has no supported generated reference to select.')
    chosen = provider_id(refs[0].get('id'))
    with worker.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        old = db.execute('SELECT job,file,state FROM reference_selections WHERE dispatch=?', (dispatch,)).fetchone()
        if old:
            if old['job'] != job:
                raise Problem(409, 'The saved reference belongs to another job.')
            raise Problem(409, 'Reference selection was already sent. Check the existing job; it was not submitted twice.')
        # Commit uncertainty BEFORE the POST. A lost response cannot send another selection.
        db.execute('INSERT INTO reference_selections VALUES (?,?,?,?)', (dispatch,job,chosen,'uncertain'))
    result = call('/v1/jobs/' + job + '/select-variant', body={'file_id':chosen, 'review_views':False})
    if not isinstance(result, dict) or result.get('id') != job:
        raise Problem(502, 'Selection response could not be verified. Inspect the existing job; no repeat was sent.')
    with worker.connect() as db:
        db.execute("UPDATE reference_selections SET state='sent' WHERE dispatch=? AND job=?", (dispatch,job))
    return {'jobId':job, 'continued':True}
