"""Synthetic exact geometry/revision and authenticated endpoint tests."""
import io
import json
import math
import unittest
import zipfile
from pathlib import Path
from assembly import Assemblies, discover, engineer, validate_mesh
from print_previews import Builder
from coordinator import Store
from previews import Previews
from common import Problem
from test_previews import workflow
from test_cloud import HTTPTests as _HTTP, test_temp

SETTINGS={'printer':'x1c','sizeMm':80,'colors':4}
JOINT={'pair':'1-2','diameter':4,'length':8,'clearance':.4,'endClearance':.3}

def fixture(gap=0):
    b=Builder()
    v=[(0,0,0),(20,0,0),(20,20,0),(0,20,0),(0,0,20),(20,0,20),(20,20,20),(0,20,20)]
    t=[(0,2,1),(0,3,2),(4,5,6),(4,6,7),(0,1,5),(0,5,4),(1,2,6),(1,6,5),(2,3,7),(2,7,6),(3,0,4),(3,4,7)]
    nodes=[b.node(b.mesh(('#FFFFFF',v,t))),b.node(b.mesh(('#AA4400',[(x,y,z+20+gap) for x,y,z in v],t)))]
    b.scene(nodes,'Synthetic stacked blocks','assembled',2,['#FFFFFF','#AA4400'],[20,20,40+gap])
    return b.finish()

class AssemblyTests(unittest.TestCase):
    def test_real_socket_bore_and_depth(self):
        raw=fixture()
        self.assertEqual([p['id'] for p in discover(raw,SETTINGS)['pairs']],['1-2'])
        parts,dims,plans,count=engineer(raw,SETTINGS,[JOINT])
        self.assertEqual(count,2);self.assertEqual(len(parts),3);self.assertEqual(plans,[JOINT])
        for p in parts:validate_mesh(p)
        for p,depth_z in zip(parts[:2],[35.7,44.3]):
            floor=[v for v in p[1] if abs(v[2]-depth_z)<1e-6]
            self.assertEqual(len(floor),65)
            self.assertAlmostEqual(max(math.hypot(x-20,y-20) for x,y,z in floor),2.2)
        self.assertAlmostEqual(max(x for x,y,z in parts[2][1])-min(x for x,y,z in parts[2][1]),4)
        self.assertEqual(max(z for x,y,z in parts[2][1])-min(z for x,y,z in parts[2][1]),8)
    def test_refuses_gap_insufficient_stock_duplicate(self):
        self.assertEqual(discover(fixture(1),SETTINGS)['pairs'],[])
        for raw,settings,joints in [(fixture(1),SETTINGS,[JOINT]),(fixture(),dict(SETTINGS,sizeMm=10),[dict(JOINT,diameter=8)]),(fixture(),SETTINGS,[JOINT,JOINT])]:
            with self.assertRaises(Problem):engineer(raw,settings,joints)
    def test_saved_revision_resume_and_stale_head(self):
        with test_temp() as tmp:
            store=Store(Path(tmp)/'db.sqlite3');store.create(workflow());p=Previews(store)
            raw=fixture();p.attach('fixture',raw);a=Assemblies(p)
            request=dict(SETTINGS,parent=None,expectedHead=0,joints=[JOINT])
            self.assertEqual(a.build('fixture',request)['revisions'][0]['revision'],1)
            old=a.read('fixture',1,'bundle')
            with zipfile.ZipFile(io.BytesIO(old)) as z:
                self.assertEqual(set(z.namelist()),{'assembled-reference.3mf','part-01.3mf','part-02.3mf','dowel-01.3mf','joint-parameters.json','print-settings.json','ASSEMBLY.txt'})
                self.assertEqual(json.loads(z.read('joint-parameters.json')),[JOINT])
            changed=dict(request,parent=1,expectedHead=1,joints=[dict(JOINT,clearance=.5)])
            self.assertEqual(a.build('fixture',changed)['revisions'][0]['parent'],1)
            with self.assertRaises(Problem) as e:a.build('fixture',changed)
            self.assertEqual(e.exception.status,409)
            a=Assemblies(Previews(Store(store.path)))
            self.assertEqual(a.read('fixture',1,'bundle'),old)
            self.assertNotEqual(a.read('fixture',2,'bundle'),old)
            self.assertEqual(p.read('fixture'),raw)
            self.assertEqual(len(a.info('fixture')['revisions']),2)
            self.assertEqual(a.info('fixture')['revisions'][0]['joints'][0]['clearance'],.5)
            self.assertEqual(a.read('fixture',2,'preview')[:4],b'glTF')
            self.assertEqual(a.build('fixture',dict(request,parent=1,expectedHead=2))['revisions'][0]['parent'],1)

class AssemblyHTTPTests(_HTTP):
    def test_private_revision_download_and_resume(self):
        self.cloud.store.create(workflow());self.server.previews.attach('fixture',fixture())
        h=self.unlock();other=self.unlock()
        req=dict(SETTINGS,parent=None,expectedHead=0,joints=[JOINT])
        url='/api/print/assembly-'
        self.assertEqual(self.request(url+'build/fixture',req)[0],401)
        self.assertEqual(self.request(url+'build/fixture',req,dict(h,Origin='https://evil.test'))[0],403)
        self.assertEqual(self.request(url+'inspect/fixture',SETTINGS,h)[0],200)
        self.assertEqual(self.request(url+'build/fixture',req,h)[0],200)
        status,headers,raw=self.request(url+'download/fixture',{'revision':1},other)
        self.assertEqual(status,200);self.assertEqual(headers['Cache-Control'],'no-store')
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(raw)))
        self.assertEqual(self.request(url+'preview/fixture',{'revision':1},other)[2][:4],b'glTF')
        self.assertEqual(self.request(url+'build/fixture',req,h)[0],409)
        self.assertEqual(self.engine.posts,0)
        self.assertEqual(self.server.previews.read('fixture'),fixture())

for name in ('test_authenticated_web_workflow_and_no_logging','test_origin_host_csrf_auth_and_legacy_generation_boundaries','test_static_csp_and_loopback'):
    setattr(AssemblyHTTPTests,name,None)
del _HTTP
