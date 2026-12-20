import io
import json
import struct
import unittest
import zipfile
import zlib
from collections import defaultdict
import xml.etree.ElementTree as ET
from common import Problem
from print_exports import CORE,generate,solid_parts
from print_previews import candidate,thumbnails
from connectors import coupon,coupon_parts,CLEARANCES
from test_print_exports import fixture,native_fixture
from test_previews import workflow
from test_cloud import HTTPTests as _HTTP


def glb_document(raw):
    size=struct.unpack_from('<I',raw,12)[0]
    return json.loads(raw[20:20+size]),memoryview(raw)[28+size:]


def scene_vertices(raw,scene):
    g,b=glb_document(raw)
    result=[]
    for idx in g['scenes'][scene]['nodes']:
        node=g['nodes'][idx];a=g['accessors'][g['meshes'][node['mesh']]['primitives'][0]['attributes']['POSITION']]
        v=g['bufferViews'][a['bufferView']]
        pts=struct.unpack_from('<'+'f'*a['count']*3,b,v['byteOffset'])
        x,y,z=node['translation']
        result.append([(pts[i]+x,-pts[i+2]-z,pts[i+1]+y) for i in range(0,len(pts),3)])
    return result


def png():
    def chunk(kind,payload):return struct.pack('>I',len(payload))+kind+payload+struct.pack('>I',zlib.crc32(kind+payload))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(b'\x00\xE0\xA0\x40\xff'))+chunk(b'IEND',b'')


