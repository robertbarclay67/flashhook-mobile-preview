import json
import unittest
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from unittest.mock import Mock
from unittest.mock import patch
from test_cloud import test_temp, Engine, PLAN
from worker import Worker
from common import PROTOCOL
import hardware
import discovery


class HardwareTests(unittest.TestCase):
    def test_optional_hardware_fields_and_missing(self):
        value = discovery.fixture('bc250')
        value['hardware'] = dict(cpuModel='AMD BC-250', cpuTempC=48, gpuTempC=True,
                                 activeCUs=40, cuSource='Vulkan', cuWriteMode=3,
                                 vramTotalMiB=8192, vramUsedMiB=9000,
                                 gpuPciId='1002:13fe', path='secret',
                                 ramAvailableMiB=-1, sampledAt=1000)
        raw = discovery.sanitize(value)['hardware']
        self.assertEqual(raw['activeCUs'],40)
        self.assertEqual(raw['cpuTempC'],48)
        self.assertNotIn('gpuTempC',raw)
        self.assertNotIn('vramUsedMiB',raw)
        self.assertNotIn('ramAvailableMiB',raw)
        self.assertNotIn('secret',json.dumps(raw))
        self.assertNotIn('activeCUs',hardware.sanitize(dict(activeCUs=40,cuWriteMode=3)))
        self.assertNotIn('hardware',discovery.sanitize(discovery.fixture('pi')))

    def test_vulkan_only_matching_physical_gpu(self):
        output = '''GPU0:
VkPhysicalDeviceProperties:
    vendorID = 0x1002
    deviceID = 0x13fe
    deviceName = AMD Radeon Graphics (RADV CYAN_SKILLFISH)
VkPhysicalDeviceShaderCoreProperties2AMD:
    activeComputeUnitCount = 40
GPU1:
    vendorID = 0x10005
    deviceID = 0x0000
    deviceName = llvmpipe
'''
        self.assertEqual(hardware.vulkan_report(output,'0x1002','0x13fe')['activeCUs'],40)
        self.assertEqual(hardware.vulkan_report(output,'0x1002','0x9999'),{})
        self.assertEqual(hardware.vulkan_report(output+output,'0x1002','0x13fe'),{})
        self.assertNotIn('activeCUs',hardware.vulkan_report(output.replace('    activeComputeUnitCount = 40',''),'0x1002','0x13fe'))

    def test_ollama_counters_validated_after_success(self):
        engine = Engine()
        def measured(*args, **kwargs):
            reply=engine(*args,**kwargs)
            if args[1]=='/api/chat':
                reply.update(eval_count=50,eval_duration=2000000000,
                             total_duration=2500000000,prompt_eval_count=100,
                             prompt_eval_duration=400000000,load_duration=100000000)
            return reply
        with test_temp() as folder:
            worker=Worker(folder,'test',['qwen'],transport=measured)
            result=worker.handle(dict(protocol=PROTOCOL,nodeId='test',operation='plan',brief='Make a lighthouse'))
            self.assertEqual(result['result'],PLAN)
            self.assertEqual(worker.performance['evalCount'],50)
            self.assertEqual(worker.performance['operation'],'plan')
            self.assertEqual(worker.performance['evalNs'],2000000000)
            self.assertIsNone(hardware.performance({'operation':'write','sampledAt':1,'evalCount':1,'evalNs':0,'totalNs':1}))
            self.assertNotIn('prompt',hardware.performance(dict(worker.performance,prompt='secret')))

    def test_inventory_only_not_a_dispatch_grant(self):
        report=discovery.fixture('laptop')
        candidates=set(discovery.TOOLS)-discovery.ADAPTERS
        for name in candidates:
            report['tools'][name]=dict(detected=True,compatible=True,shared=True,available=True)
        safe=discovery.describe(report,('qwen','bambu'),('qwen','bambu'))
        for name in candidates:
            self.assertTrue(safe['tools'][name]['detected'])
            self.assertFalse(safe['tools'][name]['compatible'])
            self.assertFalse(safe['tools'][name]['available'])

    def test_pinokio_source_probe_is_bounded_and_does_not_execute_recipes(self):
        with test_temp() as folder:
            home=Path(folder)
            root=home/'pinokio/api/comfyui.pinokio.git/ComfyUI'
            root.mkdir(parents=True)
            (root/'main.py').write_text('raise RuntimeError("must not execute")')
            self.assertEqual(discovery._source_installs(home),set())
            (root/'server.py').touch()
            (root/'comfy').mkdir()
            wan=home/'pinokio/api/wan2gp-amd.git/app'
            wan.mkdir(parents=True)
            (wan/'wgp.py').touch()
            (wan/'requirements.txt').touch()
            self.assertEqual(discovery._source_installs(home),{'comfyui','wan2gp'})

    def test_comfy_api_probe_not_execution_grant(self):
        response=Mock(status=200)
        response.getheader.return_value='application/json'
        response.read.return_value=b'{"system":{"comfyui_version":"0.5"},"devices":[]}'
        conn=Mock()
        conn.getresponse.return_value=response
        with patch('http.client.HTTPConnection',return_value=conn):
            self.assertTrue(discovery._comfy_api())
            conn.request.assert_called_once_with('GET','/system_stats')
            conn.close.assert_called_once()
        v=discovery.fixture('laptop')
        v['tools']['comfyui']=dict(detected=True,localApi=True,compatible=True)
        t=discovery.describe(v,['comfyui'],['comfyui'])['tools']['comfyui']
        self.assertTrue(t['localApi'])
        self.assertFalse(t['compatible'])
        self.assertFalse(t['available'])
        self.assertFalse(t['shared'])  # an unimplemented adapter is never granted

    def test_perf_sharing_with_inventory_only(self):
        import test_outbound
        t=test_outbound.OutboundTests()
        self.addCleanup(t.doCleanups)
        t.setUp()
        t.pair()
        sample=dict(operation='write',sampledAt=1,evalCount=30,evalNs=1000000000,totalNs=2000000000,prompt='private')
        t.agent('poll',ready=True,performance=sample)
        self.assertIsNone(t.ui('snapshot')['devices'][t.nid]['performance'])
        t.agent('poll',ready=True,inventory=discovery.fixture('laptop'),performance=sample)
        p=t.ui('snapshot')['devices'][t.nid]['performance']
        self.assertEqual(p['evalCount'],30)
        self.assertNotIn('prompt',p)
        t.agent('poll',ready=True,inventory=None,performance=sample)
        self.assertIsNone(t.ui('snapshot')['devices'][t.nid]['performance'])

    def test_flatpak_presence_without_running_app(self):
        # A Linux fixture must not mutate the process-wide os.name/sys.platform.
        # PurePosixPath works even when this test runs on Windows.
        class LinuxFixturePath(PurePosixPath):
            active = None

            @classmethod
            def home(cls):
                return cls('/home/fixture')

            def is_dir(self):
                return self.as_posix() == self.active

        with patch('discovery._local_file',return_value=False), \
             patch('discovery._source_installs',return_value=set()), \
             patch('discovery.os',SimpleNamespace(name='posix')), \
             patch('discovery.sys',SimpleNamespace(platform='linux')), \
             patch('discovery.Path',LinuxFixturePath):
            for root in (None, '/var/lib/flatpak/app', '/home/fixture/.local/share/flatpak/app'):
                with self.subTest(root=root):
                    LinuxFixturePath.active = (root+'/com.orcaslicer.OrcaSlicer/current/active'
                                               if root else None)
                    self.assertEqual(discovery._installs(),{'orca'} if root else set())


if __name__=='__main__':
    unittest.main()
