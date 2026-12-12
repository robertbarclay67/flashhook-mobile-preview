"""Durable two-task coordinator. Engine work never holds the web request open."""
from concurrent.futures import ThreadPoolExecutor
import copy
from pathlib import Path
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager

from common import Problem, canonical, identifier, strict_json, text, validate_plan

TERMINAL = {'completed', 'failed', 'cancelled'}
SUCCESS = {'completed', 'succeeded'}


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self.connection() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS workflows (id TEXT PRIMARY KEY, data TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS gpu_reservations (node TEXT PRIMARY KEY, workflow TEXT NOT NULL, phase TEXT NOT NULL, expires REAL, updated REAL NOT NULL)')

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, workflow_id):
        identifier(workflow_id)
        with self.connection() as db:
            row = db.execute('SELECT data FROM workflows WHERE id=?', (workflow_id,)).fetchone()
        if not row:
            raise Problem(404, 'Workflow was not found.')
        return strict_json(row[0])

    def list(self):
        with self.connection() as db:
            return [strict_json(r[0]) for r in db.execute('SELECT data FROM workflows ORDER BY rowid DESC LIMIT 100')]

    def create(self, workflow):
        with self.connection() as db:
            if db.execute('SELECT COUNT(*) FROM workflows').fetchone()[0] >= 100:
                raise Problem(409, 'Prototype workflow limit reached. Archive this state folder before starting a new one.')
            db.execute('INSERT INTO workflows VALUES (?,?)', (workflow['id'], canonical(workflow)))

    def change(self, workflow_id, action):
        with self.lock, self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT data FROM workflows WHERE id=?', (identifier(workflow_id),)).fetchone()
            if not row:
                raise Problem(404, 'Workflow was not found.')
            workflow = strict_json(row[0])
            result = action(workflow)
            workflow['updated'] = time.time()
            if workflow.get('tasks', {}).get('asset', {}).get('state') in ('completed', 'failed', 'cancelled'):
                # Completion and release must be visible in the same transaction.
                db.execute('DELETE FROM gpu_reservations WHERE workflow=?', (workflow_id,))
            db.execute('UPDATE workflows SET data=? WHERE id=?', (canonical(workflow), workflow_id))
            return result


    def reserve_gpu(self, node, workflow_id, phase, expires=None):
        with self.lock, self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT workflow FROM gpu_reservations WHERE node=?', (node,)).fetchone()
            if row and row[0] != workflow_id:
                return False
            db.execute('INSERT OR REPLACE INTO gpu_reservations VALUES (?,?,?,?,?)', (node, workflow_id, phase, expires, time.time()))
            return True

    def owns_gpu(self, node, workflow_id):
        with self.connection() as db:
            row = db.execute('SELECT workflow FROM gpu_reservations WHERE node=?', (node,)).fetchone()
            return bool(row and row[0] == workflow_id)

    def release_gpu(self, workflow_id):
        with self.lock, self.connection() as db:
            db.execute('DELETE FROM gpu_reservations WHERE workflow=?', (workflow_id,))

    def reservations(self):
        with self.connection() as db:
            return [dict(nodeId=r[0], workflowId=r[1], phase=r[2], expires=r[3]) for r in db.execute('SELECT node,workflow,phase,expires FROM gpu_reservations')]

    def reset_reservations(self):
        with self.lock, self.connection() as db:
            db.execute('DELETE FROM gpu_reservations')


from scheduler import Coordinator
