"""Sign releases offline and atomically activate a verified Linux application."""
import ctypes
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.request import build_opener, ProxyHandler

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, PrivateFormat, NoEncryption

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 256 << 20
OFFICIAL = bytes.fromhex("a8b124defa6157095d5c62b01db9f848227725e6f502c239c2a0f73de46220dd")


def signed_version(blob):
    if len(blob) > LIMIT:
        raise ValueError("升级包过大")
    Ed25519PublicKey.from_public_bytes(OFFICIAL).verify(blob[:64], blob[64:])
    with tarfile.open(fileobj=io.BytesIO(blob[64:]), mode="r:gz") as archive:
        entry = archive.next()
        if not entry or entry.name != "ThinOS-linux/VERSION" or not entry.isfile() or entry.size > 65:
            raise ValueError("缺少官方版本")
        version = archive.extractfile(entry).read().decode("ascii").strip()
        if not re.fullmatch("[0-9a-f]{40}", version):
            raise ValueError("无效的官方版本")
        return version



def save_new(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(data)


def generate(directory):
    private = Ed25519PrivateKey.generate()
    save_new(directory / "release.key", private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()))
    save_new(directory / "release.pub", private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))


def sign(key, archive, output):
    private = Ed25519PrivateKey.from_private_bytes(key.read_bytes())
    data = archive.read_bytes()
    if len(data) + 64 > LIMIT:
        raise ValueError("升级包超过 256 MiB")
    save_new(output, private.sign(data) + data)


def extract(blob, public, dest):
    Ed25519PublicKey.from_public_bytes(public).verify(blob[:64], blob[64:])
    required = {"VERSION", "thinosd", "thinos-stream", "desktop/main.py", "web/dist/index.html",
                "deploy/start", "deploy/update.py", "deploy/kiosk.py"}
    size = 0
    dest.mkdir(mode=0o755)
    with tarfile.open(fileobj=io.BytesIO(blob[64:]), mode="r:gz") as archive:
        for index, entry in enumerate(archive):
            name = PurePosixPath(entry.name)
            size += entry.size
            if (not entry.isfile() or len(name.parts) < 2 or name.parts[0] != "ThinOS-linux"
                    or ".." in name.parts or "\\" in entry.name or ":" in entry.name
                    or index >= 4096 or size > 1024**3):
                raise ValueError("升级包目录无效")
            target = dest.joinpath(*name.parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(entry) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output)
            target.chmod(0o755 if entry.mode & 0o111 else 0o644)
            required.discard("/".join(name.parts[1:]))
    if required:
        raise ValueError("缺少运行文件")
    for path in dest.rglob("*"):
        if path.is_dir():
            path.chmod(0o755)
    dest.chmod(0o755)
    version = (dest / "VERSION").read_text().strip()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", version):
        raise ValueError("版本号无效")
    return version


def exchange(left, right):
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(-100, os.fsencode(left), -100, os.fsencode(right), 2):
        raise OSError(ctypes.get_errno(), "无法原子切换版本")


def activate(root, candidate, restart, healthy):
    exchange(root, candidate)
    try:
        restart()
        if healthy():
            return True
    except (OSError, subprocess.SubprocessError):
        pass
    exchange(root, candidate)
    restart()
    return False


def wait_ready(version):
    opener = build_opener(ProxyHandler({}))
    consecutive = 0
    for _ in range(45):
        time.sleep(1)
        try:
            with opener.open("http://127.0.0.1:8765/api/health", timeout=1) as response:
                status = json.load(response)
            good = status.get("ready") and status.get("version") == version
            consecutive = consecutive + 1 if good else 0
            if consecutive >= 3:
                return True
        except (OSError, ValueError):
            consecutive = 0
    return False


