"""Session registry and Openbox window switching for external clients."""
import ctypes as ct
from dataclasses import dataclass, field
from struct import pack, unpack_from

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication, QMenu

from device_policy import security
from redirection import grants


class XWindows:
    """Use a separate XCB connection so Qt keeps ownership of its own events."""

    def __init__(self):
        self.lib = lib = ct.CDLL("libxcb.so.1")
        self.free = ct.CDLL(None).free
        self.free.argtypes = [ct.c_void_p]
        lib.xcb_connect.restype = ct.c_void_p
        self.conn = ct.c_void_p(lib.xcb_connect(None, None))
        if lib.xcb_connection_has_error(self.conn):
            self.close()
            raise OSError("Cannot connect to X11")
        lib.xcb_get_setup.restype = ct.c_void_p

        class ScreenIterator(ct.Structure):
            _fields_ = [("data", ct.POINTER(ct.c_uint32)), ("remaining", ct.c_int), ("index", ct.c_int)]

        lib.xcb_setup_roots_iterator.restype = ScreenIterator
        setup = ct.c_void_p(lib.xcb_get_setup(self.conn))
        self.root = lib.xcb_setup_roots_iterator(setup).data[0]
        lib.xcb_intern_atom_reply.restype = ct.c_void_p
        lib.xcb_get_property_reply.restype = ct.c_void_p
        lib.xcb_poll_for_event.restype = ct.c_void_p
        self.atoms = {}
        for name in ("_NET_CLIENT_LIST", "_NET_WM_PID", "_NET_ACTIVE_WINDOW",
                     "WM_STATE", "WM_CHANGE_STATE", "WM_NAME"):
            cookie = lib.xcb_intern_atom(self.conn, 0, len(name), name.encode())
            reply = lib.xcb_intern_atom_reply(self.conn, cookie, None)
            if not reply:
                self.close()
                raise OSError("Missing X11 atom")
            self.atoms[name] = ct.c_uint32.from_address(reply + 8).value
            self.free(reply)
        self.keys = {}
        self.modifiers = 4 | 8  # Control, Mod1 (Alt)
        try:
            self.grab_keys()
        except OSError:
            # Window switching via the menu also works without xcb-keysyms.
            self.keys.clear()

    def close(self):
        if self.conn:
            self.lib.xcb_disconnect(self.conn)
            self.conn = None

    def grab_keys(self):
        symbols = ct.CDLL("libxcb-keysyms.so.1")
        symbols.xcb_key_symbols_alloc.restype = ct.c_void_p
        symbols.xcb_key_symbols_get_keycode.restype = ct.c_void_p
        table = ct.c_void_p(symbols.xcb_key_symbols_alloc(self.conn))
        if not table:
            return
        for sym, delta in ((0xff51, -1), (0xff53, 1)):  # Left, Right
            codes = symbols.xcb_key_symbols_get_keycode(table, sym)
            if not codes:
                continue
            key = ct.c_ubyte.from_address(codes).value
            self.free(codes)
            if key:
                self.keys[key] = delta
        symbols.xcb_key_symbols_free(table)
        # Some desktop environments reserve Ctrl+Alt+arrows for workspaces.
        self.lib.xcb_request_check.restype = ct.c_void_p
        grabbed = []
        for key in self.keys:
            cookie = self.lib.xcb_grab_key_checked(self.conn, 0, self.root, self.modifiers, key, 1, 1)
            error = self.lib.xcb_request_check(self.conn, cookie)
            if error:
                self.free(error)
                for previous in grabbed:
                    self.lib.xcb_ungrab_key(self.conn, previous, self.root, self.modifiers)
                self.modifiers |= 1  # Shift
                break
            grabbed.append(key)
        for key in self.keys:
            for locks in (0, 2, 16, 18):  # Caps Lock, Num Lock
                self.lib.xcb_grab_key(self.conn, 0, self.root, self.modifiers | locks, key, 1, 1)
        self.lib.xcb_flush(self.conn)

    def shortcut(self):
        delta = 0
        while True:
            event = self.lib.xcb_poll_for_event(self.conn)
            if not event:
                return delta
            kind, key = ct.string_at(event, 2)
            self.free(event)
            if kind == 2:  # KeyPress
                delta = self.keys.get(key, 0)

    def prop(self, window, name):
        cookie = self.lib.xcb_get_property(self.conn, 0, window, self.atoms[name], 0, 0, 4096)
        reply = self.lib.xcb_get_property_reply(self.conn, cookie, None)
        if not reply:  # Window disappeared between listing and lookup.
            return ()
        try:
            # XCB replies have a 32-byte header, followed by packed property data.
            fmt = ct.c_ubyte.from_address(reply + 1).value
            count = ct.c_uint32.from_address(reply + 16).value
            if fmt == 8:
                return ct.string_at(reply + 32, count)
            if fmt == 32:
                return unpack_from(f"={count}I", ct.string_at(reply + 32, count * 4))
            return ()
        finally:
            self.free(reply)

    def message(self, window, name, value):
        # ClientMessage, 32-bit format. Send to the window manager on the root.
        event = pack("=BBHII5I", 33, 32, 0, window, self.atoms[name], value, 0, 0, 0, 0)
        self.lib.xcb_send_event(self.conn, 0, self.root, (1 << 19) | (1 << 20), event)
        self.lib.xcb_flush(self.conn)

    def activate(self, window):
        self.message(window, "_NET_ACTIVE_WINDOW", 2)

    def minimize(self, window):
        self.message(window, "WM_CHANGE_STATE", 3)  # ICCCM IconicState

    def windows(self, handlers):
        pids = {}
        titles = {}
        for handler in handlers:
            proc = getattr(handler, "proc", None)
            if proc and proc.processId():
                pids[proc.processId()] = handler
                if getattr(handler, "window_title", ""):
                    titles[handler.window_title.encode()] = handler
        found = {}
        for window in self.prop(self.root, "_NET_CLIENT_LIST"):
            pid = self.prop(window, "_NET_WM_PID")
            handler = pids.get(pid[0]) if pid else titles.get(self.prop(window, "WM_NAME"))
            if handler:
                found[handler] = window
        return found


