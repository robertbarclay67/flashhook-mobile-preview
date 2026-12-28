"""Pure tests. Never touch a real desktop, task scheduler, process or GPU."""
from contextlib import nullcontext
import ctypes as c
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import gpu_windows as win


def identity(start=101, session=2):
    return f"{start}.{session}." + 'c' * 64


ROW = dict(pid=1468, name='Bambu Studio', app='bambu', identity=identity())


class Inventory(unittest.TestCase):
    def test_dedicated_usage_by_process_is_not_a_capacity_measurement(self):
        mib = 1048576
        usages = win._totals([('pid_2248_luid_X',12714*mib), ('pid_1468_luid_X',600*mib),
                              ('pid_1468_luid_Y',169*mib), ('pid_21292_luid_X',435*mib),
                              ('unrelated',1), ('pid_35_luid_X',float('nan')), ('pid_12_luid_X',0)])
        self.assertEqual(usages, {2248:12714,1468:769,21292:435})

    def test_pdh_converts_dedicated_bytes_ignoring_bad_status(self):
        from telemetry import Item, Value
        items=(Item*2)(Item('pid_21292_luid_0',Value(0,435*1048576)),
                       Item('pid_35_luid_0',Value(6,362*1048576)))
        def query(counter, flags, size, count, output):
            self.assertEqual(flags,0x1200)
            size._obj.value=c.sizeof(items)
            count._obj.value=2
            if output is None:return 0x800007d2
            c.memmove(output,items,c.sizeof(items))
            return 0
        api=Mock()
        api.pdh.PdhOpenQueryW.return_value=0
        api.pdh.PdhAddCounterW.return_value=1
        api.pdh.PdhAddEnglishCounterW.return_value=0
        api.pdh.PdhCollectQueryData.return_value=0
        api.pdh.PdhGetFormattedCounterArrayW.side_effect=query
        with patch.object(c,'windll',api,create=True):
            self.assertEqual(win._usage(),{21292:435})
        api.pdh.PdhCloseQuery.assert_called_once()

    def test_unapproved_or_unverified_rows_never_offer_a_close(self):
        # Replace the module-level OS check only, preserving pathlib semantics.
        with patch.object(win,'os',new=Mock()) as runtime, \
             patch.object(win,'_processes',return_value={2248:'dwm.exe',1468:'bambu-studio.exe',
                                                         77:'bambu-studio.exe',66:'python.exe'}), \
             patch.object(win,'_usage',return_value={2248:12714,1468:769,77:435,66:88,99:9}), \
             patch.object(win,'_options_ok',return_value=True), \
             patch.object(win,'_handle',side_effect=lambda pid:nullcontext(pid)), \
             patch.object(win,'_verify',side_effect=[identity(), PermissionError('private path')]):
            runtime.name = 'nt'
            rows = win.Desktop().scan()
        self.assertEqual([r['app'] for r in rows], [None, 'bambu', None, None])
        self.assertEqual([r['usedMiB'] for r in rows], [12714,769,435,88])
        self.assertEqual(rows[1],dict(ROW,usedMiB=769,reason=''))
        self.assertNotIn('private path',json.dumps(rows))
        self.assertTrue(all(r['reason'] and not r['identity'] for r in rows if not r['app']))

    def test_title_and_remembered_save_or_discard_protect_work(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ,APPDATA=root):
            path = Path(root)/'BambuStudio'/'BambuStudio.conf'
            path.parent.mkdir()
            title='Boat - BambuStudio'
            self.assertFalse(win._clean('bambu',title))
            path.write_text('partial')
            self.assertFalse(win._clean('bambu',title))
            for choice in [{'save_project_choise':'no'},{'save_project_choise':'yes'},
                           {'save_preset_choise':'0'}, {'save_project_choise':''}]:
                path.write_text(json.dumps({'app':choice})+'\n# checksum')
                self.assertEqual(win._clean('bambu',title), choice.get('save_project_choise')=='')
            for protected in ['* '+title,'Print','Save changes?','Untitled - BambuStudio','New Project - BambuStudio','Sending - BambuStudio*','']:
                self.assertFalse(win._clean('bambu',protected))
        self.assertFalse(win._clean('vlc','my movie - VLC media player'))
        self.assertTrue(win._clean('vlc','VLC media player'))

    def test_identity_binds_account_path_file_instance_and_session(self):
        file=Path(__file__)
        with patch.object(win,'_sid',return_value=b'owner') as user:
            def key(pid=1,started=2,session=3,path=file):
                return win._identity(pid,'bambu',started,session,path)
            expected=key()
            for changed in (key(pid=2),key(started=3),key(session=4),key(path=Path(win.__file__))):
                self.assertNotEqual(expected,changed)
            user.return_value=b'different'
            self.assertNotEqual(expected,key())