def read_model(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:return ET.fromstring(z.read('3D/3dmodel.model'))


class SceneTests(unittest.TestCase):
    def test_ams_preview_matches_3mf_geometry_and_color_parts(self):
        raw=candidate(fixture(),'ams','x1c',120,4)
        g,_=glb_document(raw)
        self.assertEqual([s['extras']['kind'] for s in g['scenes']],['assembled','plate'])
        self.assertEqual(g['scenes'][0]['extras']['parts'],2)
        self.assertEqual(len(g['scenes'][0]['extras']['colors']),2)
        file,*_=generate(fixture(),'ams','x1c',120,4)
        root=read_model(file)
        for pts,obj in zip(scene_vertices(raw,0),root.findall(f'.//{{{CORE}}}object')):
            expected=[tuple(float(v.get(k)) for k in 'xyz') for v in obj.findall(f'.//{{{CORE}}}vertex')]
            for a,b in zip(pts,expected):
                for x,y in zip(a,b):self.assertAlmostEqual(x,y,places=4)
        self.assertEqual(g['scenes'][1]['extras']['plateMm'],[256,256,256])
    def test_no_ams_scenes_match_individual_part_files_and_plate_dimensions(self):
        raw=candidate(fixture(),'no-ams','a1-mini',120,4);g,_=glb_document(raw)
        self.assertEqual(len(g['scenes']),3)
        self.assertEqual([s['extras']['parts'] for s in g['scenes']],[2,1,1])
        payload,*_=generate(fixture(),'no-ams','a1-mini',120,4)
        with zipfile.ZipFile(io.BytesIO(payload)) as z:
            for i,name in enumerate(sorted(n for n in z.namelist() if n.startswith('part-')),1):
                expected=read_model(z.read(name))
                actual=scene_vertices(raw,i)[-1]
                for k,axis in enumerate('xyz'):
                    vals=[v[k] for v in actual]
                    span=max(vals)-min(vals)
                    values=[float(v.get(axis)) for v in expected.findall(f'.//{{{CORE}}}vertex')]
                    self.assertAlmostEqual(span,max(values)-min(values),places=4)
                    self.assertGreaterEqual(min(vals),-1e-5)
                    self.assertLessEqual(max(vals),180+1e-5)
                self.assertEqual(g['scenes'][i]['extras']['plateMm'],[180,180,180])
                self.assertEqual(len(g['scenes'][i]['extras']['colors']),1)
    def test_same_refusal_for_textured_or_open_candidate(self):
        for raw in [fixture(texture=True),fixture(open_mesh=True)]:
            with self.assertRaises(Problem):candidate(raw,'no-ams','a1-mini',120,4)
    def test_bambu_thumbnail_original_and_no_path_traversal(self):
        img=png();raw=native_fixture(('Metadata/plate_1.png',img))
        self.assertEqual(thumbnails(raw)['images'],[{'plate':1,'view':'plate','width':1,'height':1}])
        self.assertEqual(thumbnails(raw,{'plate':1,'view':'plate'}),img)
        with self.assertRaises(Problem):thumbnails(raw,{'plate':1,'view':'../plate'})
        self.assertEqual(thumbnails(native_fixture())['images'],[])
        self.assertEqual(thumbnails(native_fixture(('Metadata/plate_1.png',b'not png')))['images'],[])
    def test_coupon_pin_and_four_clearance_bores_closed(self):
        parts=coupon_parts(4,8);self.assertEqual(len(parts),5)
        groups=defaultdict(list)
        for color,vs,ts in parts:
            groups[color].extend(tuple(vs[i] for i in t) for t in ts)
        checked,_=solid_parts(groups,100,(180,180,180))
        self.assertEqual(len(checked),5)
        for i,(_,vs,_) in enumerate(parts[1:]):
            # Ring vertices: last 128 vertices are inner surface.
            xs=[v[0] for v in vs[-128:]]
            self.assertAlmostEqual(max(xs)-min(xs),4+CLEARANCES[i])
        objects=read_model(coupon(4,8)).findall(f'.//{{{CORE}}}object')
        self.assertEqual(len(objects),5)
        self.assertIn('+0.40',objects[3].get('name'))
        with self.assertRaises(Problem):coupon(0,8)


class PreviewHTTPTests(_HTTP):
    def test_private_preview_second_session_coupon_and_no_jobs(self):
        self.cloud.store.create(workflow())
        self.server.previews.attach('fixture',fixture())
        self.server.print_projects.attach('fixture','ams',native_fixture(('Metadata/plate_1.png',png())))
        h=self.unlock();other=self.unlock()
        data={'mode':'ams','printer':'x1c','sizeMm':120,'colors':4}
        self.assertEqual(self.request('/api/print/preview/fixture',data)[0],401)
        self.assertEqual(self.request('/api/print/preview/fixture',data,dict(h,Origin='https://evil.test'))[0],403)
        self.assertEqual(self.request('/api/print/preview/fixture',data,dict(h,**{'X-FlashHook-CSRF':'wrong'}))[0],403)
        for mode in ('ams','no-ams'):
            data['mode']=mode
            status,headers,raw=self.request('/api/print/preview/fixture',data,other)
            self.assertEqual(status,200);self.assertEqual(headers['Content-Type'],'model/gltf-binary');self.assertEqual(headers['Cache-Control'],'no-store')
            self.assertEqual(len(glb_document(raw)[0]['scenes']),2 if mode=='ams' else 3)
        status,_,body=self.request('/api/print/native-views/fixture',{'mode':'ams'},other)
        self.assertEqual(status,200);self.assertEqual(json.loads(body)['images'][0]['plate'],1)
        status,headers,raw=self.request('/api/print/native-image/fixture',{'mode':'ams','view':'plate','plate':1},other)
        self.assertEqual((status,raw),(200,png()));self.assertEqual(headers['Content-Type'],'image/png')
        self.assertEqual(self.request('/api/print/native-image/fixture',{'mode':'ams','view':'../plate','plate':1},other)[0],400)
        self.assertEqual(self.request('/api/print/native-image/fixture',{'mode':'no-ams','view':'plate','plate':1},other)[0],404)
        status,headers,raw=self.request('/api/print/coupon/fixture',{'diameterMm':4,'lengthMm':8},other)
        self.assertEqual(status,200);self.assertEqual(headers['Content-Type'],'model/3mf')
        self.assertEqual(len(read_model(raw).findall(f'.//{{{CORE}}}object')),5)
        self.assertEqual(self.engine.posts,0)
        self.assertEqual(self.server.previews.read('fixture'),fixture())


for name in ('test_authenticated_web_workflow_and_no_logging','test_origin_host_csrf_auth_and_legacy_generation_boundaries','test_static_csp_and_loopback'):
    setattr(PreviewHTTPTests,name,None)
del _HTTP
