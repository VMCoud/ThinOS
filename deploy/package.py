"""Build the single-entry Vue + Qt release. Publish only a verified archive."""
import hashlib
import io
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import sys
import tarfile
import tempfile


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = set()
        self.entry = False

    def handle_starttag(self, tag, attrs):
        if tag not in ("script", "link"):
            return
        ref = dict(attrs).get("src" if tag == "script" else "href", "")
        if not re.fullmatch(r"/(?:favicon\.svg|assets/[\w-]+\.(?:js|css|svg|png|woff2))", ref):
            raise ValueError("unexpected asset: " + ref)
        self.refs.add("web/dist" + ref)
        if tag == "script" and ref.endswith(".js"):
            self.entry = True


MOONLIGHT = {
    "MoonlightSrc.tar.gz": "217afac54e4f8734f3d97b32cb8c8b46b677e87f25b77c945343dd06f359e189",
}


def norm(info):
    info.mode = 0o755 if info.name.endswith(("/thinosd", "/start", "/kiosk.py", ".sh", "/thinos-stream")) else 0o644
    info.uid = info.gid = info.mtime = 0
    info.uname = info.gname = ""
    return info


def package(root, out):
    out.mkdir(exist_ok=True, parents=True)
    target = out / "ThinOS-linux-amd64.tar.gz"
    sums = out / "SHA256SUMS"
    if os.path.lexists(target) or os.path.lexists(sums):
        raise FileExistsError("use a fresh output directory")
    assets = Assets()
    assets.feed((root / "web/dist/index.html").read_text(encoding="utf-8"))
    assets.close()
    if not assets.entry or not any(s.endswith(".css") for s in assets.refs):
        raise ValueError("missing Vue entry or stylesheet")
    modules = ("remote_devices telemetry diagnostics remote_control peripherals usb printer camera hardware monitor security redirection "
               "quick_panel network audio display bluetooth input_devices power device_policy "
               "main config_api device settings editor home rdp_performance session session_toolbar "
               "visual moonlight moonlight_pair moonlight_settings moonlight_host moonlight_discovery moonlight_library").split()
    names = ["deploy/manager.py", "deploy/update.py", "deploy/device-policy.py", "README.md", "deploy/start", "deploy/preview.sh", "deploy/smoke.py", "deploy/kiosk.py", "deploy/admin.py",
             "deploy/ROLLBACK.sh", "web/dist/index.html", *sorted(assets.refs)]
    names.extend("desktop/" + module + ".py" for module in modules)
    names.extend(["deploy/build-stream.sh", "stream/CMakeLists.txt", "stream/tests.cpp", "stream/main.cpp"])
    for module in ("session", "host", "video", "renderer", "input", "audio", "stats"):
        names.extend([f"stream/{module}.cpp", f"stream/{module}.h"])
    files = {name: root / name for name in names}
    for program in ("thinosd", "thinos-stream"):
        files[program] = out / program
    files.update({name: out / name for name in MOONLIGHT})
    with tempfile.TemporaryDirectory(dir=out) as work:
        archive = Path(work) / target.name
        with tarfile.open(archive, "x:gz") as tar:
            version = os.environ.get("THINOS_VERSION", "0.1-dev")
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", version):
                raise ValueError("invalid release version")
            data = (version + "\n").encode()
            entry = tarfile.TarInfo("ThinOS-linux/VERSION")
            entry.size = len(data)
            tar.addfile(norm(entry), io.BytesIO(data))
            for name, path in files.items():
                if path.resolve() != path or not path.is_file() or not path.stat().st_size:
                    raise ValueError("missing, empty or linked file: " + name)
                tar.add(path, "ThinOS-linux/" + name, recursive=False, filter=norm)
        with tarfile.open(archive) as tar:
            for item in tar:
                if not item.isfile():
                    raise ValueError(item.name)
                data = tar.extractfile(item).read()
                name = item.name.removeprefix("ThinOS-linux/")
                if name in MOONLIGHT and hashlib.sha256(data).hexdigest() != MOONLIGHT[name]:
                    raise ValueError("Moonlight Qt 6.2.0 checksum mismatch: " + name)
                if name in ("thinosd", "thinos-stream"):
                    if (len(data) < 64 or data[:6] != b"\x7fELF\x02\x01"
                            or int.from_bytes(data[18:20], "little") != 62):
                        raise ValueError("expected ELF64 little-endian amd64")
                if item.name.endswith((".py", "/start", ".sh")):
                    if b"\r" in data:
                        raise ValueError("convert to LF: " + item.name)
                    if not item.name.endswith(".sh"):
                        compile(data, item.name, "exec")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        checksum = Path(work) / sums.name
        checksum.write_text(digest + "  " + target.name + "\n", encoding="ascii", newline="\n")
        # Same-volume links publish complete files and never replace an existing release.
        os.link(archive, target)
        try:
            os.link(checksum, sums)
        except OSError:
            target.unlink()
            raise
    print(digest, target)


if __name__ == "__main__":
    package(Path(__file__).resolve().parents[1], Path(sys.argv[1]).resolve())
