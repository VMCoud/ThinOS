"""Session registry and Openbox window switching for external clients."""
import ctypes as ct
from dataclasses import dataclass, field
from struct import pack, unpack_from

from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QFrame, QGridLayout, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from device_policy import security
from redirection import grants
from visual import PreviewTile, Sheet, WindowDot, button, label


class Extension(ct.Structure):
    _fields_ = [("name", ct.c_char_p), ("global_id", ct.c_int)]


class Request(ct.Structure):
    _fields_ = [("count", ct.c_size_t), ("ext", ct.POINTER(Extension)),
                ("opcode", ct.c_ubyte), ("isvoid", ct.c_ubyte)]


class Vector(ct.Structure):
    _fields_ = [("base", ct.c_void_p), ("length", ct.c_size_t)]


COMPOSITE = Extension(b"Composite", 0)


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
        lib.xcb_get_geometry_reply.restype = ct.c_void_p
        lib.xcb_get_image_reply.restype = ct.c_void_p
        lib.xcb_request_check.restype = ct.c_void_p
        lib.xcb_wait_for_reply.restype = ct.c_void_p
        self.redirected = 0
        lib.xcb_get_extension_data.restype = ct.c_void_p
        extension = lib.xcb_get_extension_data(self.conn, ct.byref(COMPOSITE))
        self.composite = bool(extension and ct.c_ubyte.from_address(extension + 8).value
                              and self.composite_request(0, 0, 4))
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

    def composite_request(self, opcode, window, value):
        # Composite 0.2+ via libxcb. XCB reserves the two preceding iovecs.
        payload = ct.create_string_buffer(pack("=III", 0, window, value))
        vectors = (Vector * 3)()
        vectors[2] = Vector(ct.addressof(payload), 12)
        request = Request(1, ct.pointer(COMPOSITE), opcode, int(opcode != 0))
        seq = self.lib.xcb_send_request(self.conn, 1, ct.byref(vectors[2]), ct.byref(request))
        if not seq:
            return False
        if opcode == 0:
            reply = self.lib.xcb_wait_for_reply(self.conn, seq, None)
            if not reply:
                return False
            version = unpack_from("=II", ct.string_at(reply, 16), 8)
            self.free(reply)
            return version >= (0, 2)
        error = self.lib.xcb_request_check(self.conn, seq)
        if error:
            self.free(error)
            return False
        return True

    def redirect(self, window):
        if window == self.redirected or not self.composite:
            return
        if self.redirected:
            self.composite_request(3, self.redirected, 0)  # UnredirectWindow
            self.redirected = 0
        if window and self.composite_request(1, window, 0):  # RedirectAutomatic
            self.redirected = window

    def capture(self, window):
        if not window or self.prop(window, "WM_STATE")[:1] != (1,):
            return None
        drawable = window
        if window == self.redirected:
            drawable = self.lib.xcb_generate_id(self.conn)
            if not self.composite_request(6, window, drawable):  # NameWindowPixmap
                return None
        elif self.prop(self.root, "_NET_ACTIVE_WINDOW")[:1] != (window,):
            return None
        try:
            return self.read_image(drawable)
        finally:
            if drawable != window:
                self.lib.xcb_free_pixmap(self.conn, drawable)
                self.lib.xcb_flush(self.conn)

    def read_image(self, drawable):
        lib = self.lib
        geometry = lib.xcb_get_geometry_reply(self.conn, lib.xcb_get_geometry(self.conn, drawable), None)
        if not geometry:
            return None
        width, height = unpack_from("=HH", ct.string_at(geometry, 20), 16)
        self.free(geometry)
        if not width or not height or width * height > 4096 * 2160:
            return None
        cookie = lib.xcb_get_image(self.conn, 2, drawable, 0, 0, width, height, -1)
        reply = lib.xcb_get_image_reply(self.conn, cookie, None)
        if not reply:
            return None
        try:
            depth = ct.c_ubyte.from_address(reply + 1).value
            length = ct.c_uint32.from_address(reply + 4).value * 4
            if depth not in (24, 32) or length != width * height * 4:
                return None
            pixels = (ct.c_ubyte * length).from_address(reply + 32)
            image = QImage(pixels, width, height, width * 4, QImage.Format_RGB32)
            return image.scaled(496, 278, Qt.KeepAspectRatio, Qt.FastTransformation).copy()
        finally:
            self.free(reply)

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
    preview: QImage | None = None

    def set_window(self, window):
        if self.window != window:
            self.preview = None
            self.window = window