class DesktopActions(unittest.TestCase):
    def test_exit_timestamp_is_undefined_until_exit(self):
        def times(h, start, stop, kernel, user):
            start._obj.value=101
            stop._obj.value=54321
            return 1
        def exit_code(h, code):
            code._obj.value=259
            return 1
        api=Mock()
        api.kernel32.GetProcessTimes.side_effect=times
        api.kernel32.GetExitCodeProcess.side_effect=exit_code
        with patch.object(c,'windll',api,create=True):
            self.assertEqual(win._started(None),101)
            api.kernel32.GetExitCodeProcess.side_effect=lambda h, code:1
            with self.assertRaises(ProcessLookupError):win._started(None)

    def test_never_target_arbitrary_apps_or_stale_pid(self):
        desktop=win.Desktop()
        with patch.object(win,'_desktop_task') as task:
            for update in [dict(app='python'),dict(app=None),dict(pid=-1),dict(identity='')]:
                with self.assertRaises(RuntimeError):desktop.close(dict(ROW,**update))
            with patch.object(win,'_handle',return_value=nullcontext('handle')), \
                 patch.object(win,'_started',return_value=999):
                self.assertEqual(desktop.close(ROW),'skipped')
            with patch.object(win,'_handle',side_effect=ProcessLookupError):
                self.assertFalse(desktop.alive(ROW))
            task.assert_not_called()

    def test_close_posts_one_normal_message_and_requires_confirmed_exit(self):
        user = Mock()
        def owner(hwnd, out):
            out._obj.value=1468
            return 9
        user.GetWindowThreadProcessId.side_effect=owner
        with patch.object(win,'_handle',side_effect=lambda pid:nullcontext('h')), \
             patch.object(win,'_verify',return_value=ROW['identity']) as verified, \
             patch.object(win,'_window',return_value=55), \
             patch.object(win,'_started',return_value=101), \
             patch.object(c,'windll',Mock(user32=user),create=True), \
             patch.object(win.time,'time',return_value=10):
            with self.assertRaises(RuntimeError):win._close(ROW,9)
            user.PostMessageW.assert_not_called()
            self.assertEqual(win._close(ROW,11),'pending')
            user.PostMessageW.assert_called_once_with(55,0x10,0,0)
            verified.return_value=identity(session=4)
            with self.assertRaises(RuntimeError):win._close(ROW,11)
            self.assertEqual(user.PostMessageW.call_count,1)
        desktop=win.Desktop()
        with patch.object(desktop,'alive',return_value=True) as alive, \
             patch.object(win,'_desktop_task',return_value='pending') as task, patch.object(win.time,'sleep'):
            self.assertEqual(desktop.close(ROW),'pending')
            task.assert_called_once()
            alive.side_effect=[True,False]
            self.assertEqual(desktop.close(ROW),'closed')

    def test_cross_session_or_delayed_action_cannot_touch_a_window(self):
        with patch.object(win,'_session',return_value=3), patch.object(win,'_close') as send, \
             patch.object(win.time,'time',return_value=42):
            for until in [41,43,100]:
                with self.assertRaises(RuntimeError):win._perform('close',ROW,until,[])
            send.assert_not_called()

    def test_reopen_requires_only_our_prior_relaunches_and_no_arguments(self):
        path=Path('fixed')/'bambu-studio.exe'
        with patch.object(win,'_executable',return_value=path), \
             patch.object(win,'_identity',return_value=ROW['identity']) as key, \
             patch.object(win,'_instances',return_value=[identity(200)]) as instances, \
             patch.object(win,'_handle',side_effect=lambda pid:nullcontext('h')), \
             patch.object(win,'_verify',return_value=identity(201)), \
             patch.object(win.subprocess,'Popen') as launch, patch.object(win.time,'sleep'), \
             patch.object(win.time,'time',return_value=12):
            self.assertEqual(win._reopen(ROW,18,[]),'already')
            self.assertEqual(win._reopen(ROW,18,[identity(199)]),'already')
            key.return_value=identity(103)
            with self.assertRaises(RuntimeError):win._reopen(ROW,18,[identity(200)])
            launch.assert_not_called()
            key.return_value=ROW['identity']
            instances.side_effect=[[identity(200)], [identity(200),identity(201)]]
            launch.return_value.poll.return_value=None
            self.assertEqual(win._reopen(ROW,18,[identity(200)]), ('reopened',identity(201)))
            self.assertEqual(launch.call_args.args,([str(path)],))
            self.assertEqual(launch.call_args.kwargs['cwd'],path.parent)

    def test_two_approved_windows_keep_distinct_relaunch_identities(self):
        desktop=win.Desktop()
        second=dict(ROW,pid=21292,identity=identity(105))
        with patch.object(win,'_desktop_task',side_effect=[('reopened',identity(201)),('reopened',identity(202))]) as task:
            self.assertEqual(desktop.reopen(second,allowed=1),'manual')
            self.assertEqual(desktop.reopen(ROW),'reopened')
            self.assertEqual(desktop.reopen(second,allowed=1),'reopened')
            task.assert_called_with('reopen',second,[identity(201)])

    def test_ssh_session_uses_fixed_limited_one_shot_task(self):
        def system_dir(buf, size):
            buf.value = r'C:\Windows\System32'
            return len(buf.value)
        def fake_register(command, *, input, **kwargs):
            self.assertEqual(command[-1], win._TASK)
            self.assertIn('-LogonType Interactive -RunLevel Limited',command[-1])
            self.assertIn('Unregister-ScheduledTask',command[-1])
            job = json.loads(input)
            self.assertNotIn('untrusted',str(job))
            self.assertNotIn('untrusted',str(command))
            directory=Path(job['result']).parent
            self.assertTrue(directory.exists())
            win._interactive(directory.name, job['name'].split('-')[1])
        api = Mock()
        api.kernel32.GetSystemDirectoryW.side_effect = system_dir
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ,LOCALAPPDATA=root), \
             patch.object(win,'_session',return_value=0), \
             patch.object(c,'windll',api,create=True), \
             patch.object(win.subprocess,'CREATE_NO_WINDOW',0,create=True), \
             patch.object(win.subprocess,'run',side_effect=fake_register), \
             patch.object(win,'_perform',return_value='pending') as perform:
            self.assertEqual(win._desktop_task('close',dict(ROW,name='untrusted'),[]),'pending')
            self.assertEqual(set(perform.call_args.args[1]),{'pid','app','identity'})
            self.assertFalse(list(Path(root).iterdir()))

    def test_one_use_ticket_returns_no_paths_and_cannot_replay(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ,LOCALAPPDATA=root), \
             patch.object(win,'_perform',return_value='pending') as post:
            key='a'*32
            directory=Path(root)/'CloudGPU-abcdefgh'
            directory.mkdir()
            (directory/key).write_text(json.dumps(['close',ROW,123,[]]))
            win._interactive(directory.name,key)
            self.assertEqual(json.loads((directory/'done').read_text()),'pending')
            with self.assertRaises(OSError):win._interactive(directory.name,key)
            with self.assertRaises(RuntimeError):win._interactive('../other',key)
            post.assert_called_once()


if __name__ == '__main__':
    unittest.main()
