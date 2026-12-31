"""Only synthetic measurements and local fixture transport. No live tools."""
import json
from pathlib import Path
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import test_cloud
import test_outbound
import discovery as d


class DiscoveryTests(unittest.TestCase):
    def test_four_simulated_devices(self):
        self.assertEqual(d.fixture('pi')['arch'], 'arm64')
        self.assertEqual(d.fixture('bc250')['gpu'], 'amd')
        host = d.fixture('workstation')
        self.assertEqual(host['freeVramMiB'], 5632)
        self.assertTrue(host['tools']['shapecast']['available'])
        self.assertFalse(host['tools']['resolve']['available'])
        worker = d.fixture('laptop')
        self.assertTrue(worker['tools']['bambu']['available'])
        self.assertTrue(worker['tools']['orca']['detected'])
        self.assertFalse(worker['tools']['orca']['compatible'])

    def test_only_known_fields_leave_a_device(self):
        value = d.fixture('laptop')
        value.update(arch='secret', path='secret', gpu=['secret'], cpuThreads=True,
                     ramMiB=-1, vramMiB=1, freeVramMiB=2)
        value['tools']['secret'] = {'available':True}
        value['tools']['orca'].update(compatible=True, token='secret', shared=True)
        data = d.sanitize(value)
        self.assertNotIn('secret', json.dumps(data))
        self.assertEqual(data['tools']['orca'], {'detected':True, 'compatible':False})
        self.assertNotIn('available', data['tools']['bambu'])
        for name in ('cpuThreads','ramMiB','freeVramMiB'):
            self.assertIsNone(data[name])
        self.assertIsNone(d.sanitize({'tools':[]}))
        self.assertIsNone(d.sanitize(None))

    def test_approved_probes_are_independent(self):
        with patch('discovery._gpu',return_value=('nvidia',8192,7010)), \
             patch('discovery._installs',return_value={'resolve','orca'}), \
             patch('discovery._ram',side_effect=OSError('secret')), \
             patch('discovery._studio',return_value=True), \
             patch('vram.read_json',return_value={'models':[{'name':'qwen3:4b'}, {'name':'secret'}]}) as read:
            result = d.discover()
            read.assert_called_once_with(11434,'/api/tags')
        self.assertNotIn('secret',json.dumps(result))
        self.assertIsNone(result['ramMiB'])
        self.assertEqual(result['freeVramMiB'],7010)
        for name in ('qwen','bambu'):
            self.assertTrue(result['tools'][name]['compatible'])
        self.assertFalse(result['tools']['resolve']['compatible'])

    def test_agent_permission_binds_to_current_pairing(self):
        with test_cloud.test_temp() as tmp:
            perm=d.Permission(Path(tmp))
            perm.cache=Mock()
            perm.cache.get.return_value=d.fixture('pi')
            self.assertIsNone(perm.report())
            perm.cache.get.assert_not_called()
            perm.pair.write_bytes(b'fixture-A')
            perm.set(True)
            self.assertEqual(perm.report()['arch'],'arm64')
            perm.pair.write_bytes(b'fixture-B')
            self.assertIsNone(perm.report())
            perm.set(True)
            perm.set(False)
            self.assertIsNone(perm.report())

    def test_host_reservation_and_local_only(self):
        snap = dict(nodes=[dict(id='pc',transport='local',capabilities=['shapecast']),
                           dict(id='remote',transport='ssh')],devices={'pc':{}},
                    reservations=[dict(nodeId='pc')])
        probes={'pc':SimpleNamespace(get=lambda:(d.fixture('workstation'),{'qwen','shapecast'})),
                'remote':Mock()}
        d.include_host(snap, probes)
        tools=snap['devices']['pc']['inventory']['tools']
        self.assertTrue(tools['shapecast']['shared'])
        self.assertFalse(tools['qwen']['shared'])
        self.assertFalse(tools['shapecast']['available'])
        snap['reservations'].clear()
        d.include_host(snap, probes)
        self.assertTrue(snap['devices']['pc']['inventory']['tools']['shapecast']['available'])
        probes['remote'].get.assert_not_called()

    def test_auth_poll_does_not_grant_advertised_permissions(self):
        test = test_outbound.OutboundTests()
        self.addCleanup(test.doCleanups)
        test.setUp()
        test.pair()
        def read():
            return test.ui('snapshot')['devices'][test.nid]['inventory']
        self.assertIsNone(read())
        test.agent('poll',ready=True, inventory=d.fixture('laptop'))
        tools=read()['tools']
        self.assertTrue(tools['qwen']['available'])
        self.assertFalse(tools['bambu']['shared'])
        self.assertFalse(tools['bambu']['available'])
        test.server.paired.workers[test.nid].sampled -= 16
        self.assertIsNone(read())
        test.agent('poll',ready=True, inventory=d.fixture('laptop'))
        test.agent('poll',ready=True)
        self.assertIsNone(read())

    def test_busy_and_old_agent_unavailable(self):
        c=SimpleNamespace(sampled=0,ready=True,studio={'ready':True},revision='old',
                          pending=None,slicing=False,inventory=d.fixture('laptop'))
        self.assertFalse(d.worker_inventory(c,1,'new')['tools']['bambu']['available'])
        self.assertTrue(d.worker_inventory(c,1,'old')['tools']['bambu']['available'])
        c.slicing=True
        self.assertFalse(d.worker_inventory(c,1,'old')['tools']['qwen']['available'])
        self.assertIsNone(d.worker_inventory(c,15,'old'))

    def test_linux_inventory_tracks_ready_without_studio_revision(self):
        c=SimpleNamespace(sampled=0,ready=True,studio={},revision=None,
                          pending=None,slicing=False,agent={'mode':'qwen'},inventory=d.fixture('bc250'))
        self.assertTrue(d.worker_inventory(c,1,'managed')['tools']['qwen']['available'])
        c.agent={'mode':'telemetry'}
        c.ready=False
        self.assertFalse(d.worker_inventory(c,1,'managed')['tools']['qwen']['shared'])

    def test_in_flight_probe_is_not_restarted(self):
        seen, done = threading.Event(), threading.Event()
        def probe():
            seen.set()
            done.wait(1)
        cache=d.Cache(Mock(side_effect=probe))
        try:
            self.assertIsNone(cache.get())
            self.assertTrue(seen.wait(1))
            self.assertIsNone(cache.get())
            self.assertIsNone(cache.refresh())
            self.assertEqual(cache.probe.call_count,1)
        finally:
            done.set()


    def test_rescan_refreshes_cache_and_is_rate_limited(self):
        from time import monotonic
        seen=threading.Event()
        cache=d.Cache(lambda:seen.set() or d.fixture('laptop'))
        cache.next=monotonic()+60
        self.assertIsNone(cache.get())
        self.assertFalse(seen.is_set())
        cache.refresh()
        self.assertTrue(seen.wait(1))
        with cache.lock:
            previous=cache.last_forced
        cache.refresh()
        self.assertEqual(cache.last_forced,previous)
