"""The icon by the clock and the hotkeys of the whole system, added in 1.38.

Both need a window that receives messages. It lives in a thread of its own,
which never touches Tk: what the user did is put into the queue "events" and
the program takes it from there.
"""
import ctypes as C
import queue
import threading

import core

SIZE = 32  # pixels of the drawn icon; Windows scales it down
COLORS = {"ok": (52, 168, 83), "warn": (232, 163, 23), "over": (217, 48, 37),
          "idle": (128, 134, 139)}
TIP_LENGTH = 127     # the fields of NOTIFYICONDATAW, without the final zero
TITLE_LENGTH = 63
TEXT_LENGTH = 255

# (number of the hotkey, action, key, what the user reads)
HOTKEYS = ((1, "toggle", "T", "Ctrl+Alt+T — показать или спрятать окно"),
           (2, "mini", "M", "Ctrl+Alt+M — мини-окно"),
           (3, "game", "G", "Ctrl+Alt+G — игровой режим"))


def clip(text, length):
    return text if len(text) <= length else text[:length - 1] + "…"


def level(shares, warn=core.WARN_SHARE):
    """"ok", "warn" or "over" for the shares (used / limit) of the limits."""
    worst = max(shares, default=0)
    return ("over" if worst >= 1
            else "warn" if worst >= warn else "ok")


def icon_pixels(state, size=SIZE):
    """BGRA rows, top first: a disc of the colour of the state with an arrow
    down and an arrow up in white."""
    red, green, blue = COLORS[state]
    pixels = bytearray(size * size * 4)
    middle = (size - 1) / 2
    for y in range(size):
        for x in range(size):
            if (x - middle) ** 2 + (y - middle) ** 2 > (size / 2) ** 2:
                continue
            u, v = x / size, y / size
            # Two shafts and two heads: traffic in and traffic out.
            down = (0.28 <= u <= 0.40 and 0.22 <= v <= 0.60) or (
                0.60 <= v <= 0.80 and abs(u - 0.34) <= 0.80 - v)
            up = (0.60 <= u <= 0.72 and 0.40 <= v <= 0.78) or (
                0.20 <= v <= 0.40 and abs(u - 0.66) <= v - 0.20)
            colour = (255, 255, 255) if down or up else (blue, green, red)
            pixels[(y * size + x) * 4:(y * size + x) * 4 + 4] = (*colour, 255)
    return bytes(pixels)


# ----- Windows ----------------------------------------------------------------

WM_DESTROY, WM_CLOSE, WM_NULL, WM_HOTKEY = 0x0002, 0x0010, 0x0000, 0x0312
WM_LBUTTONUP, WM_RBUTTONUP, WM_LBUTTONDBLCLK = 0x0202, 0x0205, 0x0203
WM_CALL = 0x8000 + 1     # WM_APP: what the icon reports
WM_HOTKEYS = 0x8000 + 2  # wParam: register or release the hotkeys
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x01, 0x02, 0x04, 0x10
NIIF_INFO, NIIF_NOSOUND = 0x01, 0x10
MF_STRING, MF_GRAYED, MF_SEPARATOR = 0x0000, 0x0001, 0x0800
TPM_RETURNCMD, TPM_RIGHTBUTTON = 0x0100, 0x0002
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
MSGFLT_ALLOW = 1

HANDLE = C.c_void_p
WPARAM, LPARAM, LRESULT = C.c_size_t, C.c_ssize_t, C.c_ssize_t
DWORD, UINT = C.c_uint32, C.c_uint


class GUID(C.Structure):
    _fields_ = [("bytes", C.c_ubyte * 16)]


class NOTIFYICONDATAW(C.Structure):
    _fields_ = [
        ("cbSize", DWORD), ("hWnd", HANDLE), ("uID", UINT), ("uFlags", UINT),
        ("uCallbackMessage", UINT), ("hIcon", HANDLE),
        ("szTip", C.c_wchar * 128), ("dwState", DWORD), ("dwStateMask", DWORD),
        ("szInfo", C.c_wchar * 256), ("uVersion", UINT),
        ("szInfoTitle", C.c_wchar * 64), ("dwInfoFlags", DWORD),
        ("guidItem", GUID), ("hBalloonIcon", HANDLE)]


class POINT(C.Structure):
    _fields_ = [("x", C.c_long), ("y", C.c_long)]


class MSG(C.Structure):
    _fields_ = [("hwnd", HANDLE), ("message", UINT), ("wParam", WPARAM),
                ("lParam", LPARAM), ("time", DWORD), ("pt", POINT)]


