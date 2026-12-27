"""Owner-session review of Shapecast references on a local GPU worker."""
import base64
import hashlib
import http.client
import re
import secrets
import threading
import time
from common import Manager, Problem, canonical, identifier, strict_json

JOB = '/v1/jobs/{job_id}'
FILE = '/v1/files/{file_id}/download'


def require(ok, message='Reference contract changed. Check this job in Shapecast.'):
    if not ok:
        raise Problem(409, message)


def contract(doc):
    paths = doc.get('paths', {})
    for path, verb in [(JOB, 'get'), (JOB+'/variants', 'get'), (FILE, 'get'), (JOB+'/select-variant', 'post')]:
        require(isinstance(paths.get(path, {}).get(verb), dict))
    op = paths[JOB+'/select-variant']['post']
    schema = op['requestBody']['content']['application/json']['schema']
    if '$ref' in schema:
        ref = schema['$ref']
        require(re.fullmatch(r'#/components/schemas/[\w.-]+', ref))
        schema = doc['components']['schemas'][ref.split('/')[-1]]
    fields = schema.get('properties', {})
    require(schema.get('required') == ['file_id'] and set(fields) <= {'file_id','review_views'})
    require(fields['file_id'].get('type') == 'string')
    return hashlib.sha256(canonical([op, schema]).encode()).hexdigest()


def fetch(token, path, body=None):
    # No redirects, arbitrary hosts, provider paths from the browser, or retries.
    conn = http.client.HTTPConnection('127.0.0.1', 47607, timeout=15)
    try:
        headers = {'Authorization':'Bearer '+token}
        if body is not None:
            headers['Content-Type']='application/json'
        conn.request('GET' if body is None else 'POST', path,
                     None if body is None else canonical(body).encode(), headers)
        response = conn.getresponse()
        require(200 <= response.status < 300, 'Shapecast returned HTTP '+str(response.status))
        if body is not None:
            return
        limit = 65536 if path.endswith('/variants') else 8*1024*1024
        raw = response.read(limit+1)
        require(0 < len(raw) <= limit, 'Missing or oversized reference.')
        return raw
    finally:
        conn.close()


def picture(token, fid):
    raw = fetch(token, FILE.format(file_id=fid))
    require(raw.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff')) or
            (raw.startswith(b'RIFF') and raw[8:12] == b'WEBP'), 'Unsupported reference image.')
    return raw, hashlib.sha256(raw).hexdigest()


class References:
    def __init__(self, cloud):
        self.cloud = cloud
        self.slot = threading.Lock()

    def handle(self, session, data):
        if not self.slot.acquire(False):
            raise Problem(409, 'Another reference check is in progress.')
        try:
            return self._handle(session, data)
        except Problem:
            raise
        except Exception:
            raise Problem(502, 'Reference check failed. Inspect the existing Shapecast job.') from None
        finally:
            self.slot.release()

    def _handle(self, session, data):
        wid = identifier(data.get('workflowId'))
        w = self.cloud.store.get(wid)
        asset = w['tasks']['asset']
        require(asset['state']=='awaiting_selection' and not w.get('referenceDecision'),
                'Selection unavailable or already attempted. Check existing job record.')
        job = identifier(asset.get('jobId'))
        dispatch = identifier(w.get('dispatchId'))
        client = self.cloud.clients[asset['nodeId']]
        require(client.spec['transport']=='local' and not getattr(self.cloud,'demo',False),
                'Use Shapecast on the GPU computer for this worker.')
        worker = client.worker
        with worker.connect() as db:
            row = db.execute('SELECT job,state FROM dispatches WHERE id=?',(dispatch,)).fetchone()
        require(row and row['job']==job and row['state']=='awaiting_selection','Worker record changed. Refresh status.')
        selecting = data.get('action')=='select'
        if selecting:
            review = session.get('referenceReview')
            require(data.get('approved') is True and review and review['wid']==wid and
                    review['job']==job and review['expires']>time.time() and
                    review['ticket']==data.get('ticket') and type(data.get('index')) is int and
                    0 <= data['index'] < len(review['images']), 'Review expired or invalid. Load references again.')
        else:
            require(data.get('action')=='list')
        token = worker.token_loader()
        manager = Manager(worker.transport, token)
        _, _, doc = manager.schema()
        signature = contract(doc)
        path = JOB.format(job_id=job)
        require(manager.call('shapecast',path).get('status')=='awaiting_selection','Job advanced. Refresh status.')
        variants = strict_json(fetch(token,path+'/variants'))
        require(isinstance(variants,list) and 1 <= len(variants) <= 4)
        ids = [identifier(v['id']) for v in variants]
        require(len(set(ids))==len(ids))
        if not selecting:
            images, checks = [], []
            for fid in ids:
                raw, digest = picture(token, fid)
                images.append(base64.b64encode(raw).decode('ascii'))
                checks.append((fid,digest))
            ticket = secrets.token_hex(24)
            session['referenceReview'] = dict(wid=wid, job=job, ticket=ticket, signature=signature,
                                              expires=time.time()+600, images=checks)
            return dict(images=images,ticket=ticket,jobId=job)
        fid, digest = review['images'][data['index']]
        require(signature==review['signature'] and ids==[i[0] for i in review['images']]
                and picture(token,fid)[1]==digest, 'Images changed. Review the new references.')
        require(manager.call('shapecast',path).get('status')=='awaiting_selection','Job advanced. Refresh status.')
        if asset['nodeId'] in getattr(self.cloud,'priority',set()):
            monitor=self.cloud.resources.get(asset['nodeId'])
            if monitor:
                # Shapecast may already own most VRAM. Do not impose a cold-start
                # threshold after reference creation. Check the competing engine.
                info=monitor.read(True)
                require(info.get('totalMiB') and not info.get('ollamaMiB'),
                        'Priority hold. Check GPU readings and local Ollama usage. No selection sent.')
        def reserve(current):
            a=current['tasks']['asset']
            require(current.get('dispatchId')==dispatch and a.get('jobId')==job and
                    a['state']=='awaiting_selection' and not current.get('referenceDecision'))
            current['referenceDecision']=dict(number=data['index']+1, at=time.time(), status='unconfirmed')
        self.cloud.store.change(wid,reserve)
        session.pop('referenceReview',None)
        try:
            fetch(token,path+'/select-variant',{'file_id':fid})
            self.cloud.store.change(wid,lambda c:c['referenceDecision'].update(status='accepted'))
        except Exception:
            raise Problem(502,'Selection unconfirmed. Check this job in Shapecast. Do not resend.') from None
        finally:
            self.cloud.reconcile(wid)
        return dict(accepted=True)
