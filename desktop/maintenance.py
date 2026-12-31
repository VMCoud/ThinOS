"""Administrator diagnostics, local desktop backups and version information."""
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sys
from datetime import datetime

from PySide6.QtCore import QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import QMessageBox, QPlainTextEdit, QProgressBar

import system_preferences as prefs
from settings import Controls
from visual import button, label

ROOT = Path(__file__).resolve().parents[1]


def text(path):
    try:
        return path.read_text("utf8").strip()[:100] or "—"
    except (OSError, UnicodeError):
        return "—"


def confirm(owner, title, message):
    return QMessageBox.question(owner, title, message, QMessageBox.Yes | QMessageBox.Cancel,
                                QMessageBox.Cancel) == QMessageBox.Yes


class Disk(Controls):
    def __init__(self):
        super().__init__("存储空间")
        self.usage = QProgressBar()
        self.summary = label()
        self.summary.setWordWrap(True)
        self.form.addRow("用户分区", self.usage)
        self.form.addRow(self.summary)
        self.clean = button("清理旧版指针缓存", self.clear)
        self.form.addRow(self.clean)

    def old_caches(self):
        root = Path.home() / ".cache/thinos/cursors"
        active = os.environ.get("XCURSOR_PATH", "").split(":")[0]
        if not active or root.is_symlink() or Path(active).parent != root:
            return []
        return [p for p in root.glob("*") if re.fullmatch(r"[0-9a-f]{12}-[0-9]+", p.name)
                and not p.is_symlink() and p.is_dir() and p != Path(active)]

    def refresh(self):
        try:
            total, used, free = shutil.disk_usage(Path.home())
            self.usage.setValue(round(100 * used / total))
            self.summary.setText(f"已用 {used / 2**30:.2f} GiB    ·    可用 {free / 2**30:.2f} GiB"
                                 f"    ·    总计 {total / 2**30:.2f} GiB")
            caches = self.old_caches()
            self.note.setText(f"可清理 {len(caches)} 个旧版指针缓存目录。")
            self.clean.setEnabled(bool(caches))
        except OSError:
            self.note.setText("无法读取存储信息。")

    def clear(self):
        if confirm(self, "清理缓存", "删除 ThinOS 未使用的旧版指针缓存？"):
            try:
                for path in self.old_caches():
                    shutil.rmtree(path)
                self.refresh()
            except OSError:
                self.note.setText("部分缓存清理失败，请检查目录权限。")


class Maintenance(Controls):
    def __init__(self, launcher, draft):
        super().__init__("系统维护")
        self.launcher = launcher
        self.draft = draft or {}
        self.backup_status = label("", "muted")
        self.form.addRow("本机桌面偏好", self.backup_status)
        self.actions(button("立即备份", self.backup), button("恢复备份", self.restore),
                     button("恢复默认", self.reset, "danger"))
        detail = label("备份包括外观、时钟、锁定时间、显示、键鼠、默认音频设备与节能偏好。", "muted")
        detail.setWordWrap(True)
        self.form.addRow(detail)
        self.form.addRow(button("网络诊断与服务日志摘要", self.diagnose))
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setPlaceholderText("检查网关、默认桌面、声音、显示和远程客户端")
        self.report.setMinimumHeight(200)
        self.form.addRow(self.report)

    def refresh(self):
        try:
            stamp = (prefs.folder() / "backup.json").stat().st_mtime
            self.backup_status.setText(datetime.fromtimestamp(stamp).strftime("上次备份  %Y-%m-%d %H:%M"))
        except OSError:
            self.backup_status.setText("暂无备份")

    def backup(self):
        if (prefs.folder() / "backup.json").exists() and not confirm(self, "备份", "覆盖上次桌面偏好备份？"):
            return
        try:
            prefs.write(prefs.read(), "backup.json")
            self.refresh()
            self.note.setText("已备份到本机。")
        except (OSError, ValueError):
            self.note.setText("备份失败，请检查目录权限和磁盘空间。")

    def restore(self):
        self.replace("恢复上次备份", True)

    def reset(self):
        self.replace("恢复默认桌面偏好", False)

    def replace(self, title, backup):
        if not confirm(self, title, f"{title}并覆盖当前本机桌面偏好？硬件设置在下次桌面启动时生效。"):
            return
        try:
            prefs.write(prefs.read("backup.json") if backup else {})
            if self.launcher:
                self.launcher.apply_preferences()
            self.note.setText("桌面偏好已更新。硬件设置在下次桌面启动时生效。")
        except (OSError, ValueError):
            self.note.setText("操作失败，请检查备份内容和目录权限。")

    def diagnose(self):
        profile = next((p for p in self.draft.get("profiles", []) if p["id"] == self.draft.get("defaultId")), {})
        self.run(sys.executable, ["-I", "-B", "-X", "utf8", str(ROOT / "desktop/diagnostics.py"),
                                  "diagnose", profile.get("host", ""), str(profile.get("port", 0))],
                 self.show_report, 24000)

    def show_report(self, ok, output):
        self.report.setPlainText(output.strip() if ok else "无法完成诊断，请检查系统服务。")


class About(Controls):
    def __init__(self):
        super().__init__("关于本机")
        self.version = text(ROOT / "VERSION")
        self.form.addRow("ThinOS", label(self.version))
        self.form.addRow("系统", label(platform.system() + "  " + platform.release()))
        self.form.addRow("硬件型号", label(text(Path("/sys/class/dmi/id/product_name"))))
        self.form.addRow("处理器架构", label(platform.machine()))
        self.clients = label("", "muted")
        self.clients.setWordWrap(True)
        self.form.addRow("客户端", self.clients)
        self.check = button("检查 GitHub 主分支更新", self.check_update)
        self.form.addRow(self.check)
        self.network = QNetworkAccessManager(self)
        self.reply = None

    def refresh(self):
        if self.process or self.reply:
            return
        self.versions = []
        self.queue = [("xfreerdp3", "/version"), (str(ROOT / "android/scrcpy"), "--version"),
                      (str(ROOT / "android/adb"), "version")]
        self.next_client()

    def next_client(self):
        if not self.queue:
            self.clients.setText("\n".join(self.versions))
            self.note.clear()
            return
        program, arg = self.queue.pop(0)

        def done(ok, output):
            lines = output.strip().splitlines()
            value = lines[0].split(" <")[0][:60] if ok and lines else Path(program).name + " 暂不可用"
            self.versions.append(value)
            self.next_client()

        self.run(program, [arg], done, 3000)

    def check_update(self):
        if self.reply:
            return
        self.check.setEnabled(False)
        self.note.setText("正在查询最新提交…")
        request = QNetworkRequest(QUrl("https://api.github.com/repos/VMCoud/ThinOS/commits/main"))
        request.setTransferTimeout(8000)
        request.setRawHeader(b"User-Agent", b"ThinOS")
        self.reply = self.network.get(request)
        self.reply.finished.connect(self.checked)

    def checked(self):
        reply, self.reply = self.reply, None
        reply.deleteLater()
        self.check.setEnabled(True)
        try:
            sha = json.loads(bytes(reply.readAll()))["sha"]
            if not isinstance(sha, str) or not re.fullmatch("[a-f0-9]{40}", sha):
                raise ValueError
            if self.version == sha:
                self.note.setText("本机构建与主分支一致。")
            else:
                self.note.setText(f"最新源码提交 {sha[:12]}，本机构建 {self.version[:32]}。")
        except (ValueError, KeyError, TypeError):
            self.note.setText("查询失败，请检查网络或仓库访问权限。")

    def stop(self):
        if self.reply:
            self.reply.abort()
        super().stop()
