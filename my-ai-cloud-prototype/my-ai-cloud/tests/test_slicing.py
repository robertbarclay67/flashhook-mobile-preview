"""Exercise the paired handoff end to end with fixture geometry and synthetic Studio."""
import base64
import json
from pathlib import Path
import secrets
import shutil
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zipfile

import bambu_slice
from common import Problem
from maintenance import idle
from outbound import VERSION
import test_outbound
import test_print_exports
import test_bambu_slice
from slice_client import StudioShare
from slicing import Handoffs,PROFILE,digest,unpack


class TestHandoff(unittest.TestCase):
    launch=test_outbound.OutboundTests.launch
    close=test_outbound.OutboundTests.close
    unlock=test_outbound.OutboundTests.unlock
    request=test_outbound.OutboundTests.request
    ui=test_outbound.OutboundTests.ui
    agent=test_outbound.OutboundTests.agent
    pair=test_outbound.OutboundTests.pair

    def setUp(self):
        test_outbound.OutboundTests.setUp(self)
        self.pair()
        self.server.paired.release='a'*40
        self.server.pin_mode=True
        self.server.control=self
        self.jobs=self.server.slicing=Handoffs(self.server)
        self.enroll=dict(workflowId='boat',jobId='retry',node=self.nid,printer='x1c',sizeMm=150,pin='1234')
        self.caps=dict(profile=PROFILE,ready=True,message='Testing',printers=['x1c'])
        self.creds=dict(id=self.nid,origin=self.server.origin,token=self.token)
        self.folder=Path(tempfile.gettempdir()).resolve()/('fh-'+secrets.token_hex(8))
        self.folder.mkdir()
        self.addCleanup(shutil.rmtree,self.folder)
        self.share=StudioShare(self.folder)
        self.share.bind(self.creds)
        self.worker=self.cloud.clients['damien'].worker
        self.store.create(dict(id='boat',created=time.time(),state='completed',dispatchId='try2',
            tasks=dict(asset=dict(nodeId='damien',engine='shapecast',acceptedBy='damien',
                                  jobId='retry',state='completed'),
                       writing=dict(nodeId=self.nid,state='completed',output='Previously saved.')),
            retrySource=dict(file='ref-2'),assetAttempts=[dict(jobId='try1',state='failed')]))
        with self.worker.connect() as db:
            db.execute("INSERT INTO dispatches VALUES ('try2','hash','completed','retry','s',0)")
        self.server.previews.attach('boat',test_print_exports.fixture())

    def info(self):return {}
    def verify_desktop_pin(self,pin):
        if pin!='1234':raise Problem(403,'PIN rejected')

    def arm(self,expected=200,**fields):
        return self.ui('slicing',expected,action='arm',**dict(self.enroll,**fields))

    def poll(self,**kw):
        return self.agent('poll',**dict(dict(ready=True,revision='a'*40,studio=self.caps),**kw))

    def transfer(self,action,**kw):
        headers={'Authorization':'Bearer '+self.token}
        data=dict(id=self.nid,version=VERSION,action=action,**kw)
        status,h,raw=self.request('/api/worker',data,headers)
        self.assertEqual(status,200,raw[:120])
        if action=='slice-input':
            self.assertEqual(h['Content-Type'],'application/octet-stream')
            return raw
        return json.loads(raw)

    def claim(self):
        self.arm()
        self.jobs.tick()
        self.assertEqual(self.jobs.get('boat')['stage'],'queued')
        self.assertTrue(idle(self.store))
        item=self.poll()['slice']
        self.assertFalse(idle(self.store))
        self.assertNotIn('slice',self.poll())
        self.assertEqual(self.ui('snapshot')['devices'][self.nid]['picked'],'slice')
        return item

    def test_handoff_preview_approval_and_exact_local_file(self):
        self.assertIsNone(self.share.capability())
        self.share.toggle(True)
        self.share.bind(self.creds)
        task=self.claim()
        def fixture_run(root,task,raw):
            bambu_slice._validate(task,raw)
            out=root/task['id']
            out.mkdir(parents=True)
            file=out/'plate.gcode.3mf'
            with zipfile.ZipFile(file,'w') as z:
                z.writestr('Metadata/plate_1.gcode',test_bambu_slice.GCODE.replace(
                    b'G1 X90 Y90 E.1',b'; layer num/total_layer_count: 2/2\nG1 X90 Y90 E.1\nG1 X80 Y90 E.1\nG1 X80 Y80 E.1'))
                z.writestr('Metadata/project_settings.config',json.dumps(dict(
                    curr_bed_type='Textured PEI Plate',printer_settings_id='Bambu Lab X1 Carbon 0.4 nozzle',
                    print_settings_id='0.20mm Standard @BBL X1C',filament_settings_id=['Generic PLA'],
                    filament_type=['PLA'],nozzle_diameter=['0.4'],layer_height='0.2')))
            return bambu_slice._inspect(file,'x1c')
        messages=[]
        with patch.object(bambu_slice,'run',side_effect=fixture_run) as run, \
             patch.object(bambu_slice,'detect',return_value=self.caps):
            self.share.process(task,self.transfer,lambda:{},messages.append,threading.Event())
            self.assertEqual(run.call_count,1)
        job=self.ui('snapshot')['slicing']['jobs']['boat']
        self.assertEqual(job['stage'],'review',messages)
        self.assertEqual(job['dimensions'][0],150)
        self.assertNotIn('png',job)
        self.assertFalse(self.poll()['approved'])
        self.assertTrue(idle(self.store))
        ident=dict(workflowId='boat',id=job['id'])
        approve=dict(action='approve',sha256=job['stats']['sha256'],pin='1234',**ident)
        self.ui('slicing',409,**approve)
        view=self.ui('slicing',action='preview',**ident)
        self.assertEqual(view['sha256'],approve['sha256'])
        self.assertEqual(view['samples'][0]['layer'],2)
        self.assertTrue(base64.b64decode(view['png']).startswith(b'\x89PNG'))
        self.ui('slicing',403,**dict(approve,pin='0000'))
        self.ui('slicing',409,**dict(approve,sha256='c'*64))
        self.assertEqual(self.request('/api/cloud/slicing',approve,self.unlock())[0],409)
        self.assertEqual(self.ui('slicing',**approve),dict(stage='approved'))
        self.ui('slicing',409,**approve)
        receipt,=self.poll()['approved']
        self.assertEqual(receipt['sha256'],approve['sha256'])
        path=self.share.verified_path(receipt)
        self.assertEqual(path.name,'plate.gcode.3mf')
        with patch('bambu_slice._studio',return_value=self.folder/'Bambu Studio.exe'), \
             patch('subprocess.Popen') as launch:
            self.share.open_for_review(receipt)
            self.assertEqual(launch.call_args.args[0],[str(self.folder/'Bambu Studio.exe'),str(path)])
            self.assertFalse(launch.call_args.kwargs['shell'])
        path.write_bytes(b'changed')
        self.assertRaises(ValueError,self.share.verified_path,receipt)
        with patch('subprocess.Popen') as launch:
            self.assertRaises(ValueError,self.share.open_for_review,receipt)
            launch.assert_not_called()
        self.assertEqual(self.store.get('boat')['tasks']['writing']['output'],'Previously saved.')
        self.assertEqual(self.server.previews.read('boat'),test_print_exports.fixture())
        self.assertEqual(self.engine.posts,0)
        self.arm(409)
        self.store.change('boat',lambda w:w['tasks']['asset'].update(jobId='changed'))
        self.assertFalse(self.poll()['approved'])

    def test_opt_in_does_not_transfer_on_repairing(self):
        self.share.toggle(True)
        self.share.bind(dict(self.creds,id='second'))
        self.assertFalse(self.share.enabled.is_set())
        self.share.bind(self.creds)
        self.assertTrue(self.share.enabled.is_set())
        self.share.toggle(False)
        self.share.bind(self.creds)
        self.assertIsNone(self.share.capability())

    def test_auth_and_legacy_worker_gates(self):
        self.assertEqual(self.request('/api/cloud/slicing',dict(self.enroll,action='arm'))[0],401)
        self.assertEqual(self.request('/api/cloud/slicing',dict(self.enroll,action='arm'),
                                     dict(self.auth,Origin='https://invalid.test'))[0],403)
        self.arm(403,pin='0000')
        self.arm(409,jobId='try1')
        self.arm(400,node='damien')
        self.arm(400,printer='other')
        self.arm(400,printer='a1-mini',sizeMm=171)
        self.arm(400,sizeMm=True)
        self.arm()
        self.jobs.tick()
        self.arm(409)
        self.assertNotIn('slice',self.poll(studio=None))
        self.assertNotIn('slice',self.poll(studio=dict(self.caps,profile='unrecognized')))
        self.assertNotIn('slice',self.poll(studio=dict(self.caps,ready=False)))
        self.assertNotIn('slice',self.poll(studio=dict(self.caps,printers=['a1-mini'])))
        self.assertNotIn('slice',self.poll(revision='b'*40))
        self.assertEqual(self.poll(revision='b'*40,follow=True)['release'],'a'*40)
        self.assertIn('slice',self.poll(ready=False))
        self.assertFalse(idle(self.store))

    def test_wait_cancel_and_late_completion(self):
        # Prevent the normal active job monitor from querying a synthetic provider.
        with self.cloud._gate:
            self.store.change('boat',lambda w:w['tasks']['asset'].update(state='generating_shape'))
            job=self.arm()
            self.jobs.tick()
            self.assertNotIn('slice',self.poll())
            self.ui('slicing',action='cancel',workflowId='boat',id=job['id'],pin='1234')
            self.arm(409)
            self.arm(previousId=job['id'])
            self.store.change('boat',lambda w:w['tasks']['asset'].update(state='completed'))
        self.jobs.tick()
        self.assertEqual(self.jobs.get('boat')['stage'],'queued')
        self.ui('pairing',action='revoke',id=self.nid)
        self.assertEqual(self.jobs.get('boat')['stage'],'blocked')
        self.agent('poll',403,ready=True)

    def test_reject_bad_data_and_expire_without_replay(self):
        item=self.claim()
        self.agent('slice-input',409,task='other')
        self.agent('slice-part',409,task=item['id'])
        self.transfer('slice-input',task=item['id'])
        self.agent('slice-input',409,task=item['id'])
        args=dict(task=item['id'],inputSha256=item['sha256'])
        self.agent('slice-part',400,offset=1,chunk='AAAA',**args)
        self.agent('slice-part',400,offset=0,chunk='!#',**args)
        self.agent('slice-finish',409,previewSha256='bad',**args)
        self.jobs.active[self.nid]['last']-=200
        self.jobs.tick()
        self.assertTrue(idle(self.store))
        self.assertEqual(self.jobs.get('boat')['stage'],'blocked')
        self.assertNotIn('slice',self.poll())

    def test_restart_blocks_unconfirmed_work(self):
        self.claim()
        self.server.slicing=Handoffs(self.server)
        self.assertEqual(self.jobs.get('boat')['stage'],'blocked')
        self.assertNotIn('slice',self.poll())

    def test_invalid_sample_cannot_be_shown(self):
        sample=bambu_slice._raster([(1,2,1,3)],180)
        self.assertRaises(Problem,unpack,sample+b'x',[],2)
        self.assertRaises(Problem,unpack,sample*2,[dict(layer=3,length=len(sample))],2)
        self.assertRaises(Problem,unpack,sample*2,[dict(layer=2,length=len(sample)+1)],2)
