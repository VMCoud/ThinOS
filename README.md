# ThinOS Linux · 0.1 试用版

Debian 13 amd64。Qt 6 原生界面、FreeRDP 3、ThinOS 原生 Moonlight 串流引擎、Go + SQLite 配置服务、Vue 管理后台。
可选择独立应用包或专用终端网络安装镜像。独立应用的 Linux 运行账户可在本地重置管理员密码，请限制该账户的 shell 访问。

## 专用终端网络安装

核对 ISO 旁的校验文件，使用 BIOS 或 UEFI 启动介质，选择 **ThinOS kiosk install (network required)**。需要可用的 Debian 软件源和联网环境。按 Debian 安装器提示设置维护账户、磁盘和分区，在提交分区前核对目标盘。请保留标准系统选项，避免安装其他桌面或显示管理器。安装器将程序放在 /opt/ThinOS-linux，启用独立配置服务和 tty1 专用登录。安装完成后移除介质并重启。

终端在 tty1 自动进入全屏。专用 Xorg 会话限制切换虚拟终端和终止 X 的快捷键。窗口和桌面进程退出后会话重新启动。该模式用于限制本地界面操作，物理启动介质和引导器的访问需由现场管理员管理。

- 配置服务使用 thinos-config 账户。首次安装或升级后，在设备维护终端以 root 执行下方命令初始化管理员。终端账户 thinos-seat 通过 /run/thinos/viewer.token 读取配置。
- 专用终端初始化或重置命令为 `runuser -u thinos-config -- python3 -I /opt/ThinOS-linux/deploy/admin.py --state /var/lib/thinos`。请在配置服务首次启动并创建状态目录后运行。
- 可通过已有管理通道或 Debian 恢复模式维护。安装脚本不配置 SSH。恢复模式下先确保根文件系统可写。
- 停用专用模式时以 root 执行 `/opt/ThinOS-linux/deploy/kiosk.py disable` 并重启。用户账户和配置数据保留。再次启用使用 `/opt/ThinOS-linux/deploy/kiosk.py enable` 并重启。
- 验收时检查两次启动、tty1 自动进入、管理解锁、会话退出、断网恢复和停用后的控制台登录。安装日志见 /var/log/installer，运行日志可用 `journalctl -u thinos.service -b` 查看。

## 从发布包启动

将 ThinOS-linux-amd64.tar.gz 和 SHA256SUMS 放入新的空目录，普通用户运行：

```sh
sha256sum -c SHA256SUMS &&
tar -xzf ThinOS-linux-amd64.tar.gz &&
cd ThinOS-linux
```

首次使用独立应用或从旧版升级时，在解压目录以运行应用的普通用户执行一次 `python3 -I deploy/admin.py`，按提示输入并确认新密码。已有账号再次执行会重置凭据。

只用 Web 时 Debian 自带 Python 3 即可：`./deploy/start --server-only`。
停服后运行 `python3 -I deploy/smoke.py` 可验证权限、冲突和持久化，不会使用已有桌面。
图形版还需要以下依赖（安装会修改系统；仅在确认后执行）：

```sh
sudo apt-get install --no-install-recommends python3-pyside6.qtwidgets python3-pyside6.qtnetwork freerdp3-x11 xinit xserver-xorg-core xserver-xorg-input-libinput x11-xserver-utils x11-utils xauth openbox xvfb fonts-noto-cjk pulseaudio-utils network-manager avahi-daemon avahi-utils libsdl2-2.0-0 libavcodec61 libavutil59 libswscale8 libopus0 libssl3t64 libcurl4t64 libtinyxml2-11 libgl1-mesa-dri mesa-va-drivers libva2 libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 libpulse0
python3 -I deploy/smoke.py --gui  # 自动启动独立 Xvfb，不占用已有桌面
```

- 已有 X11 桌面：`./deploy/start --windowed`，全屏时省略 --windowed。
- 无桌面：在接显示器的本机文本控制台以普通用户登录，执行 `startx "$PWD/deploy/start" --openbox -- :1`（显示号必须空闲）。不要在 SSH 里用 startx 代替本地登录。
- 临时预览：已有 X11 时 `./deploy/preview.sh --windowed`，需要管理权限时，在另一个终端运行 `python3 -I deploy/admin.py --state 临时状态目录`，将目录替换为启动日志中的 thinos-preview 路径。退出后临时配置删除。
- 同时只能运行一个实例。桌面自带 Web 服务；退出桌面也会停止 Web。
- 音量需要可用的 PipeWire 或 PulseAudio 用户服务，安装命令中的客户端工具本身不提供音频服务。

## 管理

在管理员电脑上运行 `ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 user@device`，将 `user@device` 替换为设备的 SSH 用户和地址。
浏览器打开 http://127.0.0.1:8765/ ，保留相同端口。服务不监听局域网。

### 管理员账号

