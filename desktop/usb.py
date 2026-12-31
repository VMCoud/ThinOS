"""Only local USB block devices and their own filesystem mounts are eligible."""
from pathlib import Path
import re
import os

from PySide6.QtWidgets import QComboBox
from peripherals import read
from settings import Controls
from visual import button


def volumes(root=Path("/sys/class/block"), mounts=Path("/proc/self/mountinfo")):
    paths = {}
    for line in read(mounts).splitlines():
        fields = line.split()
        if len(fields) >= 6 and fields[3] == "/":
            paths[fields[2]] = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[4])
    for node in sorted(root.glob("sd*")):
        if not re.fullmatch(r"sd[a-z]+\d*", node.name):
            continue
        try:
            path = node.resolve(strict=True)
        except OSError:
            continue
        if not any(re.fullmatch(r"usb\d+", part) for part in path.parts):
            continue
        if any(node.glob(node.name + "[0-9]*")):
            continue
        size = read(node / "size")
        if size.isdecimal() and int(size):
            yield "/dev/" + node.name, int(size) * 512, paths.get(read(node / "dev"), "")


def shared_paths():
    for _, _, mount in volumes():
        if (mount.startswith(("/media/", "/run/media/")) and os.path.ismount(mount)
                and re.fullmatch(r"[\w./ -]+", mount) and os.path.realpath(mount) == mount):
            yield mount


def mapped_drives():
    return [f"/drive:USB{index},{path}" for index, path in enumerate(shared_paths(), 1)]


class Storage(Controls):
    def __init__(self):
        super().__init__("USB 存储")
        self.devices = QComboBox()
        self.devices.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.devices.currentIndexChanged.connect(self.select)
        self.form.addRow("卷", self.devices)
        self.mount = button("挂载", lambda: self.change("mount"))
        self.eject = button("安全卸载", lambda: self.change("unmount"))
        self.actions(self.mount, self.eject)

    def refresh(self):
        if self.process:
            return
        self.devices.clear()
        for path, size, mount in volumes():
            self.devices.addItem(f"{path}   ·   {size / 2**30:.1f} GiB", (path, size, mount))
        self.select()

    def select(self):
        item = self.devices.currentData()
        self.mount.setEnabled(bool(item and not item[2]))
        self.eject.setEnabled(bool(item and item[2].startswith(("/media/", "/run/media/"))))
        if not item:
            self.note.setText("未检测到 USB 存储卷。")
        elif item[2]:
            self.note.setText(f"已挂载到 {item[2]}。拔出前请卸载设备上的全部卷。")
        else:
            self.note.setText("未挂载")

    def change(self, action):
        item = self.devices.currentData()
        if not item or item not in list(volumes()):
            self.refresh()
            self.note.setText("设备已变化，请重新选择。")
            return
        self.run("udisksctl", [action, "--no-user-interaction", "-b", item[0]],
                 lambda ok, _: self.refresh() if ok else None, 20000)