def _libraries():
    def load(name):  # System32 only; its own copy, so argtypes stay ours
        return C.WinDLL(name, winmode=0x800, use_last_error=True)

    user, shell, kernel = load("user32"), load("shell32"), load("kernel32")
    for library, name, result, arguments in (
            (user, "DefWindowProcW", LRESULT, (HANDLE, UINT, WPARAM, LPARAM)),
            (user, "CreateWindowExW", HANDLE, (
                DWORD, C.c_wchar_p, C.c_wchar_p, DWORD, C.c_int, C.c_int,
                C.c_int, C.c_int, HANDLE, HANDLE, HANDLE, HANDLE)),
            (user, "DestroyWindow", C.c_int, (HANDLE,)),
            (user, "PostMessageW", C.c_int, (HANDLE, UINT, WPARAM, LPARAM)),
            (user, "PostQuitMessage", None, (C.c_int,)),
            (user, "GetMessageW", C.c_int, (C.POINTER(MSG), HANDLE, UINT, UINT)),
            (user, "TranslateMessage", C.c_int, (C.POINTER(MSG),)),
            (user, "DispatchMessageW", LRESULT, (C.POINTER(MSG),)),
            (user, "RegisterWindowMessageW", UINT, (C.c_wchar_p,)),
            (user, "ChangeWindowMessageFilterEx", C.c_int,
             (HANDLE, UINT, DWORD, C.c_void_p)),
            (user, "CreateIcon", HANDLE, (
                HANDLE, C.c_int, C.c_int, C.c_ubyte, C.c_ubyte, C.c_char_p,
                C.c_char_p)),
            (user, "DestroyIcon", C.c_int, (HANDLE,)),
            (user, "CreatePopupMenu", HANDLE, ()),
            (user, "AppendMenuW", C.c_int,
             (HANDLE, UINT, C.c_size_t, C.c_wchar_p)),
            (user, "TrackPopupMenu", C.c_int, (
                HANDLE, UINT, C.c_int, C.c_int, C.c_int, HANDLE, C.c_void_p)),
            (user, "DestroyMenu", C.c_int, (HANDLE,)),
            (user, "SetForegroundWindow", C.c_int, (HANDLE,)),
            (user, "GetCursorPos", C.c_int, (C.POINTER(POINT),)),
            (user, "RegisterHotKey", C.c_int, (HANDLE, C.c_int, UINT, UINT)),
            (user, "UnregisterHotKey", C.c_int, (HANDLE, C.c_int)),
            (shell, "Shell_NotifyIconW", C.c_int,
             (DWORD, C.POINTER(NOTIFYICONDATAW))),
            (kernel, "GetModuleHandleW", HANDLE, (C.c_wchar_p,))):
        function = getattr(library, name)
        function.restype, function.argtypes = result, arguments
    return user, shell, kernel


