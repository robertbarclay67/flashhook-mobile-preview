"""Synthetic status fixtures only. No real CLI, credentials, network or devices."""
import json
import subprocess
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import private_link as link


class PrivateLinkTests(unittest.TestCase):
    def setUp(self):
        # An accidental unmocked live subprocess call must fail this test.
        guard = patch.object(link.subprocess, 'Popen', side_effect=AssertionError('unexpected CLI'))
        self.guard = guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(self.guard.assert_not_called)

    def test_local_control_plane_states(self):
        for state, expected in [('Starting', 'checking'), ('NoState', 'unknown'),
                                ('NeedsMachineAuth', 'offline'), ('NeedsLogin', 'offline'),
                                ('Stopped', 'offline'), ('unrecognized', 'unknown')]:
            self.assertEqual(link._classify({'BackendState': state, 'Self': {'Online': True}}), expected)
        for device, expected in [({'Online': True}, 'connected'),
                                 ({'Online': False}, 'offline'),
                                 ({'Online': True, 'Expired': True}, 'offline'),
                                 ({'Online': 'true'}, 'unknown'), ({'Online': 1}, 'unknown'),
                                 ({'Online': True, 'Expired': 'false'}, 'unknown'),
                                 ({}, 'unknown'), (None, 'unknown')]:
            result = link._classify({'BackendState': 'Running', 'Self': device})
            self.assertEqual(result, expected)
        self.assertEqual(link._classify(['Running']), 'unknown')

    @staticmethod
    def settle(cache):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            with cache.lock:
                if cache.started is None:
                    return cache.state
            time.sleep(.002)
        raise AssertionError('Simulated probe did not finish')

    def test_no_identifiers_or_peer_data_escape(self):
        fixture = dict(BackendState='Running', Self={'Online': True, 'HostName': 'redact-me'},
                       Peer={'private-peer': {'Online': True}}, AuthURL='https://example.invalid/secret',
                       TailscaleIPs=['100.64.0.9'], User={'98': {'LoginName': 'somebody@example.invalid'}})
        result = SimpleNamespace(returncode=0, stdout=json.dumps(fixture).encode())
        cache = link._Cache()
        with patch.object(link, '_cache', cache), patch.object(link, '_executable', return_value='/fixed/tailscale'), \
             patch.object(link.subprocess, 'run', return_value=result) as run:
            self.assertEqual(link.snapshot(), {'transport': 'tailscale', 'state': 'checking'})
            self.settle(cache)
            message = link.snapshot()
            self.assertEqual(message, {'transport': 'tailscale', 'state': 'connected'})
            message['state'] = 'tampered'
            self.assertEqual(link.snapshot()['state'], 'connected')
            run.assert_called_once_with(['/fixed/tailscale', 'status', '--json', '--peers=false'],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, shell=False, timeout=2,
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def test_cli_missing(self):
        with patch.object(link, '_executable', return_value=None), patch.object(link.subprocess, 'run') as run:
            self.assertEqual(link._probe(), 'unknown')
            run.assert_not_called()

    def test_failures_return_only_unknown(self):
        errors = [
            SimpleNamespace(returncode=1, stdout=b'private failure'),
            SimpleNamespace(returncode=0, stdout=b'not JSON'),
            SimpleNamespace(returncode=0, stdout=b'\xff'),
            SimpleNamespace(returncode=0, stdout=b'x' * (link._MAX_JSON + 1)),
            PermissionError('private path'),
            subprocess.TimeoutExpired('redacted', 2, output=b'private diagnostics')]
        with patch.object(link, '_executable', return_value='/fixed/tailscale'), \
             patch.object(link.subprocess, 'run', side_effect=errors):
            for _ in errors:
                cache = link._Cache()
                cache.get()
                self.assertEqual(self.settle(cache), 'unknown')
                self.assertEqual(cache.get(), 'unknown')

    def test_one_background_probe_per_ttl_and_no_stale_connected_result(self):
        started, release = Event(), Event()
        now = [0]

        def slow_probe():
            started.set()
            release.wait(2)
            return 'connected'

        probe = Mock(side_effect=slow_probe)
        cache = link._Cache(probe=probe, clock=lambda: now[0])
        try:
            self.assertEqual(cache.get(), 'checking')
            self.assertTrue(started.wait(1))
            for _ in range(100):
                self.assertEqual(cache.get(), 'checking')
            now[0] = 5
            self.assertEqual(cache.get(), 'unknown')
            probe.assert_called_once_with()
        finally:
            release.set()
        self.assertEqual(self.settle(cache), 'connected')
        now[0] += link._TTL - 1
        self.assertEqual(cache.get(), 'connected')
        probe.assert_called_once_with()
        now[0] += 1
        probe.side_effect = lambda: 'offline'
        self.assertEqual(cache.get(), 'checking')
        self.assertEqual(self.settle(cache), 'offline')
        self.assertEqual(probe.call_count, 2)

    def test_thread_launch_failure_is_cached_and_recovers(self):
        now = [0]
        cache = link._Cache(probe=lambda: 'offline', clock=lambda: now[0])
        with patch.object(link.threading.Thread, 'start', side_effect=RuntimeError('at capacity')) as start:
            self.assertEqual(cache.get(), 'unknown')
            self.assertEqual(cache.get(), 'unknown')
            start.assert_called_once()
        now[0] = link._TTL
        self.assertEqual(cache.get(), 'checking')
        self.assertEqual(self.settle(cache), 'offline')

class ExplicitDiscoveryTests(unittest.TestCase):
    def test_sanitized_only_private_network_peers(self):
        raw={'BackendState':'Running','Self':{'Online':True},
             'AuthURL':'https://secret.invalid','User':{'x':{'LoginName':'private@example.invalid'}},
             'Peer':{'nodekey:private':{'HostName':'Workshop-Tablet','OS':'android',
                'TailscaleIPs':['192.168.1.2','100.105.20.30','8.8.8.8'],
                'Online':True,'PublicKey':'secret','DNSName':'private.ts.net','UserID':123},
                'ignored':{'HostName':'<script>','TailscaleIPs':['100.64.0.6']},
                'expired':{'HostName':'pi','OS':'linux','TailscaleIPs':['fd7a:115c:a1e0::abcd'],
                           'Online':True,'Expired':True},
                'public':{'HostName':'Public','OS':'linux','TailscaleIPs':['8.8.8.8']}}}
        result=link._discovery_report(raw)
        self.assertEqual(result,dict(state='connected',truncated=False,peers=[
            dict(name='Workshop-Tablet',platform='android',address='100.105.20.30',online=True),
            dict(name='pi',platform='linux',address='fd7a:115c:a1e0::abcd',online=False)]))
        self.assertNotIn('secret',json.dumps(result))
        self.assertNotIn('private@example.invalid',json.dumps(result))

    def test_bounded_unknown_states_and_no_public_ips(self):
        self.assertEqual(link._discovery_report({'BackendState':'NeedsLogin','Peer':{'a':{}}}),
                         dict(state='offline',peers=[],truncated=False))
        for address in ['192.168.1.1','127.0.0.1','::1','fe80::1','fd00::4','100.128.1.2','100.63.0.1']:
            self.assertIsNone(link._peer_address([address]))
        raw={'BackendState':'Running','Self':{'Online':True},
             'Peer':{str(i):{'HostName':'peer-'+str(i),'OS':'linux','TailscaleIPs':['100.64.0.5']} for i in range(100)}}
        report=link._discovery_report(raw)
        self.assertEqual(len(report['peers']),64)
        self.assertTrue(report['truncated'])

    def test_fixed_cli_and_failure_no_leak(self):
        response=SimpleNamespace(returncode=0,stdout=b'{"BackendState":"Running","Self":{"Online":true},"Peer":{}}')
        with patch.object(link,'_executable',return_value='/fixed/tailscale'),patch.object(link.subprocess,'run',return_value=response) as run:
            self.assertEqual(link.discover(),dict(state='connected',peers=[],truncated=False))
            self.assertEqual(run.call_args.args[0],['/fixed/tailscale','status','--json'])
            self.assertFalse(run.call_args.kwargs['shell'])
            self.assertEqual(run.call_args.kwargs['timeout'],2)
        with patch.object(link,'_executable',return_value='/fixed/tailscale'),patch.object(link.subprocess,'run',side_effect=PermissionError('secret')):
            self.assertEqual(link.discover(),dict(state='unknown',peers=[],truncated=False))
