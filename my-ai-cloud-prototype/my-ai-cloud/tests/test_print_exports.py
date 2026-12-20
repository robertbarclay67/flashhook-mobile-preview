"""Synthetic geometry + authenticated exports; no real lighthouse or slicer."""
import io
import struct
import json
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
import http.client
from common import Problem
from coordinator import Store
from previews import Previews
from print_exports import generate, PrintProjects, validate_native, CORE, MAT
from test_cloud import HTTPTests as _HTTP, test_temp
from test_previews import workflow, glb


def fixture(texture=False, open_mesh=False):
    # Two independent outward-oriented tetrahedra with distinct flat materials.
    positions=[(0,0,0),(1,0,0),(0,1,0),(0,0,1)]
    points=positions+[(x+2,y,z) for x,y,z in positions]
    ix=[0,2,1,0,1,3,0,3,2,1,2,3]
    if open_mesh:ix=ix[:-3]
    data=struct.pack('<24f',*(v for p in points for v in p))+struct.pack('<'+'H'*len(ix),*ix)
    data+=b'\0'*(-len(data)%4)
    doc={'asset':{'version':'2.0'},'buffers':[{'byteLength':len(data)}],
        'bufferViews':[{'buffer':0,'byteOffset':0,'byteLength':48},{'buffer':0,'byteOffset':48,'byteLength':48},
                       {'buffer':0,'byteOffset':96,'byteLength':len(ix)*2}],
        'accessors':[{'bufferView':0,'componentType':5126,'count':4,'type':'VEC3'},{'bufferView':1,'componentType':5126,'count':4,'type':'VEC3'},
                     {'bufferView':2,'componentType':5123,'count':len(ix),'type':'SCALAR'}],
        'materials':[{'pbrMetallicRoughness':{'baseColorFactor':[1,1,1,1]}},{'pbrMetallicRoughness':{'baseColorFactor':[.6,.2,.1,1]}}],
        'meshes':[{'primitives':[{'attributes':{'POSITION':0},'indices':2,'material':0},{'attributes':{'POSITION':1},'indices':2,'material':1}]}],
        'nodes':[{'mesh':0}],'scenes':[{'nodes':[0]}],'scene':0}
    if texture:doc['materials'][0]['pbrMetallicRoughness']['baseColorTexture']={'index':0}
    j=json.dumps(doc).encode();j+=b' '*(-len(j)%4)
    return struct.pack('<4sII',b'glTF',2,28+len(j)+len(data))+struct.pack('<I4s',len(j),b'JSON')+j+struct.pack('<I4s',len(data),b'BIN\0')+data


def native_fixture(extra=None):
    # Recognizable package structure only; not a slicer-authored project.
    src,_,_=generate(fixture(),'ams','x1c',120,4)
    out=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(src)) as old,zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for name in old.namelist():z.writestr(name,old.read(name))
        z.writestr('Metadata/project_settings.config','{}')
        z.writestr('Metadata/model_settings.config','<config/>')
        if extra:z.writestr(*extra)
    return out.getvalue()


