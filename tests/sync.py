"""Live loopback test: isolated database, real Qt + Go + Chromium, no RDP."""
import os
import json
import secrets
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from playwright.sync_api import sync_playwright
from PySide6.QtWidgets import QApplication
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from main import Launcher
from remote_control import RemoteControl
from session import Session
from visual import Card, apply_style, font
from PySide6.QtGui import QFontDatabase, QTextLayout


def wait(check):
    for _ in range(500):
        app.processEvents()
        if check():
            return
        time.sleep(.02)
    raise TimeoutError(check)


def check_theme(page, surface, mode):
    panel = page.locator(surface)
    panel.wait_for()
    expected = "rgb(255, 255, 255)" if mode == "light" else "rgb(44, 44, 46)"
    assert panel.evaluate("el => getComputedStyle(el).backgroundColor") == expected
    assert panel.evaluate("el => getComputedStyle(el).colorScheme") == mode
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth")
    assert panel.locator("input.switch:visible").evaluate_all("""switches => switches.every(el => {
        const thumb = getComputedStyle(el, '::before')
        return el.clientHeight >= parseFloat(thumb.height) && el.clientWidth >= parseFloat(thumb.width)
    })""")
    assert panel.locator("button:visible").evaluate_all(
        "buttons => buttons.every(b => b.scrollWidth <= b.clientWidth)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_submissions(page, window, original):
    dialog = page.get_by_role("dialog")

    def submit(revision, label="保存桌面"):
        dialog.get_by_role("button", name=label, exact=True).click()
        dialog.wait_for(state="hidden")
        page.get_by_text(f"配置版本 {revision}", exact=True).wait_for()
        wait(lambda: window.data["revision"] == revision)
        assert window.data["defaultId"] == original["id"] and not window.data["autoConnect"]
        assert window.data["profiles"][0] == original

    page.get_by_role("button", name="添加桌面", exact=True).click()
    page.fill("#name", "备用桌面")
    page.fill("#host", "spare.example.test")
    page.fill("#username", "bob")
    submit(4)
    added = window.data["profiles"][1]
    assert added["id"] and added["id"] != original["id"]
    assert added == dict(original, id=added["id"], name="备用桌面",
                         host="spare.example.test", username="bob")
    tools = page.get_by_role("group", name="备用桌面 的操作", exact=True)
    tools.get_by_role("button", name="编辑", exact=True).click()
    page.fill("#port", "3391")
    dialog.get_by_role("switch", name="共享剪贴板").check()
    dialog.locator(".redirect summary").click()
    dialog.get_by_role("switch", name="重定向麦克风").check()
    dialog.locator("#usb").fill("1234:ABCD")
    dialog.locator("#source").fill("alsa_input.test")
    serial = dialog.locator("#serial")
    serial.fill("COM3=1a86-5523-pci_1-0")
    serial.press("End")
    serial.press("Enter")
    serial.press_sequentially("COM99=0403-6001-pci_2-0")
    submit(5)
    redirect = dict(microphone=True, printer=False, camera=False, drive=False, usb="1234:abcd", source="alsa_input.test",
                    serial=["COM3=1a86-5523-pci_1-0", "COM99=0403-6001-pci_2-0"])
    assert window.data["profiles"] == [original, dict(added, port=3391, clipboard=True, redirect=redirect)]
    tools.get_by_role("button", name="删除", exact=True).click()
    submit(6, "确认删除")
    assert window.data["profiles"] == [original]
    tools.wait_for(state="detached")
    print("PASS Web → Qt: add/edit/delete revisions 4/5/6, default unchanged")


def run(state, port, browser, admin):
    url = f"http://127.0.0.1:{port}"
    assert not (state / "admin.token").exists()
    viewer = (state / "viewer.token").read_text().strip()
    page = browser.new_page(viewport=dict(width=1440, height=900))
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(url)
    to_light = page.get_by_role("button", name="浅色模式", exact=True)
    to_dark = page.get_by_role("button", name="深色模式", exact=True)
    check_theme(page, ".login-panel", "light")
    page.screenshot(path=str(out / "login-light.png"))
    to_dark.click()
    check_theme(page, ".login-panel", "dark")
    page.screenshot(path=str(out / "login-dark.png"))
    page.set_viewport_size(dict(width=360, height=640))
    to_light.click()
    to_dark.wait_for()
    check_theme(page, ".login-panel", "light")
    page.screenshot(path=str(out / "login-light-mobile.png"))
    page.set_viewport_size(dict(width=1440, height=900))
    assert page.input_value("#account") == "admin"
    assert page.locator("#secret").get_attribute("type") == "password"
    page.fill("#secret", "wrong")
    page.press("#secret", "Enter")
    page.get_by_text("用户名或密码错误", exact=True).wait_for()
    assert not page.input_value("#secret")
    page.fill("#secret", admin)
    page.press("#secret", "Enter")
    page.get_by_text("配置版本 1", exact=True).wait_for()
    check_theme(page, ".startup", "light")
    window = Launcher(viewer, url, Session, True)
    window.resize(1920, 1080)
    window.show()
    wait(lambda: window.online)
    assert window.home.phone_button.isVisible() and window.home.phone_button.isEnabled()
    seat = (state / "seat.token").read_text().strip()
    assert seat != viewer
    window.remote = RemoteControl(window, seat)
    window.remote.poll()
    wait(lambda: window.remote.reply is None)
    assert page.request.get(url + "/api/health").json()["ready"]
    print("PASS Qt seat heartbeat and health endpoint")
    window.unlock()
    window.unlock_box.field.setText(admin)
    window.unlock_box.go.click()
    wait(lambda: window.editor is not None)
    profile = dict(id="testhost1", name="办公电脑", host="office.example.test",
                   username="alice", port=3389, domain="", audio=True, clipboard=False)
    from device_policy import DEFAULTS, SECURITY
    policy = DEFAULTS | {"audio": False, "input": True}
    restrictions = SECURITY | {"printer": True, "clipboard": False, "scrcpy": False}
    window.save(dict(window.data, profiles=[profile], devicePolicy=policy, securityPolicy=restrictions))
    wait(lambda: window.data["revision"] == 2)
    window.lock()
    page.get_by_role("heading", name="办公电脑", exact=True).wait_for()
    print("PASS Qt → Web: revision 2")
    page.get_by_role("button", name="设为默认", exact=True).click()
    page.get_by_text("配置版本 3", exact=True).wait_for()
    wait(lambda: window.data["defaultId"] == profile["id"])
    assert window.data["revision"] == 3 and not window.data["autoConnect"]
    assert window.data["devicePolicy"] == policy
    assert window.data["securityPolicy"] == restrictions
    assert window.home.phone_button.isHidden()
    print("PASS Web → Qt: revision 3, default without autoconnect")
    wait(lambda: any(c.isVisible() and c.default and c.profile == profile
                     for c in window.findChildren(Card)))
    assert window.grab().save(str(out / "desktop.png"))
    page.locator(".notice").wait_for(state="hidden")
    check_theme(page, ".desktop-list", "light")
    assert window.property("light") and window.theme_button.text() == "深色模式"
    assert window.grab().save(str(out / "desktop-light.png"))
    page.screenshot(path=str(out / "web-light.png"))

    for mode in ("light", "dark"):
        page.set_viewport_size(dict(width=360, height=640))
        if mode == "dark":
            to_dark.click()
            window.theme_button.click()
            app.processEvents()
            assert window.grab().save(str(out / "desktop-dark.png"))
            assert not window.property("light") and window.theme_button.text() == "浅色模式"
        check_theme(page, ".desktop-list", mode)
        check_theme(page, ".startup", mode)
        page.screenshot(path=str(out / f"web-{mode}-mobile.png"), full_page=True)
        for action in ("添加桌面", "编辑", "删除"):
            page.get_by_role("button", name=action, exact=True).click()
            check_theme(page, "dialog", mode)
            if action == "添加桌面":
                name = page.locator("#name")
                name.focus()
                name.hover()
                border = "el => getComputedStyle(el).borderTopColor"
                assert name.evaluate(border) == ("rgb(0, 122, 255)" if mode == "light" else "rgb(85, 170, 255)")
                page.get_by_role("button", name="保存桌面", exact=True).click()
                page.locator('#name[aria-invalid="true"]').wait_for()
                name.hover()
                assert name.evaluate(border) == ("rgb(187, 37, 32)" if mode == "light" else "rgb(255, 147, 141)")
            if action == "编辑":
                assert page.input_value("#name") == profile["name"]
                page.locator("dialog .redirect summary").click()
                check_theme(page, "dialog", mode)
                assert page.locator("dialog .targets input").count() == 4
                serial = page.locator("dialog #serial")
                serial.fill("COM3=1a86-5523-" + "a" * 120 + "-0")
                assert serial.evaluate("el => el.scrollWidth <= el.clientWidth")
                page.screenshot(path=str(out / f"edit-{mode}-mobile.png"))
            page.get_by_role("button", name="取消", exact=True).click()
        page.set_viewport_size(dict(width=1440, height=900))
        page.get_by_text("配置版本 3", exact=True).wait_for()
    page.screenshot(path=str(out / "web.png"))
    print("PASS Qt and Web themes, mobile layout, add/edit/delete dialogs")
    check_submissions(page, window, profile)
    page.set_viewport_size(dict(width=360, height=640))
    page.get_by_role("button", name="添加桌面", exact=True).click()
    page.select_option("#protocol", label="Moonlight")
    page.fill("#name", "设计工作站")
    page.fill("#host", "studio.test")
    page.fill("#stream-app", "Design Studio")
    page.select_option("#preset", label="极速响应")
    check_theme(page, "dialog", "dark")
    page.screenshot(path=str(out / "moonlight-form.png"))
    page.get_by_role("button", name="保存桌面").click()
    wait(lambda: window.data["revision"] == 7)
    assert window.data["profiles"][0] == profile
    stream = window.data["profiles"][1]
    assert stream["moonlight"]["fps"] == 120 and stream["moonlight"]["app"] == "Design Studio"
    assert window.grab().save(str(out / "dual.png"))
    page.set_viewport_size(dict(width=1440, height=900))
    print("PASS Web → Qt: mixed RDP and Moonlight desktops")
    window.unlock()
    window.unlock_box.field.setText(admin)
    window.unlock_box.go.click()
    wait(lambda: window.editor is not None)
    window.editor.items.setCurrentRow(1)
    window.editor.stream_button.click()
    panel = window.editor.stream_panel
    panel.apps.setEditText("Desktop")
    panel.save.click()
    window.editor.save_button.click()
    wait(lambda: window.data["revision"] == 8)
    page.get_by_text("配置版本 8", exact=True).wait_for()
    page.get_by_text("Desktop", exact=True).wait_for()
    print("PASS Qt → Web: changed stream app")
    updated = secrets.token_urlsafe(24)
    page.get_by_role("button", name="修改密码").click()
    page.fill('[name="current"]', admin)
    page.fill('[name="next"]', updated)
    page.fill('[name="confirmation"]', updated)
    page.get_by_role("button", name="保存新密码").click()
    page.locator("#secret").wait_for()
    window.poll()
    wait(lambda: window.editor is None)
    page.fill("#secret", admin)
    page.press("#secret", "Enter")
    page.get_by_text("用户名或密码错误", exact=True).wait_for()
    page.fill("#secret", updated)
    page.press("#secret", "Enter")
    page.get_by_text("配置版本 8", exact=True).wait_for()
    with page.expect_response("**/api/logout") as logout:
        page.get_by_role("button", name="退出", exact=True).click()
    assert logout.value.ok
    page.locator("#secret").wait_for()
    page.fill("#secret", updated)
    page.press("#secret", "Enter")
    page.get_by_text("配置版本 8", exact=True).wait_for()
    page.reload()
    page.locator("#secret").wait_for()
    assert not page.input_value("#secret") and not errors, errors
    print("PASS account login, shared password rotation, Qt relock, logout and reload")
    window.close()
    page.close()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run sync tests without -O")
    app = QApplication(["ThinOS-Test"])
    # Windows offscreen Qt can start with an empty font database.
    if sys.platform == "win32" and not QFontDatabase.families():
        for filename in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf"):
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts" / filename))
    layout = QTextLayout("ThinOS12:00办公电脑", font(15))
    layout.beginLayout()
    layout.createLine()
    layout.endLayout()
    runs = layout.glyphRuns()
    assert runs and all(all(r.glyphIndexes()) for r in runs), "Missing Qt screenshot fonts"
    apply_style(app)
    out = Path(sys.argv[2]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp, sync_playwright() as pw:
        state = Path(tmp)
        os.environ["THINOS_PREFS_DIR"] = str(state / "preferences")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        cmd = [Path(sys.argv[1]).resolve(), "-state", state, "-port", str(port),
               "-web", ROOT / "web/dist"]
        subprocess.run(cmd + ["-init"], check=True)
        admin = secrets.token_urlsafe(24)
        subprocess.run(cmd + ["-set-admin"], check=True,
                       input=json.dumps({"username": "admin", "password": admin}).encode())
        daemon = subprocess.Popen(cmd)
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            try:
                assert daemon.poll() is None
                run(state, port, browser, admin)
            finally:
                browser.close()
        finally:
            daemon.terminate()
            daemon.wait(5)
