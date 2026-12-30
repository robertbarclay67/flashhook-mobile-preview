"""Fake Explorer and Tk only. OTA checks never place a real icon or open a menu."""
import ctypes as c
import os
import unittest
from unittest.mock import Mock, patch

import agent_tray as tray


class TrayTests(unittest.TestCase):
    def setUp(self):
        self.tk, self.show, self.exit = Mock(), Mock(), Mock()
        self.tk.after.return_value = 'timer-id'
        self.user, self.shell, self.kernel = Mock(), Mock(), Mock()
        self.user.RegisterWindowMessageW.return_value = 0xc101
        self.user.RegisterClassW.return_value = 10
        self.user.CreateWindowExW.return_value = 0x4567
        self.user.CreateIcon.return_value = 0x137
        self.user.CreatePopupMenu.return_value = 0x172
        self.user.DefWindowProcW.return_value = 1
        self.kernel.GetModuleHandleW.return_value = 0x1111
        self.notify = self.shell.Shell_NotifyIconW
        self.notify.return_value = True
        self.agent = tray.AgentTray(self.tk, self.show, self.exit)
        dlls = {'kernel32': self.kernel, 'user32': self.user, 'shell32': self.shell}
        # Patch before any native initialization, even when these tests are run on Windows.
        self.enterContext(patch.object(tray.c, 'WinDLL', side_effect=dlls.__getitem__, create=True))
        self.enterContext(patch.object(tray, 'os', Mock(name='windows')))
        tray.os.name = 'nt'
        self.addCleanup(self.agent.close)

    def event(self, code):
        # Call through the registered pointer, not a direct Python event handler.
        proc = self.user.RegisterClassW.call_args.args[0]._obj.proc
        return proc(0x4567, tray._CALLBACK, 0, (1 << 16) | code)

    def tick(self):
        self.tk.after.call_args.args[1]()

    def test_unsupported_platform_or_no_explorer(self):
        tray.os.name = 'posix'
        self.assertFalse(self.agent.start())
        tray.c.WinDLL.assert_not_called()
        tray.os.name = 'nt'
        self.notify.return_value = False
        self.assertFalse(self.agent.start())
        self.assertFalse(self.agent.available)
        self.show.assert_not_called()
        self.tk.withdraw.assert_not_called()

    def test_failed_start_releases_class_and_handles(self):
        self.user.CreateIcon.return_value = None
        self.assertFalse(self.agent.start())
        self.notify.assert_not_called()
        self.user.DestroyWindow.assert_called_once_with(0x4567)
        self.user.UnregisterClassW.assert_called_once()
        self.tk.after.assert_not_called()

    def test_clicks_defer_until_tk_timer_and_menu_only_exits_on_command(self):
        self.assertTrue(self.agent.start())
        self.assertTrue(self.agent.start())
        self.user.CreateWindowExW.assert_called_once()
        self.assertEqual([x.args[0] for x in self.notify.call_args_list], [0, 4])
        self.assertEqual(self.event(0x202), 0)
        self.show.assert_not_called()
        self.tick()
        self.show.assert_called_once()
        self.event(0x401)
        self.tick()
        self.assertEqual(self.show.call_count, 2)
        self.user.TrackPopupMenu.side_effect = [0, tray._SHOW, tray._EXIT]
        for code in (0x205, 0x7b, 0x7b):
            self.event(code)
            self.exit.assert_not_called()
            self.tick()
        self.assertEqual(self.show.call_count, 3)
        self.exit.assert_called_once()
        self.assertEqual(self.user.DestroyMenu.call_count, 3)
        self.assertEqual(self.user.PostMessageW.call_count, 3)

    def test_explorer_recovery_and_visible_fallback(self):
        self.assertTrue(self.agent.start())
        shell = self.agent._shell
        shell._message(0x4567, shell.restart, 0, 0)
        self.assertFalse(self.agent.available)
        self.notify.side_effect = [False, True, True]
        self.tick()
        self.assertTrue(self.agent.available)
        self.show.assert_not_called()
        self.assertEqual([x.args[0] for x in self.notify.call_args_list][-3:], [1, 0, 4])
        self.notify.side_effect = None
        self.notify.return_value = False
        shell._message(0x4567, shell.restart, 0, 0)
        self.tick()
        self.assertFalse(self.agent.available)
        self.show.assert_called_once()
        self.notify.return_value = True
        with patch.object(tray.time, 'monotonic', return_value=self.agent._next + 1):
            self.tick()
        self.assertTrue(self.agent.available)
        self.show.assert_called_once()

    def test_tooltip_and_shutdown(self):
        self.assertTrue(self.agent.start())
        self.agent.status('Running\x00 ' + '\U0001f6a2'*130)
        self.tick()
        op, pointer = self.notify.call_args.args
        self.assertEqual(op, 1)
        self.assertIn('Running', pointer._obj.tip)
        self.assertLess(len(pointer._obj.tip.encode('utf-16-le')), 256)
        self.agent.close()
        self.agent.close()
        self.assertFalse(self.agent.available)
        self.assertEqual(self.notify.call_args.args[0], 2)
        self.user.DestroyWindow.assert_called_once()
        self.user.DestroyIcon.assert_called_once()
        self.user.UnregisterClassW.assert_called_once()
        self.tk.after_cancel.assert_called_once_with('timer-id')

    def test_callback_abi_and_pointer_sized_handles(self):
        wide = c.sizeof(c.c_void_p) == 8
        if os.name == 'nt':
            self.assertEqual(c.sizeof(tray._IconData), 976 if wide else 956)
            self.assertEqual(c.sizeof(tray._WindowClass), 72 if wide else 40)
        handle = 0x100008765 if wide else 0x8765
        self.user.CreateWindowExW.return_value = handle
        self.assertTrue(self.agent.start())
        self.assertEqual(self.user.CreateWindowExW.restype, c.c_void_p)
        self.assertEqual(c.sizeof(self.user.DefWindowProcW.restype), c.sizeof(c.c_void_p))
        self.assertEqual(self.notify.call_args.args[1]._obj.window, handle)
        self.agent.close()
        self.user.DestroyWindow.assert_called_once_with(handle)