class Overview(Sheet):
    def __init__(self, manager, screen):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("overview")
        self.setWindowTitle("会话总览")
        self.manager = manager
        self.tiles = {}
        self.bounds = screen.availableGeometry()
        self.setScreen(screen)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.setSpacing(12)
        header = QHBoxLayout()
        header.addWidget(WindowDot("关闭", "#ff5f57", "close", self.reject))
        header.addSpacing(6)
        header.addWidget(label("会话总览", "section"))
        header.addStretch()
        if manager.owner.busy:
            header.addWidget(button("返回主页", self.home))
        layout.addLayout(header)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("settingsScroll")
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        body = QWidget()
        body.setObjectName("settingsPage")
        self.grid = QGridLayout(body)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(12)
        self.scroll.setWidget(body)
        layout.addWidget(self.scroll)
        self.timer = QTimer(self)
        self.timer.timeout.connect(manager.preview_active)
        self.timer.start(500)
        self.rebuild()

    def rebuild(self):
        owner = self.manager.owner
        handlers = [h for h, e in self.manager.entries.items() if not e.stopping]
        if not handlers:
            self.reject()
            return
        selected = next((h for h, tile in self.tiles.items() if tile.hasFocus()), owner.active_session)
        for tile in self.tiles.values():
            self.grid.removeWidget(tile)
            tile.hide()
            tile.deleteLater()
        self.tiles.clear()
        self.columns = min(len(handlers), 3, max(1, (self.bounds.width() - 80) // 280))
        rows = (len(handlers) + self.columns - 1) // self.columns
        for index, handler in enumerate(handlers):
            entry = self.manager.entries[handler]
            protocol = "Moonlight" if "moonlight" in entry.profile else "RDP"
            if handler is owner.phone:
                protocol = "Android"
            tile = PreviewTile(entry, protocol, owner.busy and owner.active_session is handler)
            tile.clicked.connect(lambda checked=False, h=handler: self.choose(h))
            self.tiles[handler] = tile
            self.grid.addWidget(tile, *divmod(index, self.columns))
        height = min(rows * 214 + 78, self.bounds.height() - 48)
        self.resize(self.columns * 280 + (50 if height < rows * 214 + 78 else 28), height)
        self.move(self.bounds.center() - self.rect().center())
        self.grid.activate()
        self.focus_tile(self.tiles.get(selected, self.tiles[handlers[0]]))

    def focus_tile(self, tile):
        tile.setFocus()
        self.scroll.ensureWidgetVisible(tile, 0, 4)

    def keyPressEvent(self, event):
        keys = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -self.columns, Qt.Key_Down: self.columns}
        tiles = list(self.tiles.values())
        current = self.focusWidget()
        if event.key() in keys and tiles:
            index = tiles.index(current) if current in tiles else 0
            self.focus_tile(tiles[(index + keys[event.key()]) % len(tiles)])
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter) and current in tiles:
            current.click()
        else:
            super().keyPressEvent(event)

    def home(self):
        self.manager.home()

    def choose(self, handler):
        self.manager.switch(handler)

    def hideEvent(self, event):
        self.timer.stop()
        if self.manager.overview is self:
            self.manager.overview = None
            if self.manager.x:
                self.manager.x.redirect(0)
        super().hideEvent(event)
        self.deleteLater()


