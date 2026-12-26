"""Explicit enrollment only. SSH verifies the host key; Qwen cannot edit routes."""
import base64
import os
from pathlib import Path
import re
import subprocess

from common import PROTOCOL, Problem, WorkerRefusal, canonical, identifier, strict_json
from worker import Worker


def load_config(path):
    config = strict_json(Path(path).read_text(encoding='utf-8'))
    if not isinstance(config, dict) or set(config) != {'director', 'nodes'} or not isinstance(config['nodes'], list) or not 1 <= len(config['nodes']) <= 16:
        raise ValueError('Config must declare a director and 1–16 explicitly enrolled nodes.')
    ids = set()
    for node in config['nodes']:
        if not isinstance(node, dict) or set(node) - {'id', 'label', 'capabilities', 'transport', 'sshAlias', 'python', 'root'}:
            raise ValueError('Unknown node configuration fields.')
        identifier(node.get('id'))
        if node['id'] in ids:
            raise ValueError('Node IDs must be unique.')
        ids.add(node['id'])
        if not isinstance(node.get('label'), str) or not 1 <= len(node['label']) <= 100:
            raise ValueError('Node label is required.')
        caps = node.get('capabilities')
        if not isinstance(caps, list) or not caps or len(caps) != len(set(caps)) or set(caps) - {'qwen', 'shapecast'}:
            raise ValueError('Only qwen and shapecast capabilities are implemented.')
        if node.get('transport') == 'ssh':
            # The alias is an administrator-enrolled ~/.ssh/config profile, never a URL.
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', node.get('sshAlias', '')):
                raise ValueError('SSH node needs a safe enrolled profile name.')
            if isinstance(node.get('root'), str) and node['root'].startswith('/'):
                if caps != ['qwen'] or not all(re.fullmatch(r'(?:/[a-zA-Z0-9_][a-zA-Z0-9_.-]*)+', node.get(k, '')) for k in ('root','python')):
                    raise ValueError('Linux workers require Qwen only and absolute simple paths.')
                continue
            for key in ('root', 'python'):
                if not re.fullmatch(r'[A-Za-z]:\\[A-Za-z0-9_ .\\-]+', node.get(key, '')) or '..' in node[key]:
                    raise ValueError('SSH paths must be absolute Windows paths without shell metacharacters or parent traversal.')
        elif node.get('transport') == 'local':
            if any(k in node for k in ('sshAlias', 'root', 'python')):
                raise ValueError('Local nodes cannot override worker executables or paths.')
        else:
            raise ValueError('Transport must be local or ssh.')
    director = next((n for n in config['nodes'] if n['id'] == config['director']), None)
    if not director or 'qwen' not in director['capabilities']:
        raise ValueError('Director must be an enrolled Qwen node.')
    # Avoid representing the same physical adapter as independent capacity.
    identities = [('local',) if n['transport'] == 'local' else ('ssh', n['sshAlias'].lower()) for n in config['nodes']]
    if len(identities) != len(set(identities)):
        raise ValueError('Declare each physical local host or SSH profile once, with all of its capabilities.')
    return config


class NodeClient:
    def __init__(self, spec, state_dir, worker=None):
        self.spec = spec
        self.worker = worker or (Worker(state_dir, spec['id'], spec['capabilities']) if spec['transport'] == 'local' else None)

    def call(self, operation, **data):
        request = dict(data, protocol=PROTOCOL, nodeId=self.spec['id'], operation=operation)
        encoded = canonical(request).encode()
        if len(encoded) > 65536:
            raise Problem(413, 'Node request exceeds 64 KiB.')
        if self.worker:
            reply = self.worker.handle(request)
        else:
            node = self.spec
            root = node['root'].rstrip('\\')
            # Only trusted config values enter this fixed command. Project/model
            # content travels exclusively over stdin, never shell interpolation.
            script = ("$ErrorActionPreference='Stop'; & '" + node['python'] + "' '" + root +
                      "\\my-ai-cloud\\worker.py' --node-id '" + node['id'] + "' --capabilities '" +
                      ','.join(node['capabilities']) + "' --state-dir '" + root + "\\worker-state'")
            command = base64.b64encode(script.encode('utf-16le')).decode()
            remote = ['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', command]
            if root.startswith('/'):
                remote = [node['python'], root + '/my-ai-cloud/worker.py', '--node-id', node['id'],
                          '--capabilities', 'qwen', '--state-dir', root + '/worker-state']
            ssh = str(Path(os.environ.get('WINDIR', r'C:\Windows')) / 'System32' / 'OpenSSH' / 'ssh.exe') if os.name == 'nt' else 'ssh'
            try:
                completed = subprocess.run([ssh, '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                    '-o', 'ForwardAgent=no', '-o', 'ClearAllForwardings=yes', '-o', 'ConnectTimeout=8',
                    node['sshAlias'], *remote],
                    input=encoded, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30 if operation == "health" else 210,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                if completed.returncode or len(completed.stdout) > 2 * 1024 * 1024:
                    raise ValueError()
                reply = strict_json(completed.stdout)
            except (OSError, subprocess.TimeoutExpired, ValueError):
                raise Problem(502, 'Enrolled worker is unreachable or failed. Verify its pinned SSH host key, key-based access and installation. No retry was made.') from None
        if not isinstance(reply, dict):
            raise Problem(502, 'Worker returned an invalid response.')
        if 'error' in reply:
            # Worker emits local diagnostics only; no stderr or raw engine body.
            if (reply.get('notSubmitted') is True and reply.get('refusal') in WorkerRefusal.CODES and
                    reply.get('protocol') == PROTOCOL and reply.get('nodeId') == self.spec['id']):
                raise WorkerRefusal(str(reply['error'])[:500], reply['refusal'], reply.get('status', 409))
            raise Problem(reply.get('status', 502), str(reply['error'])[:500])
        if reply.get('protocol') != PROTOCOL or reply.get('nodeId') != self.spec['id'] or 'result' not in reply:
            raise Problem(403, 'Response did not match the enrolled worker identity and protocol.')
        return reply['result']
