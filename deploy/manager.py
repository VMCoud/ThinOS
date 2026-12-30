"""Start a standalone TLS fleet center on Windows or Linux."""
import argparse
from getpass import getpass
import json
from pathlib import Path
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--server", type=Path, default=root / ("thinosd.exe" if sys.platform == "win32" else "thinosd"))
    parser.add_argument("--host", required=True, help="public HTTPS authority including non-default port")
    parser.add_argument("--listen", default=":8443")
    parser.add_argument("--cert", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--init-admin", action="store_true")
    args = parser.parse_args()
    web = root / "web/dist"
    for path in (args.state, args.key):
        if path.resolve().is_relative_to(web.resolve()):
            parser.error("状态目录和私钥必须放在 Web 目录外")
    cmd = [args.server.resolve(), "-state", args.state.resolve(), "-web", web]
    if args.init_admin:
        name = input("管理员用户名 [admin] ").strip() or "admin"
        secret = getpass("管理员密码 ")
        if secret != getpass("再次输入 "):
            parser.error("密码不一致")
        subprocess.run(cmd + ["-set-admin"], input=json.dumps(dict(username=name, password=secret)).encode(), check=True)
    return subprocess.call(cmd + ["-fleet", args.host, "-listen", args.listen,
                                  "-cert", args.cert, "-key", args.key])


if __name__ == "__main__":
    sys.exit(main())
