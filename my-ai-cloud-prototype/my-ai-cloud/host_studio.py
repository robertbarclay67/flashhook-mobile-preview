"""Opt-in coordinator Studio adapter. No listener, pairing secret or printer controls."""
import os
import re
import threading
import time
from types import SimpleNamespace

import telemetry
from common import Problem
from maintenance import idle
from slice_client import StudioShare
from slicing import PROFILE, require

HOST = 'local-studio'


class _LocalShare(StudioShare):
    @property
    def root(self):
        return self.folder / HOST


def _interactive():
    """Only a non-elevated process already on the active Windows console."""
    if os.name != 'nt':
        return False
    try:
        import ctypes
        from gpu_windows import _session
        api = ctypes.windll
        session = _session(os.getpid())
        return (0 < session < 0xffffffff and session == api.kernel32.WTSGetActiveConsoleSessionId()
                and not api.shell32.IsUserAnAdmin() and bool(api.user32.GetShellWindow()))
    except (AttributeError, OSError, RuntimeError):
        return False


class HostStudio:
    def __init__(self, jobs):
        self.jobs = jobs
        self.cloud = jobs.server.coordinator
        self.share = _LocalShare(jobs.store.path.resolve().parent)
        self.share.enabled.set()  # process() still requires a persisted host opt-in below
        self.probe = self.thread = None
        self.closed = False

    def _enabled(self):
        with self.jobs.store.connection() as db:
            return db.execute('SELECT enabled FROM studio_settings WHERE id=1').fetchone() == (1,)

    def _spec(self):
        return next((n for n in self.cloud.config['nodes'] if n['transport'] == 'local'), {})

    def capability(self):
        # Probe bundled profiles outside the directory and scheduler locks.
        with self.jobs.lock:
            status = self.share.previous
            if (not self.closed and (not self.probe or not self.probe.is_alive())
                    and (not status or time.monotonic() - self.share.checked > 45)):
                self.probe = threading.Thread(target=self.share.capability, name='studio-detect', daemon=True)
                self.probe.start()
            result = dict(id=HOST, label=self._spec().get('label','Coordinator'),
                          ready=False, printers=[], message='Checking coordinator Studio profiles.')
            if status:
                result.update(ready=status.get('ready') is True, printers=list(status.get('printers', [])),
                              message=status.get('message','').replace('on the laptop','on the coordinator'))
            if self.thread and self.thread.is_alive():
                result.update(ready=False, message='Coordinator is slicing a plate.')
            return result

    def _valid(self, row):
        require(row and row['node'] == HOST and row['profile'] == PROFILE
                and row.get('storageId') == 'plate_' + row['id']
                and re.fullmatch('[0-9a-f]{32}', row['id']))
        batch = self.jobs.batches._get(row['workflowId'])
        require(batch and batch['id'] == row['batch'] and batch['stage'] == 'prepared'
                and row['id'] in batch['variants'][row['mode']]['plates']
                and batch['jobId'] == row['jobId']
                and self.jobs.asset(row['workflowId'], row['jobId'])['state'] == 'completed')

    def tick(self):
        """Claim one prepared local plate only. Leave other workers to normal polling."""
        jobs, cloud = self.jobs, self.cloud
        if self.closed or not self._enabled() or not self.capability()['ready']:
            return
        load = telemetry.sample()
        if load.get('gpu', 0) >= 80 or load.get('cpu', 0) >= 90 or load.get('memory', 0) >= 90:
            return
        if not cloud._gate.acquire(False):
            return
        try:
            if not jobs.lock.acquire(False):
                return
            try:
                if (self.closed or jobs.stop.is_set() or jobs.server.draining or cloud.stop.is_set()
                        or cloud.scheduler_error or cloud._busy or cloud.text_running or cloud.print_active
                        or cloud._polling or HOST in jobs.active or not self._enabled()):
                    return
                row = next((r for r in jobs.rows() if (r['node'] == HOST or jobs.batches.accepts(r,HOST)) and r.get('storageId')
                            and r['stage'] == 'queued' and r['printer'] in self.share.previous['printers']), None)
                if not row or not idle(jobs.store):
                    return
                spec = self._spec()
                node = spec.get('id')
                rules=getattr(cloud,'sharing',None)
                if rules and rules.reason(node,'studio'):return
                if not node or cloud.node_locks[node].locked():
                    return
                if 'shapecast' in spec['capabilities']:
                    # Only the on-host worker ledger. Never probe external providers here.
                    client = cloud.clients[node]
                    if not client.worker or client.call('capacity')['available'] is not True:
                        return
                try:
                    if row['node'] != HOST:
                        jobs.batches.assign(row, HOST)
                    self._valid(row)
                except Problem:
                    jobs.set_stage(row,'blocked','The current model no longer matches this plate.')
                    return
                if not jobs.server.print_slot.acquire(False):
                    return
                try:
                    cloud.begin_print()
                    cloud._busy.add(node)
                    jobs.set_stage(row, 'slicing', 'Preparing this plate in coordinator Bambu Studio.')
                    jobs.active[HOST] = dict(id=row['id'], wid=row['storageId'], last=time.monotonic(),
                                             image=bytearray(), downloaded=False)
                    self.thread = threading.Thread(target=self._run, args=(row, node), name='studio-host')
                    self.thread.start()
                except Exception:
                    self._release(node, row)
                    raise
            finally:
                jobs.lock.release()
        finally:
            cloud._gate.release()

    def _release(self, node, row):
        try:
            # Uncertain results are never replayed, even across a restart.
            if HOST in self.jobs.active:
                self.jobs.set_stage(row, 'blocked', 'Local slicing interrupted. Inspect the coordinator before retrying.')
        finally:
            self.cloud._busy.discard(node)
            self.cloud.end_print()
            self.jobs.server.print_slot.release()

    def _run(self, row, node):
        # Reuse exactly the paired worker's validation, image bounds, samples,
        # digest verification, CLI and receipt policy. No network transport.
        client = SimpleNamespace()
        def local(action, **data):
            if action == 'slice-error' and isinstance(data.get('reason'),str):
                data['reason'] = data['reason'].replace('laptop','coordinator').replace('Laptop','Coordinator')
            with self.jobs.lock:
                return self.jobs.request(HOST, client, dict(action=action, **data))
        try:
            task = dict(id=row['id'], printer=row['printer'], sizeMm=row['sizeMm'],
                        profile=PROFILE, sha256=row['inputSha256'])
            if row['mode'] != 'stl':
                task['mode'] = row['mode']
            self.share.process(task, local, dict, lambda _: None, threading.Event())
        finally:
            with self.cloud._gate, self.jobs.lock:
                self._release(node, row)

    def relative_path(self, plate_id):
        require(isinstance(plate_id,str) and re.fullmatch('[a-f0-9]{32}',plate_id))
        return f'{HOST}/{plate_id}/plate.gcode.3mf'

    def open_approved(self, plate_id, sha256):
        path = self.relative_path(plate_id)
        with self.jobs.lock:
            require(self._enabled() and not self.closed)
            row = self.jobs.get('plate_' + plate_id)
            self._valid(row)
            require(row['stage']=='approved' and row['stats']['sha256']==sha256)
            record = dict(id=plate_id, sha256=sha256)
            try:
                self.share.verified_path(record)
                if not _interactive():
                    return dict(opened=False, path=path, message='Open the verified file manually from the coordinator state folder.')
                self.share.open_for_review(record)
            except (ValueError, OSError):
                raise Problem(409,'The approved file or Studio is unavailable. Check the coordinator.') from None
        return dict(opened=True, path=path, message='Opened for review only. Printing stays manual.')

    def shutdown(self):
        with self.jobs.lock:
            self.closed = True
            thread = self.thread
        if thread:
            thread.join()
