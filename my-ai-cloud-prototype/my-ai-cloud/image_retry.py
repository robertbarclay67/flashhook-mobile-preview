"""Pinned Shapecast Core multipart operation. Only verified local references."""
import hashlib
import http.client
import secrets
from common import Problem, identifier, strict_json, fingerprint
from references import picture, require, FILE, JOB

ROUTE='/v1/jobs/from-image'
NAME='Body_create_from_image_v1_jobs_from_image_post'
BINARY={'type':'string','format':'binary','contentMediaType':'application/octet-stream'}


def reviewed_schema():
    def optional(value):
        return {'anyOf':[value,{'type':'null'}]}
    props={'image':BINARY,**{'image_'+k:optional(BINARY) for k in ('left','back','right')},
           'name':dict(type='string',default='uploaded reference'),'kind':dict(type='string',default='prop'),
           **{k:dict(type='boolean',default=False) for k in ('rig','rig_auto','geometry_only','queue')},
           **{k:optional(dict(type='integer')) for k in ('target_tris','seed')},
           **{k:optional(dict(type='string')) for k in ('pose','detail','texture_quality')}}
    return dict(type='object',required=['image'],title=NAME,
                properties={k:dict(v,title=k.replace('_',' ').title()) for k,v in props.items()})


def auth(token):
    statuses=[]
    for value in ('','flashhook-invalid-'+secrets.token_hex(24),token):
        conn=http.client.HTTPConnection('127.0.0.1',47607,timeout=6)
        try:
            conn.request('OPTIONS',ROUTE,headers={'Authorization':'Bearer '+value} if value else {})
            statuses.append(conn.getresponse().status)
        finally:
            conn.close()
    return statuses[0] in (401,403) and statuses[1] in (401,403) and statuses[2] in (200,204,405)


def contract(doc,token):
    paths=doc.get('paths',{})
    path=paths.get(ROUTE,{})
    op=path.get('post',{})
    body={'required':True,'content':{'multipart/form-data':{'schema':{'$ref':'#/components/schemas/'+NAME}}}}
    require(doc.get('info',{}).get('title')=='Shapecast Core' and doc.get('openapi')=='3.1.0'
            and op.get('requestBody')==body and
            doc.get('components',{}).get('schemas',{}).get(NAME)==reviewed_schema()
            and not any(k in obj for obj in (path,op) for k in ('servers','callbacks','parameters','$ref'))
            and all('get' in paths.get(k,{}) for k in (JOB,FILE)),
            'Image request schema differs from the reviewed Shapecast contract. Retry disabled.')
    sec=op.get('security',doc.get('security'))
    if sec is not None:
        schemes=doc['components'].get('securitySchemes',{})
        require(bool(sec) and all(len(x)==1 and schemes.get(next(iter(x)),{}).get('type')=='http'
                and schemes[next(iter(x))].get('scheme','').lower()=='bearer' for x in sec),
                'Image endpoint has unsupported authentication.')
    require(auth(token),'Image endpoint bearer challenge failed. No image submitted.')


def source(worker,dispatch,job,manager):
    identifier(dispatch); identifier(job)
    with worker.connect() as db:
        row=db.execute('SELECT job,state FROM dispatches WHERE id=?',(dispatch,)).fetchone()
    require(row and row['state']=='failed' and row['job']==job,'Failed job and worker record must agree.')
    result=manager.call('shapecast',JOB.format(job_id=job))
    require(result.get('id')==job and result.get('status')=='failed' and result.get('error_code')=='out_of_vram'
            and result.get('kind')=='prop','Only confirmed out-of-VRAM prop jobs can use this recovery.')
    fid=identifier(result.get('selected_ref_file_id'))
    raw,digest=picture(manager.token,fid)
    mime='image/png' if raw.startswith(b'\x89PNG') else 'image/jpeg' if raw.startswith(b'\xff\xd8') else 'image/webp'
    return dict(dispatch=dispatch,job=job,file=fid,sha256=digest,bytes=len(raw),mime=mime),raw


def verify(worker,manager,doc,ref):
    contract(doc,manager.token)
    found,raw=source(worker,ref['dispatch'],ref['job'],manager)
    require(found==ref,'Selected image changed. No generation submitted.')
    return raw


def payload(ref,mode):
    require(mode in ('standard','geometry'),'Choose a supported image profile.')
    return dict(reference=ref,fields=dict(kind='prop',rig=False,rig_auto=False,queue=False,
        detail='standard',texture_quality='standard',geometry_only=mode=='geometry',target_tris=15000))


def checked(worker,manager,doc,request):
    fields=request['fields']
    expected=payload(request['reference'],'geometry' if fields.get('geometry_only') else 'standard')
    require(fingerprint(expected)==fingerprint(request),'Unsupported image settings.')
    return verify(worker,manager,doc,request['reference'])