class SessionManager(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.entries = {}
        self.overview = None
        self.x = None
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.track)

    def shortcut_label(self):
        if not self.x or not self.x.keys:
            return ""
        return "Ctrl+Alt+Shift+←/→" if self.x.modifiers & 1 else "Ctrl+Alt+←/→"

    def find(self, profile_id):
        return next((h for h, e in self.entries.items() if e.profile["id"] == profile_id), None)

    @staticmethod
    def serial_conflict(first, second):
        devices = {item.split("=")[1] for item in second.get("serial", ())}
        usb = second.get("usb", "").lower().replace(":", "-")
        for item in first.get("serial", ()):
            device = item.split("=")[1]
            if device in devices or device[:9] == usb:
                return True
        return False

    def device_conflict(self, request):
        # Keep reservations through backgrounding, reconnect and process shutdown.
        for entry in self.entries.values():
            used = entry.permissions
            if self.serial_conflict(request, used) or self.serial_conflict(used, request):
                return f"USB 串口已被「{entry.profile['name']}」占用，请先断开该桌面。"
            for channel, target, title in (("camera", "cameraId", "摄像头"),
                                           ("usb", "usb", "USB 外设"),
                                           ("microphone", "source", "麦克风"),
                                           ("drive", None, "USB 存储")):
                if channel not in used or channel not in request:
                    continue
                current, wanted = used.get(target), request.get(target)
                if current and wanted and current.lower() != wanted.lower():
                    continue
                return f"{title}已被「{entry.profile['name']}」占用，请先断开该桌面。"
        return ""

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
        if self.overview:
            self.overview.rebuild()
            self.preview_active()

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
            previous = entry.window
            entry.set_window(window)
            if window and window != previous:
                if "moonlight" not in entry.profile:
                    self.set_state(handler, "已连接")
                if foreground and not QApplication.activeModalWidget() and not entry.stopping:
                    self.x.activate(window)
            elif previous and not window and "moonlight" not in entry.profile:
                self.set_state(handler, "重连中")
            if window and not foreground:
                # SDL may replace _NET_WM_STATE even while the window is iconic.
                if self.x.prop(window, "WM_STATE")[:1] != (3,):
                    self.x.minimize(window)

    def background(self):
        owner = self.owner
        from_overview = self.overview is not None
        if self.overview:
            self.overview.accept()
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
            if not from_overview and not entry.stopping and self.x.windows([handler]).get(handler) == entry.window:
                snapshot = self.x.capture(entry.window)
                if snapshot is not None:
                    entry.preview = snapshot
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
        elif self.overview:
            self.overview.accept()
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
        if self.overview or self.owner.editor or QApplication.activeModalWidget():
            return
        if not any(not entry.stopping for entry in self.entries.values()):
            return
        self.overview = Overview(self, button.screen())
        self.preview_active()
        self.overview.show()
        self.overview.raise_()

    def preview_active(self):
        panel = self.overview
        handler = self.owner.active_session
        if not panel or not self.x or not self.owner.busy or handler not in panel.tiles:
            return
        entry = self.entries[handler]
        tile = panel.tiles[handler]
        window = self.x.windows([handler]).get(handler, 0)
        if window != entry.window:
            tile.live = False
            tile.update()
            return
        self.x.redirect(window)
        # Without redirection a covered X11 window can return black pixels.
        # Keep the unobscured snapshot taken before opening the popup.
        if panel.isVisible() and not self.x.redirected:
            tile.live = False
            tile.update()
            return
        image = self.x.capture(window)
        tile.live = image is not None and self.x.redirected == window
        if image is not None:
            entry.preview = image
        tile.update()

    def stop(self, handler):
        entry = self.entries.get(handler)
        if entry and not entry.stopping:
            entry.stopping = True
            entry.state = "正在断开"
            self.update_cards()
            handler.stop()

    def stop_all(self):
        if self.overview:
            self.overview.reject()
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
