"""Windows notification icon for the interactive agent. Call on the Tk thread.

Tk already pumps the thread's Win32 message queue. Use a separate invisible
top-level window for Shell callbacks and TaskbarCreated broadcasts. No Tk
operations inside a window procedure or from a background thread.
"""
import ctypes as c
from ctypes import wintypes as w
import os
import time


_SHOW, _EXIT, _MENU = 1, 2, 3
_CALLBACK = 0x8000 + 37  # WM_APP, private to our own window class
_PROC = getattr(c, 'WINFUNCTYPE', c.CFUNCTYPE)(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class _WindowClass(c.Structure):
    _fields_ = [('style', w.UINT), ('proc', _PROC), ('classExtra', c.c_int),
                ('windowExtra', c.c_int), ('instance', w.HINSTANCE), ('icon', w.HICON),
                ('cursor', w.HANDLE), ('brush', w.HBRUSH), ('menu', w.LPCWSTR), ('name', w.LPCWSTR)]


class _IconData(c.Structure):
    _fields_ = [('size', w.DWORD), ('window', w.HWND), ('id', w.UINT), ('flags', w.UINT),
                ('message', w.UINT), ('icon', w.HICON), ('tip', w.WCHAR * 128),
                ('state', w.DWORD), ('mask', w.DWORD), ('info', w.WCHAR * 256),
                ('version', w.UINT), ('title', w.WCHAR * 64), ('infoFlags', w.DWORD),
                ('guid', c.c_ubyte * 16), ('balloon', w.HICON)]


def _api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.argtypes, fn.restype = args, result
    return fn


def _cloud(instance, create):
    # 16x16 lime cloud over a navy disk, transparent surround. 32-bit BGRA.
    pixels = (c.c_uint32 * 256)()
    mask = (c.c_ubyte * 32)()
    for y in range(16):
        for x in range(16):
            if (x-7.5)**2 + (y-7.5)**2 > 62:
                mask[2*y+x//8] |= 0x80 >> (x%8)
                continue
            cloud = ((x-7)**2 + (y-6.5)**2 <= 10 or (x-4.5)**2 + (y-9)**2 <= 6 or
                     (x-10.5)**2 + (y-8.5)**2 <= 9 or (4 <= x <= 11 and 8 <= y <= 11))
            pixels[y*16+x] = 0xffbaf36c if cloud else 0xff152434
    return create(instance, 16, 16, 1, 32, mask, pixels)


class _Shell:
    """All handles, including the callback, live until the window is removed."""

    def __init__(self):
        self.user = u = c.WinDLL('user32')
        self.notify = _api(c.WinDLL('shell32'), 'Shell_NotifyIconW', w.BOOL,
                           w.DWORD, c.POINTER(_IconData))
        self.instance = _api(c.WinDLL('kernel32'), 'GetModuleHandleW', w.HINSTANCE, w.LPCWSTR)(None)
        self.restart = _api(u, 'RegisterWindowMessageW', w.UINT, w.LPCWSTR)('TaskbarCreated')
        self.default = _api(u, 'DefWindowProcW', c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        self.name = 'FlashHookAgentTray' + str(id(self))
        self.cls = _WindowClass(proc=_PROC(self._message), instance=self.instance, name=self.name)
        self.data = _IconData(size=c.sizeof(_IconData), id=1, message=_CALLBACK)
        self.registered = self.added = self.lost = False
        self.pending = None

    def open(self):
        u = self.user
        if not self.instance or not self.restart:
            return False
        self.registered = _api(u, 'RegisterClassW', w.ATOM, c.POINTER(_WindowClass))(c.byref(self.cls))
        if not self.registered:
            return False
        create = _api(u, 'CreateWindowExW', w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                      c.c_int, c.c_int, c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
        self.data.window = create(0x80, self.name, '', 0x80000000, 0, 0, 0, 0, None, None,
                                  self.instance, None)  # WS_EX_TOOLWINDOW | WS_POPUP, never visible
        self.data.icon = _cloud(self.instance, _api(u, 'CreateIcon', w.HICON, w.HINSTANCE,
                                 c.c_int, c.c_int, c.c_ubyte, c.c_ubyte, w.LPVOID, w.LPVOID))
        return bool(self.data.window and self.data.icon)

    def _message(self, hwnd, msg, wp, lp):
        if msg == self.restart:
            self.lost = True
        elif msg == _CALLBACK:
            event = lp & 0xffff
            if event in (0x202, 0x400, 0x401):  # WM_LBUTTONUP, NIN_SELECT, NIN_KEYSELECT
                self.pending = _SHOW
            elif event in (0x205, 0x7b):  # WM_RBUTTONUP, WM_CONTEXTMENU
                self.pending = _MENU
        elif msg != 0x10:  # WM_CLOSE of this hidden helper must not orphan a withdrawn Tk window.
            return self.default(hwnd, msg, wp, lp)
        return 0

    def refresh(self, tip):
        data = self.data
        data.tip = tip
        data.flags = 1 | 2 | 4 | 0x80  # NIF_MESSAGE, ICON, TIP, SHOWTIP
        self.lost = False
        if self.added and self.notify(1, c.byref(data)):  # NIM_MODIFY
            return True
        if not self.notify(0, c.byref(data)):  # NIM_ADD
            # Explorer can time out even if the previous icon still exists.
            # Keep ownership for the next MODIFY and for cleanup on exit.
            return False
        self.added = True
        data.version = 4
        self.notify(4, c.byref(data))  # NIM_SETVERSION. Older mouse events also accepted.
        return True

    def menu(self):
        u, hwnd = self.user, self.data.window
        menu = _api(u, 'CreatePopupMenu', w.HMENU)()
        if not menu:
            return _SHOW
        try:
            pos = w.POINT()
            append = _api(u, 'AppendMenuW', w.BOOL, w.HMENU, w.UINT, c.c_size_t, w.LPCWSTR)
            if not (append(menu, 0, _SHOW, 'Show agent') and append(menu, 0, _EXIT, 'Exit agent')
                    and _api(u, 'GetCursorPos', w.BOOL, c.POINTER(w.POINT))(c.byref(pos))):
                return _SHOW
            _api(u, 'SetForegroundWindow', w.BOOL, w.HWND)(hwnd)
            track = _api(u, 'TrackPopupMenu', w.BOOL, w.HMENU, w.UINT, c.c_int, c.c_int, c.c_int,
                         w.HWND, w.LPRECT)
            # TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON. Zero means dismissal.
            choice = track(menu, 0x182, pos.x, pos.y, 0, hwnd, None)
            _api(u, 'PostMessageW', w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)(hwnd, 0, 0, 0)
            return choice
        finally:
            _api(u, 'DestroyMenu', w.BOOL, w.HMENU)(menu)

    def close(self):
        u = self.user
        if self.added:
            self.notify(2, c.byref(self.data))  # NIM_DELETE
        if self.data.window:
            _api(u, 'DestroyWindow', w.BOOL, w.HWND)(self.data.window)
        if self.registered:
            _api(u, 'UnregisterClassW', w.BOOL, w.LPCWSTR, w.HINSTANCE)(self.name, self.instance)
        if self.data.icon:
            _api(u, 'DestroyIcon', w.BOOL, w.HICON)(self.data.icon)


class AgentTray:
    def __init__(self, root, on_show, on_exit):
        self.root, self.on_show, self.on_exit = root, on_show, on_exit
        self._shell = self._timer = None
        self._tip = 'My AI Cloud Agent'
        self._next = 0
        self._ok = False

    @property
    def available(self):
        return self._ok and not self._shell.lost

    def start(self):
        if os.name != 'nt' or self._shell:
            return self.available
        try:
            self._shell = _Shell()
            if not self._shell.open():
                self.close()
                return False
            self._tick()
        except Exception:
            self.close()
        return self.available

    def status(self, text):
        # Keep within szTip even for emoji (two UTF-16 code units per character).
        tip = ('My AI Cloud Agent · ' + ' '.join(str(text).replace('\0', '').split())[:53])
        if self._tip != tip:
            self._tip = tip
            self._next = 0

    def _tick(self):
        shell, self._timer = self._shell, None
        if not shell:
            return
        previous = self._ok
        try:
            action, shell.pending = shell.pending, None
            if shell.lost or time.monotonic() >= self._next:
                self._ok = shell.refresh(self._tip)
                self._next = time.monotonic() + (30 if self._ok else 5)
            if action == _MENU:
                action = shell.menu()
            self._timer = self.root.after(100, self._tick)
        except Exception:
            self.close()
            action = None
        if action == _EXIT:
            self.on_exit()
        elif action == _SHOW or (previous and not self._ok):
            self.on_show()

    def close(self):
        shell, self._shell = self._shell, None
        self._ok = False
        if self._timer is not None:
            try:
                self.root.after_cancel(self._timer)
            except Exception:  # Tk may already have been destroyed by an OTA switch.
                pass
            self._timer = None
        if shell:
            shell.close()
