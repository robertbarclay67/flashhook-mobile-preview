import io
import unittest
import zipfile
import importlib.util
from print_previews import Builder
from assembly import engineer, discover
from common import Problem
from test_assembly import JOINT, SETTINGS
from test_cloud import HTTPTests as _HTTP
from test_previews import workflow

RECIPE=dict(height=75,bottom='#F1EADB',top='#B87333')
DATA=dict(SETTINGS,manufacturing=RECIPE)
enabled=importlib.util.find_spec('manifold3d') is not None

def tower():
    b=Builder()
    v=[(0,0,0),(20,0,0),(20,20,0),(0,20,0),(5,5,40),(15,5,40),(15,15,40),(5,15,40)]
    t=[(0,2,1),(0,3,2),(4,5,6),(4,6,7),(0,1,5),(0,5,4),(1,2,6),(1,6,5),(2,3,7),(2,7,6),(3,0,4),(3,4,7)]
    node=b.node(b.mesh(('#FFFFFF',v,t)))
    b.scene([node],'Tapered solid','assembled',1,['#FFFFFF'],[20,20,40])
    return b.finish()

@unittest.skipUnless(enabled,'Install manufacturing-requirements.txt')
class ManufacturingTests(unittest.TestCase):
    def test_cut(self):
        from manufacturing import split
        parts,dims=split(tower(),DATA)
        self.assertEqual([p[0] for p in parts],['#F1EADB','#B87333'])
        self.assertEqual(max(p[2] for p in parts[0][1]),60)
        self.assertEqual(min(p[2] for p in parts[1][1]),60)
        self.assertEqual(discover(tower(),DATA)['pairs'][0]['id'],'1-2')
    def test_adjustable_holes(self):
        for gap in (.4,.5):
            parts,_,_,_=engineer(tower(),DATA,[dict(JOINT,clearance=gap)])
            self.assertEqual(len(parts),3)
            self.assertTrue(any(abs(x-20-(4+gap)/2)<1e-5 and abs(z-55.7)<1e-5 for x,y,z in parts[0][1]))
    def test_reject_thin_and_bad_inputs(self):
        for recipe in [dict(RECIPE,height=95),dict(RECIPE,height=-1),dict(RECIPE,top=RECIPE['bottom'])]:
            with self.assertRaises(Problem):engineer(tower(),dict(DATA,manufacturing=recipe),[JOINT])

@unittest.skipUnless(enabled,'Install manufacturing-requirements.txt')
class ManufacturingHTTPTests(_HTTP):
    def test_cross_device_export(self):
        self.cloud.store.create(workflow())
        raw=tower()
        self.server.previews.attach('fixture',raw)
        a,b=self.unlock(),self.unlock()
        def post(action,data,headers=a):
            status,_,content=self.request('/api/print/'+action+'/fixture',data,headers)
            self.assertEqual(status,200,str(content[:200]))
            return content
        for mode in ['ams','no-ams']:
            data=dict(DATA,mode=mode)
            self.assertEqual(post('preview',data)[:4],b'glTF')
            with zipfile.ZipFile(io.BytesIO(post('generate',data,b))) as z:
                self.assertIn('3D/3dmodel.model' if mode=='ams' else 'assembled-reference.3mf',z.namelist())
        for i,gap in enumerate([.4,.5]):
            post('assembly-build',dict(DATA,joints=[dict(JOINT,clearance=gap)],expectedHead=i,parent=i or None))
            self.assertEqual(post('assembly-preview',dict(revision=i+1),b)[:4],b'glTF')
        with zipfile.ZipFile(io.BytesIO(post('assembly-download',dict(revision=1),b))) as z:
            self.assertIn(b'manufacturing',z.read('print-settings.json'))
        self.assertEqual(self.server.previews.read('fixture'),raw)
        self.assertEqual(self.engine.posts,0)

for name in ('test_authenticated_web_workflow_and_no_logging','test_origin_host_csrf_auth_and_legacy_generation_boundaries','test_static_csp_and_loopback'):
    setattr(ManufacturingHTTPTests,name,None)
del _HTTP
