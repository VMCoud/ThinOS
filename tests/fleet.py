"""A disposable TLS center, two real agents and a headless browser."""
import datetime
import tarfile
import io
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import ipaddress
import json
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from contextlib import ExitStack
from urllib.request import Request, urlopen

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import hashes
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def certificate(root):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True).sign(key, hashes.SHA256()))
    (root / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (root / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                   serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def wait(check, seconds=35):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            value = check()
            if value:
                return value
        except (ConnectionError, TimeoutError):
            pass
        time.sleep(.4)
    raise AssertionError("等待终端超时")


def run(root, exe, stack, operations=None):
    certificate(root)
    tls = ssl.create_default_context(cafile=str(root / "cert.pem"))
    credentials = dict(username="admin", password=secrets.token_urlsafe(24))

    def api(base, path, token="", body=None):
        req = Request(base + "/api/" + path, data=json.dumps(body).encode() if body is not None else None,
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        with urlopen(req, context=tls, timeout=6) as res:
            return json.load(res)

    def launch(name):
        directory = root / name
        directory.mkdir(mode=0o700)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        address = "127.0.0.1:" + port
        cmd = [exe, "-state", directory, "-port", port, "-web", ROOT / "web/dist"]
        subprocess.run(cmd + ["-set-admin"], input=json.dumps(credentials).encode(), check=True)
        url = "http://" + address
        if name == "center":
            cmd.extend(["-fleet", address, "-listen", address, "-cert", root / "cert.pem", "-key", root / "key.pem"])
            url = "https://" + address
        else:
            (directory / "manager-ca.pem").write_bytes((root / "cert.pem").read_bytes())
        daemon = subprocess.Popen(cmd)
        stack.callback(daemon.wait, 8)
        stack.callback(daemon.terminate)
        wait(lambda: daemon.poll() is None and socket_ready(port))
        return url, api(url, "login", body=credentials)["session"]

    def socket_ready(port):
        with socket.create_connection(("127.0.0.1", int(port)), timeout=.3):
            return True

    base, session = launch("center")
    signing_key = Ed25519PrivateKey.generate()
    public = signing_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    (root / "center/release.pub").write_bytes(public)

    def fleet(body=None):
        return api(base, "fleet", session, body)

    seats = []
    for name in ("one", "two"):
        url, admin = launch(name)
        (root / name / "release.pub").write_bytes(public)
        code = fleet({"action": "invite"})["code"]
        api(url, "bind", admin, dict(URL=base, Name=name, Code=code))
        viewer = (root / name / "viewer.token").read_text().strip()
        seats.append((url, viewer, (root / name / "seat.token").read_text().strip()))
    wait(lambda: len(fleet()["devices"]) == 2)
    pw = stack.enter_context(sync_playwright())
    browser = pw.chromium.launch(channel="chrome", headless=True)
    stack.callback(browser.close)
    page = browser.new_page(ignore_https_errors=True)
    page.set_default_timeout(9000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("dialog", lambda box: box.accept())
    page.goto(base)
    page.fill("#secret", credentials["password"])
    page.press("#secret", "Enter")
    page.locator("nav").wait_for()
    page.set_viewport_size(dict(width=360, height=640))
    nav = page.locator("nav button")
    for mode in ("light", "dark"):
        assert page.locator("html").evaluate("el => getComputedStyle(el).colorScheme") == mode
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert nav.evaluate_all("buttons => buttons.every(b => b.scrollWidth <= b.clientWidth)")
        nav.last.click()
        assert nav.last.get_attribute("aria-current") == "page"
        assert nav.last.evaluate("""el => {
            const rect = el.getBoundingClientRect()
            return rect.left >= 0 && rect.right <= innerWidth && el.scrollWidth <= el.clientWidth
        }""")
        nav.first.click()
        page.locator(".heading .theme-toggle").click()
    page.set_viewport_size(dict(width=1280, height=720))
    page.get_by_role("button", name="管理终端", exact=True).click()
    for count in (2,1):
        page.get_by_role("button", name="批准", exact=True).first.click()
        page.wait_for_function("n => [...document.querySelectorAll('button')].filter(b=>b.innerText==='批准').length<n", arg=count)
    wait(lambda: all(d["config"] for d in fleet()["devices"]))
    page.get_by_role("button", name="刷新", exact=True).click()
    page.locator("tbody").get_by_text("等待桌面", exact=True).first.wait_for()
    page.get_by_role("button", name="选中筛选结果").click()
    page.get_by_role("button", name="安全策略", exact=True).click()
    page.get_by_role("switch", name="重定向打印机", exact=True).check()
    page.get_by_role("button", name="下发至 2 台").click()
    wait(lambda: len(fleet()["jobs"])==2)
    wait(lambda: all(j["state"]=="done" for j in fleet()["jobs"]))
    for url, viewer, _ in seats:
        config = api(url, "config", viewer)
        assert config["revision"] == 2 and config["securityPolicy"]["printer"]
    ids = [d["id"] for d in fleet()["devices"]]
    fleet(dict(action="queue", kind="diagnose", ids=ids))
    for url, _, seat in seats:
        job = wait(lambda: api(url, "seat", seat, {})["job"])
        assert job["Kind"]=="diagnose"
        assert api(url, "seat", seat, {"Result": dict(ID=job["ID"], State="done", Detail="fixture")})["job"] is None
    wait(lambda: all(j["state"]=="done" for j in fleet()["jobs"]))
    for name in ("配置模板","任务队列","系统升级","远程诊断","操作日志","系统设置"):
        page.locator("nav").get_by_role("button", name=name, exact=True).click()
        page.get_by_role("heading", name=name, exact=True).first.wait_for()
    assert not errors, errors
    assert len(fleet()["history"])==2
    if operations:
        operations(page, api, base, session, seats, ids, tls)
        assert not errors, errors
    # Download only to a disposable agent state. No installer or power operations run.
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        header = tarfile.TarInfo("ThinOS-linux/VERSION")
        header.size = 2
        archive.addfile(header, io.BytesIO(b"v2"))
    data = buf.getvalue()
    blob = signing_key.sign(data) + data
    req = Request(base + "/api/fleet/upload", data=blob, headers={"Authorization": "Bearer " + session})
    with urlopen(req, context=tls, timeout=6) as res:
        assert json.load(res)["version"] == "v2"
    fleet(dict(action="queue", kind="upgrade", ids=[ids[0]], release=fleet()["releases"][0]["id"]))
    ready = root / "one/upgrade.ready"
    wait(ready.is_file)
    assert ready.read_bytes() == blob
    print("PASS signed update upload, authenticated download and staging")
    print("PASS TLS, approval, two-agent policies, diagnostics, history and Web navigation")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        run(Path(tmp), Path(sys.argv[1]).resolve(), stack)
