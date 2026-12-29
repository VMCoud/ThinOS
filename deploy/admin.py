"""Set or reset the local administrator through the private state directory."""
import argparse
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import warnings


def main():
    parser = argparse.ArgumentParser(description="初始化或重置 ThinOS 管理员，保存后原会话失效")
    parser.add_argument("--state", type=Path, default=Path.home() / ".local/share/thinos")
    parser.add_argument("--username", default="admin")
    args = parser.parse_args()
    os.umask(0o077)
    warnings.simplefilter("error", getpass.GetPassWarning)
    print(f"将设置管理员 {args.username}，状态目录 {args.state.resolve()}")
    secret = getpass.getpass("新密码（至少 8 个字符）：")
    if secret != getpass.getpass("确认新密码："):
        sys.exit("两次输入不一致")
    daemon = Path(__file__).resolve().parents[1] / "thinosd"
    data = json.dumps({"username": args.username, "password": secret}, ensure_ascii=False)
    result = subprocess.run([daemon, "-state", args.state, "-set-admin"], input=data.encode())
    if result.returncode:
        sys.exit("账号设置失败，请检查状态目录和密码要求")
    print("设置成功，请使用新凭据登录 Web 或解锁本机管理界面。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, EOFError, getpass.GetPassWarning):
        sys.exit("请在本机交互终端运行，并检查 thinosd 和目录权限。")
