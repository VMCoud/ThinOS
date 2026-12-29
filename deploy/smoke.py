"""Debian runtime smoke test in disposable HOME; no remote desktop traffic."""
from pathlib import Path
import argparse
import json
import re
import secrets
import runpy
import sys
import os
import subprocess
import tempfile
import time
from http.client import HTTPConnection

script = Path(__file__).resolve()
root = script.parents[1]
listening = runpy.run_path(str(root / "deploy/start"))["listening"]
os.chdir(root)
os.umask(0o077)


def api(token, config=None, login=False):
    client = HTTPConnection("127.0.0.1", 8765, timeout=3)
    try:
        client.request("POST" if login else "PUT" if config else "GET",
                       "/api/login" if login else "/api/config",
                       json.dumps(config) if config else None,
                       {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        response = client.getresponse()
        return response.status, json.loads(response.read())
    finally:
        client.close()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def has_window(pid):
    def prop(*args):
        return subprocess.check_output(["xprop", *args], text=True, timeout=2)
    for wid in re.findall(r"0x[0-9a-fA-F]+", prop("-root", "_NET_CLIENT_LIST")):
        if prop("-id", wid, "_NET_WM_PID").strip().endswith("= " + pid):
            return True
    return False


def check(home, graphical, expected=None):
    state = home / ".local/share/thinos"
    cmd = ["deploy/start", "--openbox" if graphical else "--server-only"]
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
               XDG_DATA_HOME=str(home / ".local/share"), XDG_CACHE_HOME=str(home / ".cache"))
    proc = subprocess.Popen(cmd, env=env)
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            time.sleep(.1)
            require(proc.poll() is None, "launcher exited during startup")
            children = Path(f"/proc/{proc.pid}/task/{proc.pid}/children").read_text().split()
            if len(children) != (3 if graphical else 1) or not listening(children[0]):
                continue
            if graphical and not has_window(children[-1]):
                continue
            viewer = (state / "viewer.token").read_text().strip()
            try:
                code, data = api(viewer)
            except (ConnectionError, TimeoutError):
                continue
            require(code == 200, f"viewer GET: HTTP {code}")
            break
        else:
            raise TimeoutError("waiting for authenticated GET or managed Qt window")
        require(not (state / "admin.token").exists(), "legacy admin token created")
        for name in ("viewer.token", "config.db"):
            require(not (state / name).stat().st_mode & 0o077, "non-private " + name)
        if expected is not None:
            require(data == expected, "configuration changed after restart")
            print("PASS config survives process restart")
            if graphical:
                print("PASS Qt window managed by Openbox on Xvfb")
            return
        credentials = {"username": "admin", "password": secrets.token_urlsafe(24)}
        subprocess.run(["./thinosd", "-state", state, "-set-admin"],
                       input=json.dumps(credentials).encode(), check=True)
        code, response = api("", credentials, login=True)
        require(code == 200, "admin login failed")
        admin = response["session"]
        require(data["revision"] == 1, "unexpected initial revision")
        require(api(viewer, data)[0] == 403, "viewer PUT not rejected")
        code, updated = api(admin, dict(data, delay=15))
        require(code == 200 and updated == dict(data, revision=2, delay=15), "admin PUT failed")
        require(api(admin, data)[0] == 409, "stale PUT not rejected")
        print("PASS permissions, write, stale revision")
        return updated
    finally:
        proc.terminate()
        proc.wait(12)


def smoke(gui):
    require(os.access(root / "thinos-stream", os.X_OK), "missing executable Moonlight client")
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        if gui:
            env = dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=str(home / ".config"),
                       XDG_CACHE_HOME=str(home / ".cache"), XDG_DATA_HOME=str(home / ".local/share"))
            proc = subprocess.run(["./thinos-stream", "--version"], env=env, capture_output=True, timeout=20)
            require(proc.returncode == 0 and b"ThinOS Stream 1" in proc.stdout + proc.stderr, "Moonlight runtime check failed")
            print("PASS ThinOS Stream launch and version")
        saved = check(home, False)
        check(home, gui, saved)
        if not gui:
            print("SKIP Qt (use --gui)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--gui", action="store_true", help="test inside a new Xvfb")
    if parser.parse_args().gui:
        os.execvp("xvfb-run", ["xvfb-run", "-a", "-s", "-screen 0 1920x1080x24",
                  sys.executable, "-I", "-c",
                  "import runpy,sys; runpy.run_path(sys.argv[1])['smoke'](True)", str(script)])
    smoke(False)
