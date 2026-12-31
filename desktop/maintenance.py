"""Administrator diagnostics, local desktop backups and version information."""
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sys
from datetime import datetime
from time import monotonic

from PySide6.QtCore import QProcess, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import QCheckBox, QMessageBox, QPlainTextEdit, QProgressBar

import software
import protection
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

    @staticmethod
    def old_caches():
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


class Protection(Controls):
    updated = Signal()

    def __init__(self, launcher):
        super().__init__("健康状态")
        self.launcher = launcher
        self.status = label("", "health")
        self.status.setWordWrap(True)
        self.form.addRow(self.status)
        self.rows = {}
        for title in ("桌面心跳", "配置服务", "桌面偏好", "自动备份", "可用空间"):
            value = self.rows[title] = label()
            value.setWordWrap(True)
            self.form.addRow(title, value)
        self.actions(button("立即检查", self.check), button("一键修复", self.repair, "primary"))
        self.heal = QCheckBox("自动自愈")
        self.backup = QCheckBox("自动备份桌面偏好")
        for key, control in (("heal", self.heal), ("backup", self.backup)):
            control.setChecked(protection.options()[key])
            control.clicked.connect(lambda enabled, key=key: self.change(key, enabled))
            self.form.addRow(control)
        self.note.setText("连续 45 秒无响应时重启桌面。自动恢复偏好需同时启用两个选项。")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start(5000)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def change(self, key, enabled):
        try:
            protection.configure(**{key: enabled})
            protection.record(("自动自愈" if key == "heal" else "自动备份") + ("已启用" if enabled else "已关闭"))
            self.note.setText("设置已保存。自动恢复偏好需同时启用两个选项。")
        except (OSError, ValueError):
            getattr(self, key).setChecked(protection.options()[key])
            self.note.setText("无法保存，请检查剩余空间与目录权限。")
        self.refresh()

    def refresh(self):
        pulse = getattr(self.launcher, "heartbeat_at", None)
        elapsed = int(monotonic() - pulse) if pulse is not None else None
        online = getattr(self.launcher, "online", False)
        healthy = online and elapsed is not None and elapsed < protection.TIMEOUT
        self.rows["桌面心跳"].setText(f"{elapsed} 秒前" if elapsed is not None else "未接入监测")
        self.rows["配置服务"].setText("已同步" if online else "等待同步")
        backed = protection.options()["backup"]
        current = None
        for title, name in (("桌面偏好", "system.json"), ("自动备份", "automatic.json")):
            try:
                data = prefs.validated(name)
                if name == "system.json":
                    current = data
                    state = "校验通过"
                else:
                    state = "与当前偏好一致" if data == current else "可用于恢复"
                    if backed and current is not None and data != current:
                        healthy = False
            except FileNotFoundError:
                state = "使用默认值" if name == "system.json" else "暂无备份"
                if name == "system.json" and (prefs.folder() / "automatic.json").exists():
                    state = "偏好文件缺失"
                    healthy = False
                if name == "automatic.json" and backed and current is not None:
                    healthy = False
            except (ValueError, OSError):
                healthy = False
                state = "读取或校验失败"
            self.rows[title].setText(state)
        try:
            free, low = protection.disk_status()
            healthy = healthy and not low
            space = f"{free / 2**30:.2f} GiB" + (" · 空间不足" if low else "")
        except OSError:
            healthy = False
            space = "无法读取"
        self.rows["可用空间"].setText(space)
        if getattr(self.launcher, "safe_mode", False):
            healthy = False
            title = "安全模式 · 已暂停自动连接和硬件偏好恢复"
        else:
            title = "系统运行正常" if healthy else "请检查以下项目"
        self.status.setText("●  " + title)
        self.status.setProperty("healthy", healthy)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.updated.emit()

    def check(self):
        self.refresh()
        self.note.setText("上次检查  " + datetime.now().strftime("%H:%M:%S"))

    def repair(self):
        if not confirm(self, "一键修复", "检查并修复桌面偏好和自动备份，清理未使用的旧版指针缓存？"):
            return
        try:
            for path in Disk.old_caches():
                shutil.rmtree(path)
            healthy = protection.repair()
            if healthy and self.launcher:
                self.launcher.apply_preferences()
            result = "偏好检查与缓存清理完成" if healthy else "缺少有效备份，请在系统维护中手动恢复"
        except (OSError, ValueError):
            result = "修复未完成，请检查目录权限和剩余空间"
        protection.record(result)
        self.note.setText(result)
        self.refresh()


class RecoveryLog(Controls):
    def __init__(self):
        super().__init__("故障与恢复记录")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFixedHeight(132)
        self.log.setPlaceholderText("暂无记录")
        self.form.addRow(self.log)
        self.note.hide()

    def refresh(self):
        text = "\n".join(reversed(protection.history()))
        if text != self.log.toPlainText():
            self.log.setPlainText(text)


