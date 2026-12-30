"""TLS fleet integration with isolated simulated seat hardware."""
from contextlib import ExitStack
import json
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fleet import run, wait


def check(page, api, base, admin, seats, ids, tls):
    def fleet(body=None, token=admin):
        return api(base, "fleet", token, body)

    def rejected(call, status=403):
        try:
            call()
        except HTTPError as error:
            assert error.code == status, error.code
            return
        raise AssertionError("unexpected access")

    def visit(name):
        page.locator("nav").get_by_role("button", name=name, exact=True).click()
        page.get_by_role("heading", name=name, exact=True).first.wait_for()

    fleet(dict(action="group", ids=ids[:1], name="lab"))
    for role in ("group", "ops", "reader"):
        password = secrets.token_urlsafe(24)
        fleet(dict(action="user", name=role, role=role, team="lab", password=password))
        token = api(base, "login", body=dict(username=role, password=password))["session"]
        data = fleet(token=token)
        assert data["me"]["Role"] == role and not data["users"] and not data["audit"]
        rejected(lambda: fleet(dict(action="deleteUser", name="ops"), token))
        rejected(lambda: api(base, "fleet/backup", token, {}))
        if role == "group":
            assert [d["id"] for d in data["devices"]] == ids[:1]
            rejected(lambda: fleet(dict(action="queue", kind="mute", ids=ids), token))
            rejected(lambda: api(base, "fleet/metrics?id="+ids[1], token))
        if role == "reader":
            rejected(lambda: fleet(dict(action="queue", kind="refresh", ids=ids), token))
        api(base, "password", token, dict(password=password, newPassword=secrets.token_urlsafe(24)))
        rejected(lambda: fleet(token=token), 401)
    for name in ("实时监控", "告警中心", "自动化计划", "用户与权限", "备份与恢复", "操作日志"):
        visit(name)
    for path, prefix, body in (("export", b"\xef\xbb\xbf", None), ("export?kind=audit", b"\xef\xbb\xbf", None),
                               ("backup", b"SQLite format 3", b"")):
        request = Request(base + "/api/fleet/" + path, data=body, headers={"Authorization": "Bearer " + admin})
        with urlopen(request, context=tls, timeout=10) as response:
            assert response.read().startswith(prefix)
    print("PASS roles, isolation, password rotation, CSV and SQLite")
    url, _, seat = seats[0]

    def poll(result=None):
        info = {"CPU": "50%", "温度": "89", "会话": "RDP"}
        return api(url, "seat", seat, dict(Info=info, Result=result))

    visit("终端管理")
    page.get_by_role("button", name="详情", exact=True).first.click()
    page.get_by_role("button", name="读取设备与扫描热点").click()
    job = wait(lambda: poll()["job"])
    assert job["Kind"] == "inventory"
    devices = dict(usb=[], storage=[], printer=[], bluetooth=[], wifi=[], modes=[], sink=[], source=[],
                   interfaces=[["eth0"], []])
    poll(dict(ID=job["ID"], State="done", Detail=json.dumps(devices)))
    page.get_by_role("button", name="试用网络").wait_for(timeout=22000)
    for name in ("声音", "显示", "外设", "网络"):
        page.get_by_role("button", name=name, exact=True).click()
    page.get_by_role("button", name="试用网络").click()
    job = wait(lambda: poll()["job"])
    assert job["Kind"] == "ipv4" and job["Params"]["target"] == "eth0"
    poll(dict(ID=job["ID"], State="running", Detail="试用至 " + str(int(time.time()) + 45)))
    page.get_by_role("button", name="确认保留").click(timeout=20000)
    wait(lambda: poll()["confirm"] == job["ID"])
    poll(dict(ID=job["ID"], State="done", Detail="fixture"))
    wait(lambda: fleet()["jobs"][0]["state"] == "done")
    assert api(base, "fleet/metrics?id=" + ids[0], admin)[0]["sample"]["CPU"] == 50
    assert any(a["kind"] == "温度" for a in fleet()["alerts"])
    print("PASS inventory, simulated network trial, confirmation, metrics and alerts")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        run(Path(tmp), Path(sys.argv[1]).resolve(), stack, check)