def install(root, state, public, restart):
    ready = state / "upgrade.ready"
    result = "升级包验证或安装失败"
    try:
        fd = os.open(ready, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as file:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
                raise ValueError("无效的升级包")
            blob = file.read(LIMIT + 1)
        ready.unlink()
        with tempfile.TemporaryDirectory(dir=root.parent) as work:
            candidate = Path(work) / "candidate"
            version = extract(blob, public.read_bytes(), candidate)
            # Keep both installations accessible even if restart or rollback is interrupted.
            backup = Path(tempfile.mkdtemp(prefix=f".{root.name}-previous-", dir=root.parent))
            saved = candidate.rename(backup / "candidate")
            if activate(root, saved, restart, lambda: wait_ready(version)):
                result = "升级完成"
            else:
                result = "新版启动失败，已恢复原版本"
    finally:
        ready.unlink(missing_ok=True)
        with tempfile.NamedTemporaryFile(dir=state, delete=False) as handle:
            handle.write(result.encode())
            handle.flush()
            if hasattr(os, "fchmod"):
                os.fchmod(handle.fileno(), 0o644)
            os.fsync(handle.fileno())
        os.replace(handle.name, state / "upgrade.result")


def managed(seat, request):
    """Called by the authenticated settings service in a separate systemd unit."""
    import pwd
    import fcntl

    if os.getuid() != 0 or ROOT != Path("/opt/ThinOS-linux"):
        raise PermissionError
    kiosk_mode = seat == "thinos-seat"
    home = Path(pwd.getpwnam(seat).pw_dir)
    lock = os.open("/run/thinos-install.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if subprocess.check_output(["findmnt", "-no", "FSTYPE", "-T", str(ROOT)]).strip() == b"overlay":
        raise RuntimeError("请先进入维护模式")

    def restart():
        units = ["getty@tty1.service"]
        if kiosk_mode:
            units.insert(0, "thinos.service")
        subprocess.run(["systemctl", "restart", *units], check=True, timeout=45)

    switch_official(home, request, restart, Path("/var/lib/thinos-local-update/result"), seat)


def switch_official(home, request, restart, result, seat=None):
    import hashlib
    previous = ROOT.parent / ("." + ROOT.name + "-rollback")
    result.parent.mkdir(mode=0o755, exist_ok=True)
    result.write_text("正在验证更新")
    try:
        if request == "rollback":
            if previous.is_symlink() or previous.stat().st_uid != os.getuid():
                raise PermissionError
            version = (previous / "VERSION").read_text().strip()
            ok = activate(ROOT, previous, restart, lambda: wait_ready(version))
        else:
            if not re.fullmatch("[0-9a-f]{64}", request):
                raise ValueError
            source = home / ".cache/thinos/official.thinos"
            # Read user-controlled paths only with the desktop user's privileges.
            command = ["head", "-c", str(LIMIT + 1), str(source)]
            if seat:
                command = ["runuser", "-u", seat, "--", *command]
            blob = subprocess.check_output(command, timeout=20)
            if hashlib.sha256(blob).hexdigest() != request:
                raise ValueError
            version = signed_version(blob)
            with tempfile.TemporaryDirectory(dir=ROOT.parent) as tmp:
                candidate = Path(tmp) / "candidate"
                if extract(blob, OFFICIAL, candidate) != version:
                    raise ValueError
                # Keep both trees even if a second exchange fails during recovery.
                saved = Path(tempfile.mkdtemp(dir=ROOT.parent, prefix=".thinos-saved-")) / "app"
                candidate.rename(saved)
                ok = activate(ROOT, saved, restart, lambda: wait_ready(version))
                if ok:
                    if previous.exists():
                        exchange(previous, saved)
                    else:
                        saved.rename(previous)
                if saved.exists():
                    shutil.rmtree(saved)
                saved.parent.rmdir()
        result.write_text("已切换到 " + version if ok else "启动检查失败，已回退")
    except Exception:
        result.write_text("操作失败，请查看 thinos-local-update 服务日志")
        raise


def kiosk():
    if os.getuid() != 0 or ROOT != Path("/opt/ThinOS-linux"):
        raise SystemExit("仅支持专用终端安装目录")
    def restart():
        subprocess.run(["systemctl", "restart", "thinos.service", "getty@tty1.service"],
                       check=True, timeout=45)
    install(ROOT, Path("/var/lib/thinos"), Path("/etc/thinos-release.pub"), restart)


def standalone(args):
    if os.getuid() == 0:
        raise SystemExit("请使用普通运行账户")
    state = Path.home() / ".local/share/thinos"
    child = None
    def restart():
        nonlocal child
        if child and child.poll() is None:
            child.terminate()
            child.wait(15)
        child = subprocess.Popen([sys.executable, "-I", ROOT / "deploy/start", *args], cwd=ROOT)
    try:
        request = state / "official.request"
        if request.is_file():
            value = request.read_text("ascii")
            request.unlink()
            switch_official(Path.home(), value, restart, state / "official.result")
        else:
            install(ROOT, state, state / "release.pub", restart)
    except Exception:
        if child and child.poll() is None:
            child.terminate()
            child.wait(15)
        os.execv(sys.executable, [sys.executable, "-I", ROOT / "deploy/start", *args])
    return child.wait()


if __name__ == "__main__":
    action, *args = sys.argv[1:]
    if action == "managed":
        managed(*args)
    elif action == "keygen":
        generate(Path(args[0]))
    elif action == "sign":
        sign(*map(Path, args))
    elif action == "kiosk":
        kiosk()
    elif action == "standalone":
        sys.exit(standalone(args))
    else:
        sys.exit("keygen | sign | kiosk | standalone")
