"""Read local GameStream advertisements via Avahi, without scanning the subnet."""
from ipaddress import IPv4Address

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import QComboBox


def addresses(output):
    result = []
    for line in output.decode("utf8", "replace").splitlines():
        fields = line.split(";")
        if len(fields) < 9 or fields[0] != "=" or fields[2] != "IPv4":
            continue
        if fields[4] != "_nvstream._tcp" or fields[8] != "47989":
            continue
        try:
            ip = IPv4Address(fields[7])
        except ValueError:
            continue
        if ip.is_multicast or ip.is_unspecified or ip.is_loopback:
            continue
        if str(ip) not in result:
            result.append(str(ip))
    return result[:64]


class HostPicker(QComboBox):
    def __init__(self, host, parent):
        super().__init__(parent)
        self.setEditable(True)
        self.setAccessibleName("Sunshine 主机地址")
        self.setEditText(host)
        self.open_results = False
        self.discovery = QProcess(self)
        self.discovery.setStandardErrorFile(QProcess.nullDevice())
        self.discovery.finished.connect(self.populate)
        self.discovery.errorOccurred.connect(self.unavailable)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.discovery.kill)

    def discover(self, *, show_results=True):
        self.open_results = show_results
        if self.discovery.state() == QProcess.NotRunning:
            self.discovery.start("/usr/bin/avahi-browse", ["-rptk", "_nvstream._tcp"])
            self.timeout.start(6000)

    def unavailable(self, error):
        if error == QProcess.FailedToStart:
            self.timeout.stop()
            self.lineEdit().setPlaceholderText("未安装 Avahi，请输入主机地址")

    def populate(self):
        self.timeout.stop()
        current = self.currentText()
        hosts = addresses(bytes(self.discovery.readAllStandardOutput()))
        self.blockSignals(True)
        self.clear()
        self.addItems(hosts)
        self.setEditText(current)
        self.blockSignals(False)
        if self.open_results and self.isVisible() and hosts:
            self.showPopup()
        elif not hosts:
            self.lineEdit().setPlaceholderText("未发现主机，请输入地址")

    def stop(self):
        self.open_results = False
        self.timeout.stop()
        if self.discovery.state() != QProcess.NotRunning:
            self.discovery.kill()
            self.discovery.waitForFinished(1000)
