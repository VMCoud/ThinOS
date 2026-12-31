"""Remaster the Debian 13.8 netinst ISO with an interactive ThinOS install entry."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

BASE_SHA256 = "3770c7a54890f7574a68a8b402e553806a81d6bccfb379554caad3a9a857931e"
ARCHIVE = "ThinOS-linux-amd64.tar.gz"
ISO = "ThinOS-13.8-amd64-netinst.iso"
PRESEED = """# Disk selection, partitioning, user accounts and confirmation stay interactive.
tasksel tasksel/first multiselect standard
d-i pkgsel/include string android-udev-rules python3 python3-cryptography iproute2 iputils-ping ca-certificates python3-pyside6.qtwidgets python3-pyside6.qtnetwork freerdp3-x11 xinit xserver-xorg-core xserver-xorg-input-libinput x11-xserver-utils x11-utils xauth openbox fonts-noto-cjk pulseaudio-utils pipewire-audio libspa-0.2-bluetooth bluez xinput x11-xkb-utils numlockx udisks2 cups cups-client ffmpeg pciutils vainfo sound-theme-freedesktop network-manager polkitd avahi-daemon avahi-utils libsdl2-2.0-0 libsdl3-0 libusb-1.0-0 libavformat61 libswresample5 libavcodec61 libavutil59 libswscale8 libopus0 libssl3t64 libcurl4t64 libtinyxml2-11 libgl1-mesa-dri mesa-va-drivers libva2 libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 libpulse0 overlayroot plymouth plymouth-label libpam-systemd dbus-user-session
d-i preseed/late_command string cp /cdrom/thinos.tgz /target/tmp/thinos.tgz && in-target mkdir -p /opt && in-target tar --no-same-owner -xzf /tmp/thinos.tgz -C /opt && in-target /usr/bin/python3 -I /opt/ThinOS-linux/deploy/kiosk.py enable && in-target /bin/sh /opt/ThinOS-linux/deploy/boot.sh && in-target rm /tmp/thinos.tgz
"""
PACKAGES = PRESEED.split("pkgsel/include string ")[1].splitlines()[0]
OFFLINE = """d-i netcfg/enable boolean false
d-i apt-setup/use_mirror boolean false
d-i apt-setup/services-select multiselect
d-i pkgsel/run_tasksel boolean false
d-i pkgsel/upgrade select none
d-i preseed/late_command string cp -r /cdrom/thinos-debs /target/tmp/thinos-debs && in-target /bin/sh /tmp/thinos-debs/install.sh && in-target rm -rf /tmp/thinos-debs && """ + PRESEED.split("late_command string ")[1]
BIOS = """label thinos
    menu label ^ThinOS kiosk install (network required)
    kernel /install.amd/vmlinuz
    append vga=788 initrd=/install.amd/gtk/initrd.gz locale=zh_CN.UTF-8 keymap=us file=/cdrom/thinos.cfg --- quiet
"""
UEFI = """menuentry 'ThinOS kiosk install (network required)' {
    linux /install.amd/vmlinuz vga=788 locale=zh_CN.UTF-8 keymap=us file=/cdrom/thinos.cfg --- quiet
    initrd /install.amd/gtk/initrd.gz
}
"""


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def offline_repo(directory):
    directory.mkdir()
    status = directory.parent / "empty-status"
    status.touch()
    subprocess.run(["apt-get", "-y", "--download-only", "--no-install-recommends",
                    "-o", "Dir::State::status=" + str(status),
                    "-o", "Dir::Cache::archives=" + str(directory),
                    "install", *PACKAGES.split()], check=True)
    with (directory / "Packages").open("wb") as index:
        subprocess.run(["dpkg-scanpackages", ".", "/dev/null"], cwd=directory,
                       stdout=index, check=True)
    (directory / "install.sh").write_text("""#!/bin/sh