class Maintenance(Controls):
    def __init__(self, launcher, draft):
        super().__init__("系统维护")
        self.launcher = launcher
        self.draft = draft or {}
        self.backup_status = label("", "muted")
        self.form.addRow("本机桌面偏好", self.backup_status)
        self.actions(button("立即备份", self.backup), button("恢复备份", self.restore),
                     button("恢复默认", self.reset, "danger"))
        self.keep = QCheckBox("恢复默认时保留网络自动恢复与远程唤醒设置")
        self.keep.setChecked(True)
        self.form.addRow(self.keep)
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
            current = prefs.validated("system.json") if (prefs.folder() / "system.json").exists() else {}
            prefs.write(current, "backup.json")
            self.refresh()
            self.note.setText("已备份到本机。")
        except (OSError, ValueError):
            self.note.setText("备份失败，请检查目录权限和磁盘空间。")

    def restore(self):
        self.replace("恢复上次备份", True)

    def reset(self):
        self.replace("将当前有效设置写入手动备份（覆盖旧备份），恢复默认桌面偏好", False)

    def replace(self, title, backup):
        if not confirm(self, title, f"{title}并覆盖当前本机桌面偏好？硬件设置在下次桌面启动时生效。"):
            return
        try:
            if backup:
                prefs.write(prefs.read("backup.json"))
            else:
                protection.reset_preferences(self.keep.isChecked())
                self.refresh()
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


class Software(Controls):
    def __init__(self, launcher):
        super().__init__("软件更新")
        self.launcher = launcher
        self.current = text(ROOT / "VERSION")
        self.form.addRow("当前版本", label(self.current[:16]))
        self.latest = label("等待检查")
        self.form.addRow("最新版本", self.latest)
        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setMaximumHeight(120)
        self.form.addRow(self.notes)
        self.progress = QProgressBar()
        self.form.addRow(self.progress)
        self.actions(button("检查更新", self.check), button("下载或续传", lambda: self.fetch("online")),
                     button("离线包…", self.offline))
        self.install = button("安装并重启桌面", lambda: self.activate(self.digest), "primary")
        self.install.setEnabled(False)
        self.actions(self.install, button("回退上一版", lambda: self.activate("rollback")))
        self.network = QNetworkAccessManager(self)
        self.reply = None
        self.digest = None
        self.checked = False
        self.last = label("", "muted")
        self.last.setWordWrap(True)
        self.form.addRow(self.last)

    def refresh(self):
        result = Path("/var/lib/thinos-local-update/result")
        if not Path("/run/thinos-settings.sock").exists():
            result = Path.home() / ".local/share/thinos/official.result"
        self.last.setText(text(result) if result.is_file() else "仅接受 ThinOS 官方签名包。")
        if not self.checked:
            self.check()

    def check(self):
        if self.reply or self.process:
            return
        self.checked = True
        self.latest.setText("正在检查…")
        request = QNetworkRequest(QUrl(software.API + "latest"))
        request.setRawHeader(b"User-Agent", b"ThinOS")
        request.setTransferTimeout(15000)
        self.reply = self.network.get(request)
        self.reply.finished.connect(self.received)

    def received(self):
        reply, self.reply = self.reply, None
        reply.deleteLater()
        try:
            item = software.release(json.loads(bytes(reply.readAll())))
            state = "已是最新版" if item["version"] == self.current else item["version"][:12]
            self.latest.setText(f"{state} · {item['size']/2**20:.1f} MiB")
            self.notes.setPlainText(item["notes"])
        except (KeyError, TypeError, ValueError):
            self.latest.setText("无法获取签名版本，可重试或选择离线包。")

    def offline(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, "选择官方升级包", "", "ThinOS (*.thinos)")
        if path:
            self.fetch(path)

    def fetch(self, source):
        if self.process:
            return
        self.install.setEnabled(False)
        self.progress.setValue(0)
        self.note.setText("正在读取并验证升级包…")
        proc = self.process = QProcess(self)
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.readyReadStandardOutput.connect(self.progress_changed)
        proc.finished.connect(self.finished)
        proc.errorOccurred.connect(self.failed)
        proc.start(sys.executable, ["-I", "-B", str(ROOT / "desktop/software.py"), source])

    def progress_changed(self):
        proc = self.sender()
        if self.process is not proc:
            return
        while proc.canReadLine():
            line = bytes(proc.readLine()).strip()
            if line.isdigit():
                self.progress.setValue(int(line))
            else:
                proc.setProperty("package", line.decode())

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.finished(-1)

    def finished(self, code, status=None):
        proc = self.sender()
        if self.process is not proc:
            return
        self.process = None
        proc.deleteLater()
        if code or status != QProcess.NormalExit or not proc.property("package"):
            self.note.setText("下载或验签失败。检查网络、存储空间和包来源后重试。")
            return
        data = json.loads(proc.property("package"))
        self.digest = data["digest"]
        self.progress.setValue(100)
        self.note.setText("签名验证通过 · " + data["version"][:12])
        self.install.setEnabled(data["version"] != self.current)

    def activate(self, value):
        if not value or self.process:
            return
        if not confirm(self, "切换版本", "确认切换应用版本并重启桌面？当前会话将断开。"):
            return
        token = getattr(self.launcher, "admin", None)
        if not token:
            self.note.setText("请重新解锁管理员。")
            return
        if not Path("/run/thinos-settings.sock").exists():
            try:
                software.request_local(value)
                self.note.setText("已提交给独立启动器。")
            except (ValueError, OSError):
                self.note.setText("请检查安装目录写权限、备份及独立启动器。")
            return
        self.run(sys.executable, ["-I", "-B", str(ROOT / "deploy/kiosk.py"), "settings-client"],
                 self.submitted, timeout=14000, data=json.dumps([token, "software", value]).encode())

    def submitted(self, ok, output):
        self.note.setText("已提交，请等待桌面重启或查看操作结果。" if ok else "请检查管理员授权和系统服务。")

    def stop(self):
        if self.reply:
            self.reply.abort()
        super().stop()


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