class TrayIcon:
    """The icon, its menu and the hotkeys. OSError if Windows refuses.

    menu() is called in the thread of the icon and must only read a list kept
    ready: [(action, title, enabled)], action None for a line between.
    """

    def __init__(self, menu, start=True, visible=True):
        self.menu = menu
        self.visible = visible  # False: the window serves the hotkeys only
        self.events = queue.Queue()  # actions chosen by the user
        self.tip, self.state = "TrafficGuard", "ok"
        self.added = False
        self.failed_hotkeys = []     # those another program holds
        self._window = None
        self._icons = {}
        self._lock = threading.Lock()
        self._ready, self._keys_done = threading.Event(), threading.Event()
        self._error = None
        if start:
            self._start()

    def _start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        if not self._ready.wait(5) or self._error or not self._window:
            self.stop()
            raise OSError(self._error or "значок в трее не создан")

    # ----- used by the program ----------------------------------------------
    def update(self, tip, state):
        tip = clip(tip, TIP_LENGTH)
        if (tip, state) == (self.tip, self.state) and self.added:
            return
        self.tip, self.state = tip, state
        self._notify(NIM_MODIFY if self.added else NIM_ADD)

    def notify(self, title, text, silent=False):
        """A notification of Windows next to the icon. True if accepted."""
        return self._notify(NIM_MODIFY, (clip(title, TITLE_LENGTH),
                                         clip(text, TEXT_LENGTH), silent))

    def set_hotkeys(self, on):
        """Returns the texts of those that could not be taken."""
        if not self._window:
            return []
        self._keys_done.clear()
        self._user.PostMessageW(self._window, WM_HOTKEYS, int(on), 0)
        self._keys_done.wait(2)
        return list(self.failed_hotkeys)

    def stop(self):
        if self._window:
            self._user.PostMessageW(self._window, WM_CLOSE, 0, 0)
            self._thread.join(2)

    # ----- the window ---------------------------------------------------------
    def _icon(self, state):
        if state not in self._icons:
            pixels = icon_pixels(state)
            # The mask is ignored for an icon with an alpha channel.
            mask = bytes(SIZE * SIZE // 8)
            self._icons[state] = self._user.CreateIcon(
                None, SIZE, SIZE, 1, 32, mask, pixels)
        return self._icons[state]

    def _data(self):
        data = NOTIFYICONDATAW()
        data.cbSize = C.sizeof(data)
        data.hWnd, data.uID = self._window, 1
        data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        data.uCallbackMessage = WM_CALL
        data.hIcon = self._icon(self.state)
        data.szTip = self.tip
        return data

    def _notify(self, action, balloon=None):
        if not self._window or not self.visible:
            return False
        with self._lock:  # the icon thread adds it anew after Explorer
            data = self._data()
            if balloon:
                data.uFlags |= NIF_INFO
                data.szInfoTitle, data.szInfo = balloon[0], balloon[1]
                data.dwInfoFlags = NIIF_INFO | (NIIF_NOSOUND if balloon[2]
                                                else 0)
            done = bool(self._shell.Shell_NotifyIconW(action, C.byref(data)))
            if not done and action == NIM_MODIFY:
                done = bool(self._shell.Shell_NotifyIconW(
                    NIM_ADD, C.byref(data)))
            self.added = done
            return done

    def _run(self):
        try:
            self._user, self._shell, kernel = _libraries()
            user = self._user
            # An own instance of the plain "STATIC" class with another window
            # procedure needs no class registration.
            self._window = user.CreateWindowExW(
                0, "STATIC", "TrafficGuard tray", 0, 0, 0, 0, 0, None, None,
                kernel.GetModuleHandleW(None), None)
            if not self._window:
                raise OSError(f"CreateWindow: error {C.get_last_error()}")
            kind = C.WINFUNCTYPE(LRESULT, HANDLE, UINT, WPARAM, LPARAM)
            self._procedure = kind(self._handle)  # kept: Windows calls it
            replace = (user.SetWindowLongPtrW
                       if C.sizeof(C.c_void_p) == 8 else user.SetWindowLongW)
            replace.restype = C.c_void_p
            replace.argtypes = (HANDLE, C.c_int, kind)
            replace(self._window, -4, self._procedure)  # GWLP_WNDPROC
            # Explorer restarted: the icon has to be added again. We are an
            # administrator, so its message must be let through.
            self._restarted = user.RegisterWindowMessageW("TaskbarCreated")
            user.ChangeWindowMessageFilterEx(
                self._window, self._restarted, MSGFLT_ALLOW, None)
            self._notify(NIM_ADD)
        except (OSError, AttributeError) as error:
            self._error = str(error)
            self._ready.set()
            return
        self._ready.set()
        message = MSG()
        while user.GetMessageW(C.byref(message), None, 0, 0) > 0:
            user.TranslateMessage(C.byref(message))
            user.DispatchMessageW(C.byref(message))
        for icon in self._icons.values():
            user.DestroyIcon(icon)
        self._window = None

    def _handle(self, window, message, wparam, lparam):
        try:
            if message == WM_CALL:
                if lparam in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self.events.put("open")
                elif lparam == WM_RBUTTONUP:
                    self._show_menu()
                return 0
            if message == WM_HOTKEY:
                for number, action, _, _ in HOTKEYS:
                    if number == wparam:
                        self.events.put(action)
                return 0
            if message == WM_HOTKEYS:
                self._register(bool(wparam))
                return 0
            if message == self._restarted:
                self.added = False
                self._notify(NIM_ADD)
                return 0
            if message == WM_CLOSE:
                self._register(False)
                with self._lock:
                    data = self._data()
                    self._shell.Shell_NotifyIconW(NIM_DELETE, C.byref(data))
                    self.added = False
                self._user.DestroyWindow(window)
                return 0
            if message == WM_DESTROY:
                self._user.PostQuitMessage(0)
                return 0
        except Exception:
            return 0  # an exception must never escape into Windows
        return self._user.DefWindowProcW(window, message, wparam, lparam)

    def _register(self, on):
        self.failed_hotkeys = []
        for number, _, key, title in HOTKEYS:
            self._user.UnregisterHotKey(self._window, number)
            if on and not self._user.RegisterHotKey(
                    self._window, number,
                    MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord(key)):
                self.failed_hotkeys.append(title)
        self._keys_done.set()

    def _show_menu(self):
        user, items = self._user, self.menu()
        menu = user.CreatePopupMenu()
        for number, (action, title, enabled) in enumerate(items, 1):
            if action is None:
                user.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            else:
                user.AppendMenuW(
                    menu, MF_STRING | (0 if enabled else MF_GRAYED), number,
                    title.replace("&", "&&"))
        point = POINT()
        user.GetCursorPos(C.byref(point))
        # Both lines: without them the menu does not close by a click outside.
        user.SetForegroundWindow(self._window)
        chosen = user.TrackPopupMenu(
            menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, point.x, point.y, 0,
            self._window, None)
        user.PostMessageW(self._window, WM_NULL, 0, 0)
        user.DestroyMenu(menu)
        if 0 < chosen <= len(items):
            self.events.put(items[chosen - 1][0])