Web 登录和 Qt 管理解锁共用一个账号。默认用户名为 `admin`，初始化或重置时可添加 `--username 名称` 指定用户名。密码由管理员设置，至少 8 个字符，最多 1024 个 UTF-8 字节，首尾空格会保留。未初始化时仅支持终端读取桌面配置。升级时沿用原状态目录，旧的 `admin.token` 已失效。

- 登录 Web 后选择「修改密码」，输入当前密码和新密码。忘记密码时在设备维护终端重新执行对应部署方式的初始化命令。若之前指定了用户名，重置时再次指定该用户名。
- 修改或重置密码会使所有管理员会话失效。连续输错 5 次后，两端暂停验证 30 秒。会话最长 8 小时，服务重启后需重新登录。Qt 管理界面闲置 2 分钟自动锁定。
- 独立应用的状态目录为 `~/.local/share/thinos/`。管理员加盐哈希及桌面配置保存在 `config.db`，`viewer.token` 供 Qt 内部只读访问。备份应保留目录的私有权限。

两端约每 3 秒同步。冲突时请重新载入，不要覆盖其他人的新配置。
启动倒计时结束会请求输入 RDP 密码，不保存密码。使用 NLA 和可信证书；主机名须匹配证书。
已建立的会话断线后，FreeRDP 默认最多尝试重连 3 次，实际恢复取决于服务器和网络。认证失败时请手动核对凭据。
管理员在设备设置中可以激活 NetworkManager 已保存且有权限使用的有线或无线连接，操作可能中断网络。由 ifupdown 管理的接口需要先由维护人员迁移到 NetworkManager。X11 显示模式可试用 15 秒，超时或关闭面板时尝试恢复原模式。保留的模式只对当前 X 会话有效。

## Moonlight 与 Sunshine

### 在远程主机配置 Sunshine