def submit(token,request,raw):
    ref=request['reference']
    require(hashlib.sha256(raw).hexdigest()==ref['sha256'])
    boundary='flashhook-'+secrets.token_hex(24)
    parts=[]
    for name,value in request['fields'].items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{str(value).lower()}\r\n'.encode())
    mime=ref['mime']
    ext={'image/png':'png','image/jpeg':'jpg','image/webp':'webp'}[mime]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="reference.{ext}"\r\nContent-Type: {mime}\r\n\r\n'.encode())
    data=b''.join(parts)+raw+f'\r\n--{boundary}--\r\n'.encode()
    conn=http.client.HTTPConnection('127.0.0.1',47607,timeout=45)
    try:
        conn.request('POST',ROUTE,data,{'Content-Type':'multipart/form-data; boundary='+boundary,
                                         'Authorization':'Bearer '+token})
        r=conn.getresponse()
        require(200<=r.status<300 and r.getheader('Content-Type','').split(';')[0]=='application/json')
        body=r.read(65537)
        require(len(body)<=65536)
        return strict_json(body)
    finally:
        conn.close()


def inspect_failed(cloud,wid):
    import base64
    w=cloud.store.get(wid)
    a=w['tasks']['asset']
    require(a['state']=='failed' and w['tasks']['writing']['state']=='completed' and w.get('plan'),
            'A failed asset and completed writing are required.')
    client=cloud.clients[a['nodeId']]
    require(client.spec['transport']=='local' and not getattr(cloud,'demo',False),
            'Reference recovery requires the local Shapecast worker.')
    worker=client.worker
    manager=worker.manager()
    _,_,doc=manager.schema()
    contract(doc,manager.token)
    original=w.get('retrySource')
    if original:
        with worker.connect() as db:
            prior=db.execute('SELECT job,state FROM dispatches WHERE id=?',(w['dispatchId'],)).fetchone()
        require(prior and prior['state']=='failed' and prior['job']==a['jobId'])
        job=manager.call('shapecast',JOB.format(job_id=identifier(a['jobId'])))
        require(job.get('status')=='failed' and job.get('error_code')=='out_of_vram')
        raw=verify(worker,manager,doc,original)
        ref=original
    else:
        ref,raw=source(worker,w['dispatchId'],a['jobId'],manager)
    return dict(reference=ref,image=base64.b64encode(raw).decode('ascii'),failedJob=a['jobId'])


def recovery(cloud,data,session,owner):
    import time
    wid=identifier(data.get('workflowId'))
    if data.get('action')=='inspect':
        info=inspect_failed(cloud,wid)
        ticket=secrets.token_hex(24)
        session['imageInspection']=dict(wid=wid,ticket=ticket,ref=info['reference'],
                                        job=info['failedJob'],expires=time.time()+600)
        return dict(info,ticket=ticket)
    mode=data.get('mode')
    review=session.get('imageInspection')
    require(data.get('action')=='queue' and review and review['wid']==wid and review['ticket']==data.get('ticket')
            and review['expires']>time.time(),'Check the selected reference again.')
    payload(review['ref'],mode)
    with cloud._gate:
        def restore(w):
            a=w['tasks']['asset']
            require(a['state']=='failed' and a.get('jobId')==review['job'] and w['tasks']['writing']['state']=='completed')
            require(len(w.get('assetAttempts',[]))<20,'Attempt history limit reached.')
            a.update(errorCode='out_of_vram',dispatchId=w.pop('dispatchId'))
            if 'referenceDecision' in w:a['referenceDecision']=w.pop('referenceDecision')
            a['settings']=w.get('requestSettings',{})
            w.setdefault('assetAttempts',[]).append(a)
            w['tasks']['asset']=dict(nodeId=a['nodeId'],engine='shapecast',state='queued',profile='image-'+mode)
            w.update(retrySource=review['ref'],retryMode=mode,state='queued_for_capacity',requestSettings={},
                     result=None,runRequested=False)
            for key in ('diagnostic','approved','review'):w.pop(key,None)
            now=time.time()
            w['queueOrigin']=now
            release=data.get('releaseQwen',False)
            require(type(release) is bool,'Invalid memory option.')
            if release:
                require(a['nodeId'] in cloud.priority and a['nodeId'] in cloud.resources
                        and 'qwen' in cloud.clients[a['nodeId']].spec['capabilities'],
                        'Enable Shapecast priority on the local Qwen host first.')
            w['prepareRequest']=dict(id=secrets.token_hex(16),payload={},owner=owner,queuedAt=now,nextCheck=0,
                                     releaseQwen=release)
        cloud.store.change(wid,restore)
        session.pop('imageInspection',None)
    cloud.wake.set()
    return dict(queued=True)
