import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from moonlight_discovery import addresses
from moonlight_library import Library


class HostTests(unittest.TestCase):
    def test_discovery(self):
        record = b"=;eth0;IPv4;PC;_nvstream._tcp;local;pc.local;192.168.1.9;47989;\n"
        rows = [record, record, record.replace(b"47989", b"22"),
                record.replace(b"192.168.1.9", b"bad"),
                record.replace(b"_nvstream", b"_ssh"), b"+;eth0\n"]
        self.assertEqual(addresses(b"".join(rows)), ["192.168.1.9"])

    def test_application_selection_survives_refresh(self):
        app = QApplication.instance() or QApplication([])
        library = Library()
        library.setEditText("Studio")
        library.populate("pc", ["Desktop", "Studio"])
        app.processEvents()
        self.assertEqual(library.currentText(), "Studio")
        library.stop()