set -eu
cd /tmp/thinos-debs
echo 'deb [trusted=yes] file:/tmp/thinos-debs ./' > local.list
mkdir -p lists/partial
local_apt() {
    apt-get -o Dir::Etc::sourcelist=/tmp/thinos-debs/local.list -o Dir::Etc::sourceparts=- -o Dir::State::lists=/tmp/thinos-debs/lists "$@"
}
export DEBIAN_FRONTEND=noninteractive
local_apt update
local_apt -y --no-install-recommends install """ + PACKAGES + "\n", encoding="ascii")


def customize(work, archive, offline=False):
    bios_menu, uefi_menu = BIOS, UEFI
    if offline:
        bios_menu, uefi_menu = [menu.replace("network required", "offline") for menu in (BIOS, UEFI)]

    # xorriso preserves the read-only flag from the original installation media.
    for name in ("grub.cfg", "txt.cfg", "md5sum.txt"):
        (work / name).chmod(0o644)
    grub = work / "grub.cfg"
    menu = grub.read_text(encoding="utf-8")
    position = menu.index("menuentry ")
    grub.write_text(menu[:position] + uefi_menu + menu[position:], encoding="utf-8", newline="\n")
    bios = work / "txt.cfg"
    bios.write_text(bios_menu + bios.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    (work / "thinos.cfg").write_text(OFFLINE if offline else PRESEED, encoding="ascii", newline="\n")
    shutil.copyfile(archive, work / "thinos.tgz")
    files = {"boot/grub/grub.cfg": grub, "isolinux/txt.cfg": bios,
             "thinos.cfg": work / "thinos.cfg", "thinos.tgz": work / "thinos.tgz"}
    if offline:
        repo = work / "thinos-debs"
        offline_repo(repo)
        for path in repo.iterdir():
            if path.suffix == ".deb" or path.name in ("Packages", "install.sh"):
                files["thinos-debs/" + path.name] = path
    manifest = work / "md5sum.txt"
    lines = [line for line in manifest.read_text(encoding="utf-8").splitlines()
             if line[34:].removeprefix("./") not in files]
    lines.extend(f"{digest(path, 'md5')}  ./{name}" for name, path in files.items())
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    files["md5sum.txt"] = manifest
    return files


def build(base, out, tool, offline=False):
    archive = out / ARCHIVE
    target = out / (ISO.replace("netinst", "offline") if offline else ISO)
    checksum = out / (target.name + ".sha256")
    if target.exists() or checksum.exists():
        raise FileExistsError("use a fresh image output directory")
    if digest(base) != BASE_SHA256:
        raise ValueError("expected Debian 13.8.0 amd64 netinst ISO")
    if (out / "SHA256SUMS").read_text().strip() != f"{digest(archive)}  {ARCHIVE}":
        raise ValueError("release checksum mismatch")

    def run(*args):
        result = subprocess.run([tool, "-abort_on", "FAILURE", "-return_with", "FAILURE", "32", *args],
                                cwd=out, check=True, capture_output=True, text=True, errors="replace")
        return result.stdout + result.stderr

    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp).relative_to(out)
        source = Path(os.path.relpath(base, out)).as_posix()
        extract = []
        for name in ("boot/grub/grub.cfg", "isolinux/txt.cfg", "md5sum.txt"):
            extract.extend(["-extract", "/" + name, (work / Path(name).name).as_posix()])
        run("-indev", source, "-osirrox", "on", *extract)
        files = customize(out / work, archive, offline)
        mapping = []
        verify = []
        for name, path in files.items():
            mapping.extend(["-map", path.relative_to(out).as_posix(), "/" + name])
            verify.extend(["-extract", "/" + name, (work / ("check-" + path.name)).as_posix()])
        image = (work / ISO).as_posix()
        run("-indev", source, "-outdev", image, *mapping, "-boot_image", "any", "replay")
        report = run("-indev", image, "-report_el_torito", "plain",
                     "-report_system_area", "plain", "-osirrox", "on", *verify)
        for marker in ("BIOS", "UEFI", "isohybrid", "GPT"):
            if marker not in report:
                raise RuntimeError("missing boot record: " + marker)
        for path in files.values():
            if digest(path) != digest(out / work / ("check-" + path.name)):
                raise RuntimeError("readback mismatch: " + path.name)
        with checksum.open("x", encoding="ascii", newline="\n") as fp:
            fp.write(f"{digest(out / image)}  {target.name}\n")
        try:
            os.link(out / image, target)
        except OSError:
            checksum.unlink()
            raise
        print("BIOS/UEFI, hybrid MBR/GPT and payload verified:", target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("debian", type=Path)
    parser.add_argument("release", type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--xorriso", default="xorriso")
    args = parser.parse_args()
    try:
        build(args.debian.resolve(), args.release.resolve(), str(Path(shutil.which(args.xorriso) or args.xorriso).resolve()), args.offline)
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.stderr) from exc
