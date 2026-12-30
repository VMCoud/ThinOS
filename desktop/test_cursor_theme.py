"""Check Xcursor files independently of the host desktop."""
import struct
import tempfile
import unittest
from pathlib import Path

import cursor_theme


class CursorTests(unittest.TestCase):
    def test_size(self):
        for width, height, expected in [(1366, 768, 28), (1920, 1080, 28),
                                        (1440, 2560, 36), (3840, 2160, 56)]:
            self.assertEqual(cursor_theme.size_for_screen(width, height), expected)

    def test_theme(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for size in (28, 36, 56):
                folder = base / str(size)
                cursor_theme.build(folder, size)
                for name in ("left_ptr", "hand2", "xterm", "watch", "left_ptr_watch",
                             "forbidden", "openhand", "closedhand", "size_ver", "size_hor",
                             "size_bdiag", "size_fdiag", "crosshair", "fleur", "help"):
                    data = (folder / name).read_bytes()
                    magic, header, version, count = struct.unpack_from("<4I", data)
                    self.assertEqual((magic, header, version), (0x72756358, 16, 0x10000))
                    animated = name in ("watch", "left_ptr_watch")
                    self.assertGreaterEqual(count, 8 if animated else 1)
                    frames = set()
                    for index in range(count):
                        kind, nominal, offset = struct.unpack_from("<3I", data, 16 + index * 12)
                        self.assertEqual((kind, nominal), (0xfffd0002, size))
                        fields = struct.unpack_from("<9I", data, offset)
                        self.assertEqual(fields[:6], (36, kind, size, 1, size, size))
                        x, y, delay = fields[6:]
                        self.assertTrue(x < size and y < size)
                        if animated:
                            self.assertTrue(30 <= delay <= 120)
                        frame = data[offset + 36:offset + 36 + size * size * 4]
                        frames.add(frame)
                        self.assertEqual(len(frame), size * size * 4)
                        self.assertIn(0, frame[3::4])
                        self.assertIn(255, frame[3::4])
                        if name in ("left_ptr", "hand2", "xterm"):
                            self.assertGreater(frame[(y * size + x) * 4 + 3], 100)
                    self.assertEqual(len(frames), count)
                for alias, target in [("default", "left_ptr"), ("pointer", "hand2"),
                                      ("text", "xterm"), ("wait", "watch"), ("grab", "openhand")]:
                    self.assertEqual((folder / alias).read_bytes(), (folder / target).read_bytes())
