import json
from pathlib import Path
import unittest
from unittest.mock import patch
from test_cloud import Engine, test_temp, wait_for
from common import Problem, PROTOCOL, canonical
from coordinator import Store, Coordinator
from nodes import NodeClient, load_config
from worker import Worker

class DirectoryTests(unittest.TestCase):
    def setUp(self):
        temp = test_temp()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.file = root/'cluster.json'
        self.local = dict(id='damien', label='Local', capabilities=['qwen','shapecast'], transport='local')
        self.pi = dict(id='pi', label='Pi', capabilities=['qwen'], transport='ssh',
                       sshAlias='qwen-pi', python='/usr/bin/python3', root='/opt/flashhook')
        self.config = dict(nodes=[self.local,self.pi],director='damien')
        self.store = Store(root/'test.db')
        self.engine = Engine()
        self.clients = {n['id']:NodeClient(n, root, Worker(root,n['id'],n['capabilities'],self.engine,
                                  lambda:'fixture-secret-long-123')) for n in self.config['nodes']}
        self.cloud = Coordinator(self.config,self.clients,self.store,poll_interval=.05)
        self.addCleanup(self.cloud.close)


    def test_posix(self):
        self.file.write_text(json.dumps(self.config))
        node = NodeClient(load_config(self.file)['nodes'][1], '.')
        with patch('nodes.subprocess.run') as run:
            run.return_value.returncode=0
            run.return_value.stdout=canonical(dict(protocol=PROTOCOL,nodeId='pi',result={})).encode()
            node.call('plan',brief='private prompt')
            args=run.call_args.args[0]
            self.assertIn('StrictHostKeyChecking=yes',args)
            self.assertIn('/opt/flashhook/my-ai-cloud/worker.py',args)
            self.assertNotIn('private prompt',' '.join(args))
            self.assertIn(b'private prompt',run.call_args.kwargs['input'])

    def test_bad_path_and_capability(self):
        for key,value in [('python','/usr/bin/python;date'),('root','/tmp/../bin'),('capabilities',['shapecast'])]:
            with patch.dict(self.pi,{key:value}):
                self.file.write_text(json.dumps(self.config))
                with self.assertRaises(ValueError):load_config(self.file)

    def test_unavailable(self):
        with patch.object(self.clients['pi'],'call',side_effect=Problem(502,'offline')):
            self.assertIsNone(self.cloud.directory()['split'])
            with self.assertRaises(Problem):self.cloud.create('test','','damien','pi',split=True)
        self.assertEqual(self.store.list(),[])
        with self.assertRaises(Problem):self.cloud.create('test','','damien','damien',split=True)

    def test_reserved(self):
        self.store.reserve_gpu('damien','existing','uncertain')
        self.assertIsNone(self.cloud.directory()['split'])
        self.assertTrue(self.store.owns_gpu('damien','existing'))

    def test_split(self):
        self.engine.overlap=True
        self.assertEqual(self.cloud.directory()['split'],dict(assetNode='damien',textNode='pi'))
        with patch.object(self.clients['pi'],'call',wraps=self.clients['pi'].call) as remote:
            wid=self.cloud.create('Create a harbor buoy and an introduction.','','damien','pi',split=True)['workflowId']
            read=lambda:self.store.get(wid)
            wait_for(read,lambda w:w['state']=='awaiting_review')
            self.cloud.prepare(wid,{},'owner')
            w=wait_for(read,lambda w:w['state']=='awaiting_approval')
            self.assertEqual(self.engine.posts,0)
            self.cloud.start(wid,w['review']['id'],True,'owner')
            wait_for(read,lambda w:w['tasks']['writing']['state']=='completed' and w['tasks']['asset'].get('jobId'))
            self.assertEqual([c.args[0] for c in remote.call_args_list][-2:],['plan','write'])
            self.assertTrue(self.engine.submit_seen.is_set() and self.engine.write_seen.is_set())
            self.assertEqual(self.engine.posts,1)
