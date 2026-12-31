"""GitHub release metadata and resumable, signed application downloads."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.github.com/repos/VMCoud/ThinOS/releases/"
CACHE = Path.home() / ".cache/thinos"
LIMIT = 256 << 20


def release(data):
    sha = data["target_commitish"]
    if (not re.fullmatch("[0-9a-f]{40}", sha) or data["tag_name"] != "build-" + sha[:12]
            or data.get("draft") or data.get("prerelease")):
        raise ValueError("版本信息无效")
    assets = [a for a in data["assets"] if a["name"] == "ThinOS-linux.thinos"]
    if len(assets) != 1:
        raise ValueError("此版本缺少官方签名包")
    asset = assets[0]
    if (asset["state"] != "uploaded" or type(asset["size"]) is not int or not 64 < asset["size"] <= LIMIT
            or type(asset["id"]) is not int or asset["id"] <= 0
            or not re.fullmatch("sha256:[0-9a-f]{64}", asset["digest"])):
        raise ValueError("升级包信息不完整")
    return dict(version=sha, size=asset["size"], id=asset["id"], digest=asset["digest"][7:],
                notes=str(data.get("body", ""))[:1200])


def download(item, target, progress=lambda n: None):
    size = item["size"]
    offset = target.stat().st_size if target.exists() else 0
    if offset > size:
        target.unlink()
        offset = 0
    if offset < size:
        request = Request(API + "assets/" + str(item["id"]), headers={
            "Accept": "application/octet-stream", "Range": f"bytes={offset}-"})
        with urlopen(request, timeout=30) as response:
            if response.status == 200:
                offset = 0
            elif response.status != 206 or response.headers.get("Content-Range") != f"bytes {offset}-{size-1}/{size}":
                raise ValueError("服务器返回的续传范围无效")
            with target.open("ab" if offset else "wb") as output:
                while offset < size:
                    chunk = response.read(min(65536, size - offset))
                    if not chunk:
                        raise OSError("下载中断")
                    output.write(chunk)
                    offset += len(chunk)
                    progress(offset * 100 // size)
    with target.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    if digest != item["digest"]:
        target.unlink()
        raise ValueError("SHA-256 校验失败")


def prepare(source):
    sys.path.insert(0, str(ROOT / "deploy"))
    from update import signed_version
    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    item = None
    if source == "online":
        with urlopen(API + "latest", timeout=15) as response:
            item = release(json.loads(response.read(1 << 20)))
        path = CACHE / (item["digest"] + ".part")
        download(item, path, lambda value: print(value, flush=True))
    else:
        path = Path(source)
    if not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError("文件无效或过大")
    with path.open("rb") as package:
        blob = package.read(LIMIT + 1)
    version = signed_version(blob)
    digest = hashlib.sha256(blob).hexdigest()
    if item and (version != item["version"] or digest != item["digest"]):
        raise ValueError("版本不匹配")
    with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as file:
        file.write(blob)
        file.flush()
        os.fsync(file.fileno())
    os.replace(file.name, CACHE / "official.thinos")
    if item:
        path.unlink(missing_ok=True)
    print(json.dumps(dict(version=version, digest=digest)))


def request_local(value):
    state = Path.home() / ".local/share/thinos"
    if not os.access(ROOT.parent, os.W_OK) or not os.getenv("THINOS_STANDALONE"):
        raise PermissionError
    if value == "rollback" and not (ROOT.parent / ("." + ROOT.name + "-rollback/VERSION")).is_file():
        raise ValueError
    with tempfile.NamedTemporaryFile(dir=state, delete=False) as file:
        file.write(value.encode("ascii"))
    try:
        os.link(file.name, state / "official.request")
    finally:
        os.unlink(file.name)


if __name__ == "__main__":
    os.umask(0o077)
    prepare(sys.argv[1])