1. 在要串流的电脑上安装并启动 [Sunshine](https://github.com/LizardByte/Sunshine/releases)。首次在主机本地打开 https://localhost:47990 ，按提示创建 Sunshine 管理账号。主机须有可捕获的活动桌面。
2. 在 Applications 中确认已发布 Desktop，或添加所需应用并记下完整名称。在主机防火墙中允许 Sunshine 在受信任的局域网通信。使用默认端口，确认 ThinOS 能通过 IPv4 或 DNS 名称访问主机。
3. 在 ThinOS 本机解锁管理员，点击「添加桌面」，协议选 Moonlight。打开「配对与串流设置」，地址为空时会自动发现局域网内的主机。可从下拉列表选择、手动输入地址或点击「发现主机」刷新，点击「配对主机」。在 Sunshine 的 PIN 页输入 ThinOS 显示的四位 PIN，等待应用列表和封面载入。若已配对，可直接点击「读取应用」。
4. 选择应用和性能模式，点击「应用到草稿」，再点「保存配置」。回到首页选择该卡片即可串流。设为默认桌面并开启自动连接后，下次启动倒计时结束即请求串流。
5. Web 后台可配置协议、主机地址、应用名称、画质和启动选项。配对身份保存在终端账户的 $XDG_CONFIG_HOME/thinos/stream（默认 ~/.config/thinos/stream）。旧 Moonlight Qt 用户需要重新配对。配对绑定录入的地址，切换 IP 或主机名后请重新配对。请在实际使用的终端会话中完成配对。删除卡片后，如需撤销授权，到 Sunshine 删除对应客户端。临时预览使用独立配置目录。

### 画面和输入

| 模式 | 分辨率 | FPS | 码率 | 编码 |
| --- | --- | ---: | ---: | --- |
| 节能模式 | 1280×720 | 30 | 5 Mbps | H.264 |
| 办公桌面 | 1920×1080 | 30 | 10 Mbps | H.264 |
| 智能均衡 | 1920×1080 | 60 | 20 Mbps | 自动 |
| 极速响应 | 1920×1080 | 120 | 40 Mbps | 自动 |
| 高清流畅 | 2560×1440 | 60 | 35 Mbps | 自动 |
| 极致画质 | 3840×2160 | 60 | 80 Mbps | HEVC |

- 支持自定义偶数宽高、帧率、码率、编码和解码方式。默认自动解码。AV1 和 YUV 4:4:4 需要主机和终端共同支持。当前 X11 渲染路径仅支持 SDR，请关闭 HDR。硬件解码使用 VA-API，按显卡安装适用驱动。
- 「桌面鼠标模式」使用绝对坐标，关闭后使用相对鼠标，适合游戏。多手柄选项控制多个控制器的映射。关闭播放声音时跳过本机音频设备初始化。
- 屏幕顶部中央可呼出工具栏，查看请求参数、调整本机音量或断开。Moonlight 捕获鼠标时可按 Ctrl+Alt+Shift+Z 切换捕获，按 Ctrl+Alt+Shift+S 切换实际性能统计，按 Ctrl+Alt+Shift+Q 结束串流。结束串流会保留主机上的应用。若另一应用正在运行，请在主机上结束后再连接。
- 开启断线重连后，引擎报告网络不可达或串流中断时，最多在 2、4、8 秒后各重试一次。可在首页取消等待。主动退出、配对失败和一般进程退出不会触发重连。
- 使用 ./thinos-stream --version 检查动态依赖。串流核心取自 [Moonlight Qt 6.2.0 官方源码包](https://github.com/moonlight-stream/moonlight-qt/releases/tag/v6.2.0) 中的 moonlight-common-c，许可证见随包 MoonlightSrc.tar.gz。原生引擎源码位于 stream/。

## FreeRDP 远程桌面性能

在终端上解锁管理员，进入「设备设置 → 远程桌面性能」。保存后，本机当前账户的所有 RDP 桌面从下次连接开始使用新设置。连接后将鼠标移至顶部中央，点击「连接信息」可查看所选模式、动态分辨率和重连上限。

| 模式 | 适用场景 | 主要设置 |
| --- | --- | --- |
| 智能均衡（默认） | 日常办公 | 让 FreeRDP 自动协商网络和编码，启用字体平滑，音频质量动态调整 |
| 高清画质 | 高速局域网、细小文字 | 提供 AVC444 和 AVC420 协商，开启壁纸和菜单动画，音频设为高质量 |
| 极速响应 | 频繁交互 | 提供 AVC420 协商，帧确认值设为 1，音频缓冲目标 50 毫秒，关闭壁纸和动画 |
| 低带宽 | 网络受限 | 使用低带宽预设，关闭字体平滑、壁纸和动画，TCP 确认超时设为 15 秒 |

启动器在 X11 下通过 xfreerdp3 /buildconfig 检查 H.264 编译支持。手动模式始终提供 RFX，检测到支持时才额外提供 AVC。最终编码、动态分辨率和画面效果取决于客户端与服务器协商。工具栏显示的是所选策略。各桌面的音频开关和剪贴板开关独立生效。

选择模式会更新壁纸、字体和动画预设，随后可单独调整。手动调整字体或动画时优先采用手动选择。重连可关闭或设为 1 至 10 次。「恢复默认」需保存后生效。用户偏好默认位于 ~/.config/thinos/rdp-performance.json，预览模式使用临时目录。读取失败时回到智能均衡。

对比性能时使用相同终端、服务器、分辨率和网络，依次测试文本滚动、窗口拖动、视频播放及短时断网。记录输入到显示的延迟、终端 CPU、吞吐量、画面清晰度、音频中断和恢复时间。

## 独立应用停止及回滚

预览及回滚需要 Debian 的 util-linux（flock）。在本地结束当前会话后退出窗口，纯服务模式按 Ctrl+C。停用解压版：`sh deploy/ROLLBACK.sh`。
它只把解压目录重命名为 ThinOS-linux.disabled，保留用户数据，不卸载系统包。
恢复时从上级目录运行 `mv -T -n ThinOS-linux.disabled ThinOS-linux`。备份私有配置时先停服务，再复制整个状态目录并保留权限。

## 源码构建（Git Bash，Windows amd64）

依赖 Go 1.24+、Node.js 22.12+、Python 3.13、PySide6、Playwright 与 Chrome。使用全新输出目录。

```sh
set -e
mkdir -p ../release
(cd server && go test ./... && go build -o ../../release/thinosd.exe . && CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o ../../release/thinosd .)
(cd web && npm ci && node --test test/config.test.js && npm run build)
QT_QPA_PLATFORM=offscreen python -I -B -X utf8 -m unittest discover -s desktop
python -I -B -X utf8 tests/sync.py ../release/thinosd.exe ../release
python -I -X utf8 tests/release.py -v
python -I -B -X utf8 tests/image.py -v
curl -fL https://github.com/moonlight-stream/moonlight-qt/releases/download/v6.2.0/MoonlightSrc-6.2.0.tar.gz -o ../release/MoonlightSrc.tar.gz
```

在 Debian 13 amd64 中使用同一份源码和 release 目录构建串流引擎并打包。脚本校验上游哈希，使用临时目录编译并运行 CTest。默认使用 GCC。Windows 交叉构建的试用包使用 Zig 0.14.1，临时解压的 nanors/deps/obl/oblas_lite.c 中三个 AVX-512 函数目标属性增加了 evex512，以兼容该版本的 Clang。上游源码包保留原始校验值。

```sh
sudo apt-get install build-essential cmake pkg-config libsdl2-dev libva-dev libavcodec-dev libavutil-dev libswscale-dev libopus-dev libssl-dev libcurl4-openssl-dev libtinyxml2-dev
sh deploy/build-stream.sh ../release
python -I -X utf8 deploy/package.py ../release
(cd ../release && sha256sum -c SHA256SUMS)
```

安装镜像构建还需 xorriso 和 Debian 官方 debian-13.8.0-amd64-netinst.iso。构建器校验基础镜像、应用包、引导记录和写入后的安装文件。基础镜像和输出目录须位于同一驱动器。

```sh
python -I -B -X utf8 deploy/image.py ../debian-13.8.0-amd64-netinst.iso ../release
(cd ../release && sha256sum -c ThinOS-13.8-amd64-netinst.iso.sha256)
```