class GeometryTests(unittest.TestCase):
    def test_ams_standard_color_groups_and_mm(self):
        raw,mime,ext=generate(fixture(),'ams','x1c',120,4)
        self.assertEqual((mime,ext),('model/3mf','3mf'))
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            root=ET.fromstring(z.read('3D/3dmodel.model'))
        self.assertEqual(root.get('unit'),'millimeter')
        self.assertEqual(len(root.findall(f'.//{{{MAT}}}color')),2)
        self.assertEqual(len(root.findall(f'.//{{{CORE}}}object')),2)
        xs=[float(v.get('x')) for v in root.findall(f'.//{{{CORE}}}vertex')]
        self.assertAlmostEqual(max(xs)-min(xs),120)
    def test_no_ams_independent_parts_and_assembled_reference(self):
        raw,mime,ext=generate(fixture(),'no-ams','a1-mini',120,4)
        self.assertEqual((mime,ext),('application/zip','zip'))
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            self.assertIn('assembled-reference.3mf',z.namelist())
            files=[n for n in z.namelist() if n.startswith('part-')]
            self.assertEqual(len(files),2)
            for f in files:
                with zipfile.ZipFile(io.BytesIO(z.read(f))) as part:
                    root=ET.fromstring(part.read('3D/3dmodel.model'))
                    self.assertEqual(len(root.findall(f'.//{{{CORE}}}object')),1)
            self.assertIn(b'not engineered joints',z.read('READ-ME.txt'))
    def test_reject_open_or_textured_color_regions_and_printer_fit(self):
        for raw,mode,size,colors in [(fixture(True),'ams',120,4),(fixture(True),'no-ams',120,4),(fixture(open_mesh=True),'no-ams',120,4),(glb(),'single',120,4),(fixture(),'ams',200,4),(fixture(),'ams',120,1)]:
            with self.assertRaises(Problem):generate(raw,mode,'a1-mini',size,colors)
        raw,_,_=generate(fixture(True),'single','a1-mini',120,1)
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(raw)))
    def test_stl_has_eight_triangles_and_no_color_claim(self):
        raw,mime,ext=generate(fixture(),'stl','x1c',120,4)
        self.assertEqual((mime,ext),('model/stl','stl'))
        self.assertEqual(struct.unpack_from('<I',raw,80)[0],8)
        self.assertEqual(len(raw),84+50*8)
    def test_native_structure_rejects_executable_toolpaths_and_traversal(self):
        validate_native(native_fixture())
        for extra in [('Metadata/plate_1.gcode','G28'),('../outside','x'),('Metadata/bad.xml','<!DOCTYPE x><x/>')]:
            with self.assertRaises(Problem):validate_native(native_fixture(extra))
        with self.assertRaises(Problem):validate_native(generate(fixture(),'ams','x1c',120,4)[0])
    def test_native_is_immutable_and_bound_to_mode_and_job(self):
        with test_temp() as tmp:
            store=Store(Path(tmp)/'db.sqlite3');store.create(workflow())
            p=PrintProjects(Previews(store));raw=native_fixture()
            p.attach('fixture','ams',raw);p.attach('fixture','no-ams',raw)
            self.assertEqual(PrintProjects(Previews(Store(store.path))).read('fixture','ams'),raw)
            with self.assertRaises(Problem):p.attach('fixture','ams',raw)
            store.change('fixture',lambda w:w['tasks']['asset'].update(jobId='other'))
            self.assertEqual(p.info('fixture')['projects'],[])
            with self.assertRaises(Problem):p.read('fixture','ams')


class PrintHTTPTests(_HTTP):
    def test_private_phone_download_both_formats_and_no_generation(self):
        self.cloud.store.create(workflow())
        self.server.previews.attach('fixture',fixture())
        h=self.unlock();other=self.unlock()
        req={'mode':'ams','sizeMm':120,'colors':4,'printer':'x1c'}
        self.assertEqual(self.request('/api/print/generate/fixture',req)[0],401)
        self.assertEqual(self.request('/api/print/generate/fixture',req,dict(h,Origin='https://evil.test'))[0],403)
        self.assertEqual(self.request('/api/print/generate/fixture',req,dict(h,**{'X-FlashHook-CSRF':'bad'}))[0],403)
        for mode in ('ams','no-ams'):
            req['mode']=mode; status,headers,raw=self.request('/api/print/generate/fixture',req,other)
            self.assertEqual(status,200);self.assertEqual(headers['Cache-Control'],'no-store')
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(raw)))
            native=native_fixture()
            c=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
            c.request('POST','/api/print/attach/fixture',native,{'Host':self.server.authority,'Origin':self.server.origin,'Content-Type':'model/3mf','X-FlashHook-Print-Mode':mode,**h})
            r=c.getresponse();self.assertEqual(r.status,200);r.read();c.close()
            status,headers,raw=self.request('/api/print/download/fixture',{'mode':mode},other)
            self.assertEqual((status,raw),(200,native))
        self.assertEqual(self.engine.posts,0)
        self.assertEqual(self.server.previews.read('fixture'),fixture())

for name in ('test_authenticated_web_workflow_and_no_logging','test_origin_host_csrf_auth_and_legacy_generation_boundaries','test_static_csp_and_loopback'):
    setattr(PrintHTTPTests,name,None)
del _HTTP