@dataclass
class Entry:
    profile: dict
    permissions: dict = field(default_factory=dict)
    state: str = "连接中"
    window: int = 0
    stopping: bool = False


class SessionManager(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.entries = {}
        self.x = None
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.track)

    def shortcut_label(self):
        if not self.x or not self.x.keys:
            return ""
        return "Ctrl+Alt+Shift+←/→" if self.x.modifiers & 1 else "Ctrl+Alt+←/→"

    def find(self, profile_id):
        return next((h for h, e in self.entries.items() if e.profile["id"] == profile_id), None)

    def add(self, handler, profile, permissions=None):
        if not self.entries and QApplication.platformName() == "xcb":
            self.x = XWindows()
            self.poll.start(80)
        self.entries[handler] = Entry(profile, permissions or {})
        self.update_cards()
        if handler is self.owner.phone:
            self.owner.show_phones()

    def update_cards(self):
        self.owner.home.set_sessions({e.profile["id"]: e.state for e in self.entries.values()})

    def set_state(self, handler, state):
        entry = self.entries.get(handler)
        if entry and not entry.stopping and state != entry.state:
            entry.state = state
            self.update_cards()

    def track(self):
        if not self.x:
            return
        delta = self.x.shortcut()
        if delta:
            self.cycle(delta)
        if not self.x:
            return
        windows = self.x.windows(self.entries)
        for handler, entry in self.entries.items():
            window = windows.get(handler, 0)
            foreground = self.owner.busy and handler is self.owner.active_session
            if window and window != entry.window:
                if "moonlight" not in entry.profile:
                    self.set_state(handler, "已连接")
                if foreground and not QApplication.activeModalWidget() and not entry.stopping:
                    self.x.activate(window)
            elif entry.window and not window and "moonlight" not in entry.profile:
                self.set_state(handler, "重连中")
            if window and not foreground:
                # SDL may replace _NET_WM_STATE even while the window is iconic.
                if self.x.prop(window, "WM_STATE")[:1] != (3,):
                    self.x.minimize(window)
            entry.window = window

    def background(self):
        owner = self.owner
        if not owner.busy:
            return
        handler = owner.active_session
        entry = self.entries.get(handler)
        if not entry:
            return
        bar = getattr(handler, "toolbar", None)
        if bar:
            bar.set_foreground(False)
        if self.x and entry.window:
            self.x.minimize(entry.window)
        owner.busy = owner.stopping = False

    def home(self):
        owner = self.owner
        self.background()
        owner.unlock_button.setEnabled(True)
        owner.home.message()
        owner.raise_()
        owner.activateWindow()
        if owner.home.cards:
            owner.home.cards[owner.home.selected_slot()].setFocus()

    def switch(self, handler):
        owner = self.owner
        entry = self.entries.get(handler)
        if not entry or entry.stopping or owner.editor or QApplication.activeModalWidget():
            return
        if owner.busy and owner.active_session is not handler:
            self.background()
        owner.active_session = handler
        owner.begin_connection(entry.profile["name"] + " · " + entry.state)
        bar = getattr(handler, "toolbar", None)
        if bar:
            bar.set_foreground(True)
        if self.x and entry.window:
            self.x.activate(entry.window)

    def cycle(self, delta):
        choices = [h for h, e in self.entries.items() if not e.stopping]
        if not choices:
            return
        if self.owner.busy and self.owner.active_session in choices:
            index = (choices.index(self.owner.active_session) + delta) % len(choices)
        else:
            index = 0 if delta > 0 else -1
        self.switch(choices[index])

    def popup(self, button):
        menu = QMenu(button)
        for handler, entry in self.entries.items():
            title = entry.profile["name"].replace("&", "&&")
            if handler is not self.owner.phone:
                protocol = "Moonlight" if "moonlight" in entry.profile else "RDP"
                title = f"{title}  ·  {protocol}"
            action = menu.addAction(f"{title}    {entry.state}")
            action.setCheckable(True)
            action.setChecked(handler is self.owner.active_session and self.owner.busy)
            action.setEnabled(not entry.stopping)
            action.triggered.connect(lambda checked, h=handler: self.switch(h))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

    def stop(self, handler):
        entry = self.entries.get(handler)
        if entry and not entry.stopping:
            entry.stopping = True
            entry.state = "正在断开"
            self.update_cards()
            handler.stop()

    def stop_all(self):
        for handler in list(self.entries):
            self.stop(handler)

    def remove(self, handler):
        self.entries.pop(handler, None)
        self.update_cards()
        if handler is self.owner.phone:
            self.owner.show_phones()
        if not self.entries and self.x:
            self.poll.stop()
            self.x.close()
            self.x = None
        if handler not in (self.owner.session, self.owner.stream, self.owner.phone):
            handler.deleteLater()

    def sync(self, data):
        profiles = {p["id"]: p for p in data["profiles"]}
        policy = security(data)
        for handler, entry in list(self.entries.items()):
            if handler is self.owner.phone:
                if not policy["scrcpy"]:
                    self.stop(handler)
                continue
            old = entry.profile
            profile = profiles.get(old["id"])
            if "moonlight" in old:
                revoked = old != profile
            else:
                revoked = (not profile or "moonlight" in profile
                           or any(old[k] != profile[k] for k in ("host", "port", "username", "domain"))
                           or not entry.permissions.items() <= grants(profile, policy).items())
            if revoked:
                self.stop(handler)
            else:
                entry.profile = profile
