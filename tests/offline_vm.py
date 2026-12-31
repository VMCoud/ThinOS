"""Boot the offline installer with VM-only answers and a fresh, isolated disk."""
import gzip
import json
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageChops, ImageStat

EVIDENCE = Path("evidence").resolve()
ANSWERS = """d-i debian-installer/locale string zh_CN.UTF-8
d-i keyboard-configuration/xkb-keymap select us
d-i netcfg/get_hostname string thinos
d-i netcfg/get_domain string local
d-i clock-setup/utc boolean true
d-i clock-setup/ntp boolean false
d-i time/zone string Asia/Shanghai
d-i passwd/root-login boolean false
d-i passwd/user-fullname string Tester
d-i passwd/username string tester
d-i passwd/user-password-crypted password HASH
d-i partman-auto/disk string /dev/vda
d-i partman-auto/method string regular
d-i partman-auto/choose_recipe select atomic
d-i partman-partitioning/confirm_write_new_label boolean true
d-i partman/choose_partition select finish
d-i partman/confirm boolean true
d-i partman/confirm_nooverwrite boolean true
d-i grub-installer/only_debian boolean true
d-i grub-installer/bootdev string /dev/vda
d-i finish-install/reboot_in_progress note
"""


def installer(iso, work):
    subprocess.run(["xorriso", "-osirrox", "on", "-indev", iso,
                    "-extract", "/install.amd/vmlinuz", "kernel",
                    "-extract", "/install.amd/gtk/initrd.gz", "initrd",
                    "-extract", "/thinos.cfg", "thinos.cfg"], cwd=work, check=True)
    password = subprocess.check_output(["openssl", "passwd", "-6", "-stdin"],
                                       input=secrets.token_hex(24), text=True).strip()
    (work / "preseed.cfg").write_text(ANSWERS.replace("HASH", password))
    data = subprocess.check_output(["cpio", "-o", "-H", "newc"], cwd=work, input=b"preseed.cfg\n")
    initrd = work / "initrd"
    initrd.chmod(0o600)
    with initrd.open("ab") as stream:
        stream.write(gzip.compress(data))
    return ["-cdrom", iso, "-kernel", "kernel", "-initrd", "initrd",
            "-append", "priority=critical locale=zh_CN.UTF-8 keymap=us file=/cdrom/thinos.cfg --- quiet"]


def qmp(stream, command, **args):
    stream.write(json.dumps(dict(execute=command, arguments=args)).encode() + b"\n")
    while True:
        reply = json.loads(stream.readline())
        if "error" in reply:
            raise RuntimeError(reply)
        if "return" in reply:
            return reply["return"]


def logo_visible(frame, x, y, scale):
    # Both Plymouth and the X11 handover draw the same logo on black.
    width, height = int(144 * scale), int(132 * scale)
    left, top = x - width // 2, y - height // 2
    area = (left, top, left + width, top + height)
    path = Path(__file__).resolve().parents[1] / "deploy/plymouth/logo.png"
    with Image.open(path) as source:
        logo = source.convert("RGBA").resize((width, height))
    expected = Image.new("RGB", (width, height))
    expected.paste(logo, mask=logo.getchannel("A"))
    difference = ImageChops.difference(frame.crop(area), expected)
    return max(ImageStat.Stat(difference).mean) < 25


def desktop_visible(frame):
    # Match the blue mark and dark wordmark in the default light Qt header.
    mark = frame.crop((22, 6, 53, 40))
    word = frame.crop((57, 6, 142, 40))
    blue = sum(b - r > 80 and b > g for r, g, b in mark.getdata())
    dark = sum(max(rgb) < 90 for rgb in word.getdata())
    if blue < 120 or not 100 < dark < 1000:
        return False
    colors = list(frame.resize((80, 60)).getdata())
    return sum(max(rgb) - min(rgb) > 24 for rgb in colors) > 1500


def boot(work, options):
    installing = bool(options)
    monitor = work / "qmp"
    monitor.unlink(missing_ok=True)
    cmd = ["qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-smp", "2",
           "-m", "3072", "-nic", "none", "-vga", "std", "-display", "none",
           "-drive", "file=disk,format=raw,if=virtio", "-no-reboot",
           "-serial", "none", "-qmp", "unix:qmp,server=on,wait=off", *options]
    proc = subprocess.Popen(cmd, cwd=work)
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(10)
            deadline = time.monotonic() + 10
            while True:
                try:
                    client.connect(str(monitor))
                    break
                except (FileNotFoundError, ConnectionRefusedError):
                    if proc.poll() is not None or time.monotonic() >= deadline:
                        raise
                    time.sleep(.1)
            stream = client.makefile("rwb", buffering=0)
            qmp(stream, "qmp_capabilities")
            start = time.monotonic()
            last = -10
            bars = []
            desktop = 0
            last_frame = None
            changed = 0
            while time.monotonic() - start < (660 if installing else 100):
                elapsed = int(time.monotonic() - start)
                if proc.poll() is not None:
                    if installing and proc.returncode == 0:
                        print("Installer rebooted after", elapsed)
                        return
                    raise RuntimeError("Unexpected VM exit")
                if elapsed >= last + 10:
                    last = elapsed
                    print("Installing" if installing else "Booting", elapsed)
                try:
                    qmp(stream, "screendump", filename="frame.ppm")
                except (OSError, ValueError):
                    if installing and proc.wait(5) == 0:
                        return
                    raise
                with Image.open(work / "frame.ppm") as frame:
                    if installing:
                        preview = frame.resize((160, 120)).tobytes()
                        if preview != last_frame:
                            changed = elapsed
                            last_frame = preview
                        frame.save(EVIDENCE / "installer.png")
                        if elapsed > 15 and not (EVIDENCE / "installing.png").exists():
                            frame.save(EVIDENCE / "installing.png")
                        if elapsed - changed > 120:
                            raise TimeoutError("Installer screen stalled")
                        time.sleep(3)
                        continue
                    w, h = frame.size
                    x, y = w // 2, h // 2
                    scale = 2 if h >= 1600 else .75 if h < 720 else 1
                    row = y + int(116 * scale)
                    length = sum(min(frame.getpixel((i, row))) > 200
                                 for i in range(x - int(104 * scale), x + int(104 * scale)))
                    if length and max(frame.getpixel((8, 8))) < 20:
                        if (not bars or length > bars[-1]) and logo_visible(frame, x, y, scale):
                            frame.save(EVIDENCE / f"progress-{length}.png")
                            bars.append(length)
                    if desktop_visible(frame):
                        desktop += 1
                        frame.save(EVIDENCE / "desktop.png")
                        if desktop >= 10:
                            print("Desktop visible", elapsed, "progress widths", sorted(bars))
                            if len(bars) < 2 or max(bars) - min(bars) < 5:
                                raise RuntimeError("No animated ThinOS progress bar")
                            return
                    else:
                        desktop = 0
                    if elapsed % 5 == 0:
                        frame.save(EVIDENCE / f"boot-{elapsed}.png")
                time.sleep(.15)
            raise TimeoutError("VM did not reach the expected screen")
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(10)


if __name__ == "__main__":
    EVIDENCE.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        with (work / "disk").open("xb") as disk:
            disk.truncate(16 << 30)
        boot(work, installer(Path(sys.argv[1]).resolve(), work))
        boot(work, [])
