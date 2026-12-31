# ThinOS Linux

[![构建与发布](https://github.com/VMCoud/ThinOS/actions/workflows/iso.yml/badge.svg?branch=main)](https://github.com/VMCoud/ThinOS/actions/workflows/iso.yml) · [**下载最新版**](https://github.com/VMCoud/ThinOS/releases/latest) · [历史版本](https://github.com/VMCoud/ThinOS/releases)

ThinOS 把一台 x86-64 电脑变成远程桌面终端。开机后在同一个主页连接 Windows 办公桌面、串流 Sunshine 工作站，或用键盘和鼠标控制 Android 手机。管理员可以在本机配置单台设备，也可以通过浏览器管理一组终端。

![ThinOS 主页，默认办公桌面、Moonlight 工作站与手机投屏入口](docs/screenshots/home.png)

> 截图来自本项目实际运行的 Qt 客户端和 Vue 管理页面。主机名、设备、账号、任务和状态使用演示数据。

[下载与安装](#下载与安装) · [首次连接](#首次连接) · [多桌面切换](#同时连接多个桌面) · [Moonlight](#moonlight-与-sunshine) · [手机投屏](#android-手机投屏) · [设备设置](#本机设备设置) · [外设映射](#外设与安全策略) · [单机管理](#单机-web-管理) · [集中管理](#集中管理中心) · [排障](#常见问题) · [源码构建](#源码构建)

## 功能一览

| 需要做什么 | ThinOS 提供的功能 |
| --- | --- |
| 日常办公 | FreeRDP 3、最多 32 张连接卡片、默认桌面、启动倒计时、断线重连、音频与剪贴板 |
| 设计、视频和游戏 | Moonlight 主机发现与配对、应用列表、六档画质、自定义帧率和码率、VA-API 硬解、性能统计、多手柄 |
| 在多台电脑间切换 | 悬浮工具栏、会话总览、窗口缩略图、快捷键切换、后台保留连接 |
| 使用手机应用 | Scrcpy 5.2、USB、网络 ADB、无线调试、自动发现、横竖屏适配、iDroid 独立虚拟屏 |
| 使用本地外设 | USB 存储、摄像头、麦克风、打印机、指定 USB 外设、CH341 等串口映射与热插拔 |
| 管理终端 | 有线与 Wi-Fi、静态 IP 与 DNS、网络自动恢复、远程唤醒、蓝牙、多屏、电源、日期与时间、深浅色外观 |
| 保障运行 | 网络质量和硬件监控、低空间提醒、桌面与服务看门狗、安全模式、偏好备份、恢复记录 |
| 批量运维 | 注册审批、分组授权、模板与安全策略、任务队列、远程诊断、告警、定时计划、签名升级、回退、审计与备份 |

**运行架构**　Debian 13 amd64 上的 Qt 6 桌面通过本机回环地址访问 Go 配置服务 `thinosd`。服务用 SQLite 保存配置，Vue 单机管理页与桌面共享配置版本。连接远端时分别启动 FreeRDP、ThinOS 原生 Moonlight 引擎或 Scrcpy。需要集中管理时，终端主动通过 HTTPS 向中心注册和上报心跳。

## 下载与安装

| 使用场景 | 从同一个 Release 下载 | 下一步 |
| --- | --- | --- |
| 现场没有网络 | [离线安装 ISO](https://github.com/VMCoud/ThinOS/releases/latest/download/ThinOS-13.8-amd64-offline.iso) · [校验文件](https://github.com/VMCoud/ThinOS/releases/latest/download/ThinOS-13.8-amd64-offline.iso.sha256) | [离线安装](#专用终端离线安装) |
| 从空机安装，开机直接进入 ThinOS | [网络安装 ISO](https://github.com/VMCoud/ThinOS/releases/latest/download/ThinOS-13.8-amd64-netinst.iso) · [ISO 校验文件](https://github.com/VMCoud/ThinOS/releases/latest/download/ThinOS-13.8-amd64-netinst.iso.sha256) | [安装专用终端](#专用终端网络安装) |
| 已有 Debian 13 amd64，想在窗口中试用或独立运行 | [应用包](https://github.com/VMCoud/ThinOS/releases/latest/download/ThinOS-linux-amd64.tar.gz) · [应用包校验文件](https://github.com/VMCoud/ThinOS/releases/latest/download/SHA256SUMS) | [启动独立应用](#从发布包启动) |

**首次使用**建议先在已有 Debian 桌面上运行窗口版。专用终端安装会涉及磁盘分区，网络版需要访问 Debian 软件源。图形界面使用 X11，建议至少 1280 × 720。硬件解码需要显卡及驱动支持。GitHub 自动生成的 Source code 压缩包仅含源码，预编译文件在发布页的 Assets 中。

每次 `main` 新提交通过构建和校验后，工作流会为当前分支最新提交发布 `build-<提交短哈希>`。在发布说明中可查看对应提交的安装文档和构建记录。当前为试用版，批量部署前可先选一台终端验证硬件与外设。

### 专用终端离线安装

下载 offline 镜像和同名校验文件，执行 `sha256sum -c ThinOS-13.8-amd64-offline.iso.sha256`。校验通过后，按下面的写盘步骤制作 U 盘，选择 **ThinOS kiosk install (offline)**。中文图形安装器从介质安装依赖，跳过网络镜像配置。设置维护账户、选择磁盘并确认分区后等待安装结束。重启后按网络版第 5 步初始化管理员，在设备设置中连接网络。

首次从硬盘启动时，普通分区安装会显示黑底 ThinOS 标志和进度条，随后自动进入全屏主页。加密卷需要在启动时输入口令，安装器会保留系统解锁界面。

### 软件更新和回退

1. 解锁管理员，进入「设备设置 → 通用 → 软件更新」，点击「检查更新」，查看当前版本和最新发布说明。
2. 选择「下载或续传」，或将 [官方签名包](https://github.com/VMCoud/ThinOS/releases/latest/download/ThinOS-linux.thinos) 拷贝到终端，用「离线包」打开。在线下载校验 SHA-256，两种来源都验证 Ed25519 签名和包内版本。
3. 保存远程工作后选择「安装并重启桌面」。启动检查失败时自动尝试恢复原版本。手动切换可用「回退上一版」。独立应用需通过 deploy/start 运行且对上级目录有写权限，系统安装通过管理员设置服务执行。集中管理自签包使用独立的发布公钥和下发流程。

### 专用终端网络安装

1. 下载 ISO 和同名 `.sha256` 文件到同一目录。Linux 下在该目录执行以下命令，看到 `OK` 再继续。Windows 可在 PowerShell 运行 `Get-FileHash .\ThinOS-13.8-amd64-netinst.iso -Algorithm SHA256` 并与校验文件首列对照。

   ```sh
   sha256sum -c ThinOS-13.8-amd64-netinst.iso.sha256
   ```

2. 用 Rufus 等镜像写入工具选择 ISO 和目标 U 盘，核对盘符后写入。**该操作会清空目标 U 盘**。将 U 盘接入终端，连接网络，在 BIOS 或 UEFI 启动菜单中选择该 U 盘。
3. 选择 **ThinOS kiosk install (network required)**，按 Debian 安装器提示设置网络、维护账户、软件源和分区。**提交分区前确认目标硬盘及数据备份**。保留标准系统选项，避免安装其他桌面或显示管理器。
4. 安装器将程序放到 `/opt/ThinOS-linux` 并启用专用登录。完成后拔出 U 盘并重启，等待 tty1 自动进入全屏主页。
5. 首次启动创建状态目录后，从维护通道以 root 初始化 ThinOS 管理员。按提示输入两次密码，已有账号再次执行会重置凭据。

   ```sh
   runuser -u thinos-config -- python3 -I /opt/ThinOS-linux/deploy/admin.py --state /var/lib/thinos
   ```

6. 在主页点「管理员」解锁，按[首次连接](#首次连接)添加桌面。再次启动时检查自动登录、连接与退出、断网恢复。

<details>
<summary>专用终端的维护账户、日志与停用方法</summary>

终端在 tty1 自动进入全屏。专用 Xorg 会话限制切换虚拟终端和终止 X 的快捷键。窗口和桌面进程退出后会话重新启动。该模式用于限制本地界面操作，物理启动介质和引导器的访问需由现场管理员管理。

- 配置服务以 `thinos-config` 运行，终端账户 `thinos-seat` 通过 `/run/thinos/viewer.token` 读取配置。
- 可通过已有管理通道或 Debian 恢复模式维护。安装脚本不配置 SSH。恢复模式下先确保根文件系统可写。
- 停用专用模式时以 root 执行 `/opt/ThinOS-linux/deploy/kiosk.py disable` 并重启。用户账户和配置数据保留。再次启用使用 `/opt/ThinOS-linux/deploy/kiosk.py enable` 并重启。
- 验收时检查两次启动、tty1 自动进入、管理解锁、会话退出、断网恢复和停用后的控制台登录。安装日志见 /var/log/installer，运行日志可用 `journalctl -u thinos.service -b` 查看。

</details>

### 从发布包启动

将 ThinOS-linux-amd64.tar.gz 和 SHA256SUMS 放入新的空目录，普通用户运行：

```sh
sha256sum -c SHA256SUMS &&
tar -xzf ThinOS-linux-amd64.tar.gz &&
cd ThinOS-linux
```

在解压目录以运行应用的普通用户执行以下命令，按提示设置管理员密码。已有账号再次执行会重置凭据。请限制该 Linux 账户的 shell 访问。

```sh
python3 -I deploy/admin.py
```

**只用 Web 管理**时可直接运行 `./deploy/start --server-only`，再打开[单机管理页](#单机-web-管理)。切换到图形模式前先按 `Ctrl+C` 停止服务。

**使用图形桌面**时，在 Debian 13 上安装下列依赖。已有桌面可沿用现有音频服务。需要 Android、蓝牙、打印、网络设置时，确认对应系统服务和设备权限可用。

```sh
sudo apt-get update
sudo apt-get install --no-install-recommends \
  python3-pyside6.qtwidgets python3-pyside6.qtnetwork python3-cryptography \
  iproute2 iputils-ping ca-certificates freerdp3-x11 xinit xserver-xorg-core \
  xserver-xorg-input-libinput x11-xserver-utils x11-utils xauth openbox xvfb \
  fonts-noto-cjk pulseaudio-utils sound-theme-freedesktop bluez libspa-0.2-bluetooth \
  xinput x11-xkb-utils numlockx udisks2 cups cups-client ffmpeg pciutils vainfo \
  network-manager polkitd avahi-daemon avahi-utils android-udev-rules \
  libsdl2-2.0-0 libsdl3-0 libusb-1.0-0 libavformat61 libswresample5 libavcodec61 \
  libavutil59 libswscale8 libopus0 libssl3t64 libcurl4t64 libtinyxml2-11 \
  libgl1-mesa-dri mesa-va-drivers libva2 libegl1 libgl1 libxkbcommon-x11-0 \
  libxcb-cursor0 libpulse0
```

可先在停服状态运行 `python3 -I deploy/smoke.py` 检查权限、冲突和持久化，增加 `--gui` 会使用独立 Xvfb 测试图形界面。选择以下一种方式启动。

- 已有 X11 桌面：`./deploy/start --windowed`，全屏时省略 --windowed。
- 无桌面：在接显示器的本机文本控制台以普通用户登录，执行 `startx "$PWD/deploy/start" --openbox -- :1`（显示号必须空闲）。不要在 SSH 里用 startx 代替本地登录。
- 临时预览：已有 X11 时 `./deploy/preview.sh --windowed`，需要管理权限时，在另一个终端运行 `python3 -I deploy/admin.py --state 临时状态目录`，将目录替换为启动日志中的 thinos-preview 路径。退出后临时配置删除。
- 同时只能运行一个实例。桌面自带 Web 服务；退出桌面也会停止 Web。
- 音量需要可用的 PipeWire 或 PulseAudio 用户服务，安装命令中的客户端工具本身不提供音频服务。

## 首次连接

### 添加 Windows 远程桌面

1. 在支持作为 RDP 主机的 Windows 电脑上开启「设置 → 系统 → 远程桌面」，允许目标用户登录。确认网络可达，证书受终端信任，填写的主机名与证书相符。
2. 在 ThinOS 右上角选择「管理员」，用初始化时设置的账号解锁。点击「添加桌面」，协议选 **FreeRDP**。
3. 分别填写名称（例如「办公桌面」）、地址（例如 `office.example.com`）、端口（通常为 `3389`）和 Windows 用户名。使用域账号时另填域。按需勾选「播放远程声音」「共享剪贴板」，设备映射见[外设与安全策略](#外设与安全策略)。
4. 点击「保存配置」再「锁定并返回」。在主页点击卡片，或用方向键选中再按 `Enter`，按提示输入远程账户密码。ThinOS 不保存 RDP 密码。
5. 将鼠标移到屏幕顶部中央，打开「连接信息」检查连接参数。选「返回主页」可继续连接另一台电脑，选「断开连接」会结束当前客户端会话。

### 开机自动连接

解锁管理员后，在「设备设置 → 桌面与启动」选默认桌面，开启自动连接，选择 0、3、5、10、15 或 30 秒倒计时。点「应用设置」，关闭设备设置，再在管理员页点「保存配置」。启动倒计时期间按 `Esc` 可取消。RDP 仍会要求输入远程密码，Moonlight 要先在该终端完成配对。

![设备设置中的主页时钟、默认桌面与自动连接倒计时](docs/screenshots/settings.png)

## 同时连接多个桌面

在 ThinOS 的 X11 桌面中，将鼠标移到屏幕顶部中央，点击「返回主页」即可保留当前连接，再选择另一张 RDP 或 Moonlight 卡片。点击原卡片可切回该会话。同一张卡片只启动一个客户端。手机投屏也可以留在后台，点击主页的「返回投屏」切回。

从主页或悬浮栏打开「会话总览」，点击预览卡片切换 RDP、Moonlight 和手机投屏。也可用方向键选择、回车切换、Esc 关闭。总览打开时，支持 XComposite 的 X11 桌面每半秒刷新前台窗口。最小化的会话保留切换前的「快照」。预览仅保存在内存中，窗口重建或会话结束时清除。

按 Ctrl+Alt+←/→ 循环切换。若窗口管理器占用了这组按键，使用 Ctrl+Alt+Shift+←/→，以切换按钮的提示为准。「断开连接」只结束当前会话。后台会话继续占用网络和解码资源，音频可能同时播放。

## FreeRDP 远程桌面性能

在「远程桌面性能」选择 100%–200% 远程缩放。勾选「所有显示器全屏」时暂停动态分辨率，保存后在下次连接生效。显示器插拔后，打开的布局页会重新读取可用屏幕，试用布局期间优先保留回退操作。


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

## Moonlight 与 Sunshine

### 在远程主机配置 Sunshine

1. 在要串流的电脑上安装并启动 [Sunshine](https://github.com/LizardByte/Sunshine/releases)。首次在主机本地打开 https://localhost:47990 ，按提示创建 Sunshine 管理账号。主机须有可捕获的活动桌面。
2. 在 Applications 中确认已发布 Desktop，或添加所需应用并记下完整名称。在主机防火墙中允许 Sunshine 在受信任的局域网通信。使用默认端口，确认 ThinOS 能通过 IPv4 或 DNS 名称访问主机。
3. 在 ThinOS 本机解锁管理员，点击「添加桌面」，协议选 Moonlight。打开「配对与串流设置」，地址为空时会自动发现局域网内的主机。可从下拉列表选择、手动输入地址或点击「发现主机」刷新，点击「配对主机」。在 Sunshine 的 PIN 页输入 ThinOS 显示的四位 PIN，等待应用列表和封面载入。若已配对，可直接点击「读取应用」。
4. 选择应用和性能模式，点击「应用到草稿」，再点「保存配置」。回到首页选择该卡片即可串流。设为默认桌面并开启自动连接后，下次启动倒计时结束即请求串流。
5. Web 后台可配置协议、主机地址、应用名称、画质和启动选项。配对身份保存在终端账户的 $XDG_CONFIG_HOME/thinos/stream（默认 ~/.config/thinos/stream）。旧 Moonlight Qt 用户需要重新配对。配对绑定录入的地址，切换 IP 或主机名后请重新配对。请在实际使用的终端会话中完成配对。删除卡片后，如需撤销授权，到 Sunshine 删除对应客户端。临时预览使用独立配置目录。

### 画面和输入

「设备设置 → 通用」默认开启 Moonlight 重试降码率。第 1 次断线重试请求原码率的一半，之后逐级减半，最低 500 kbps。重新发起会话时使用保存的码率。


| 模式 | 分辨率 | FPS | 码率 | 编码 |
| --- | --- | ---: | ---: | --- |
| 节能模式 | 1280×720 | 30 | 5 Mbps | H.264 |
| 办公桌面 | 1920×1080 | 30 | 10 Mbps | H.264 |
| 智能均衡 | 1920×1080 | 60 | 20 Mbps | 自动 |
| 极速响应 | 1920×1080 | 120 | 40 Mbps | 自动 |
| 高清流畅 | 2560×1440 | 60 | 35 Mbps | 自动 |
| 极致画质 | 3840×2160 | 60 | 80 Mbps | HEVC |

- 支持自定义偶数宽高、帧率、码率、编码和解码方式。默认自动解码。AV1 和 YUV 4:4:4 需要主机和终端共同支持。当前 X11 渲染路径仅支持 SDR，请关闭 HDR。硬件解码使用 VA-API，按显卡安装适用驱动。
- 自动模式结合主机支持的编码、本机 FFmpeg 和 VA-API 驱动报告的像素格式与尺寸选择硬解，初始化失败或回读失败时尝试软件解码。强制硬解只使用支持的硬件格式。仅在呈现时回读最新硬解帧，最小化期间暂停呈现。
- 「桌面鼠标模式」使用绝对坐标，关闭后使用相对鼠标，适合游戏。多手柄选项控制多个控制器的映射。关闭播放声音时跳过本机音频设备初始化。
- 屏幕顶部中央可呼出工具栏，查看请求参数、调整本机音量或断开。Moonlight 捕获鼠标时可按 Ctrl+Alt+Shift+Z 切换捕获，按 Ctrl+Alt+Shift+S 切换实际性能统计，按 Ctrl+Alt+Shift+Q 结束串流。结束串流会保留主机上的应用。若另一应用正在运行，请在主机上结束后再连接。
- 开启断线重连后，引擎报告网络不可达或串流中断时，最多在 2、4、8 秒后各重试一次。可在首页取消等待。主动退出、配对失败和一般进程退出不会触发重连。
- 使用 ./thinos-stream --version 检查动态依赖。串流核心取自 [Moonlight Qt 6.2.0 官方源码包](https://github.com/moonlight-stream/moonlight-qt/releases/tag/v6.2.0) 中的 moonlight-common-c，许可证见随包 MoonlightSrc.tar.gz。原生引擎源码位于 stream/。

## Android 手机投屏

在主页点击 **手机投屏** 打开独立窗口。先连接手机，再选择投屏模式。首次使用默认选中 iDroid，如需直接镜像手机屏幕，请切到「普通投屏」。管理员可以在「设备设置 → 安全策略」中控制投屏入口。

![手机投屏窗口，展示无线调试的配对端口、连接端口及普通投屏设置](docs/screenshots/phone.png)

### 连接手机

| 方式 | 手机端 | ThinOS 端 |
| --- | --- | --- |
| USB | 在开发者选项中打开 USB 调试，用数据线连接并确认调试授权 | 选「USB 连接」并刷新，确认所选设备显示「在线」 |
| 网络 ADB | 设备已启用 TCP/IP 调试，确认当前 IP 和监听端口 | 选「网络 ADB」，点选发现的设备或手填 IPv4 和端口。省略端口时使用 5555 |
| 无线调试 | Android 11 及以上，在开发者选项打开「无线调试」，再点「使用配对码配对设备」 | 选「无线调试」，选择等待配对的设备，输入六位码，点击「配对」 |

无线页面每 3 秒刷新附近设备，自动发现需要同一局域网可传递 mDNS 广播。**配对端口和连接端口可能不同**。配对时用手机配对弹窗中的地址和端口；配对成功后等待最多 20 秒。若尚未连接，回到手机「无线调试」主页，输入该页显示的 IP 和连接端口，点击「连接」。无线调试重新开启后端口可能变化，请以手机当前显示为准。

### 镜像手机与启动 iDroid

- **普通投屏**　选择设备后点击「开始投屏」。默认以最长边 1920 px、60 FPS 上限、8 Mbps 启动。「自动适配」在横屏时拉伸铺满，竖屏时等比居中。可调整尺寸、帧率、旋转、显示模式及控制开关。声音转发要求 Android 11 或更高版本。
- **键盘和鼠标**　普通投屏默认使用 UHID，键盘布局和输入法由手机管理。若按键无响应，可启用「键盘和鼠标控制」并改用 SDK 或「文本优先」，重新投屏后生效。
- **iDroid**　手机先安装 `dev.idroid.panel`，并支持虚拟显示和 H.265 编码。选「iDroid → 启动 iDroid」。ThinOS 创建 2560 × 1152、420 DPI 的虚拟屏，以 H.265、40 Mbps 全屏显示。鼠标按画面位置映射，键盘优先输入文本。右 `Ctrl` + `F` 切换全屏。
- **自动投屏**　选择在线手机，点「设为首选」并开启「首选设备上线时自动投屏」。断线重连可单独开关。返回主页后点击「返回投屏」继续当前会话。

## 本机设备设置

点击首页右下角的网络与音量状态按钮，或远程会话顶部悬浮栏的「设备设置」，即可在屏幕中央打开设备设置。管理员解锁后，在「设备设置 → 用户权限」勾选普通用户可用功能，关闭面板并在管理员页面保存。初始允许连接 Wi-Fi、调整扬声器和麦克风、修改显示、关机和重启。策略约束 ThinOS 界面，各操作仍需 Linux 运行账户获得对应系统权限。

### 网络、声音和远程唤醒

- 网络使用 NetworkManager。可启停有线连接、切换已保存的连接、扫描并连接开放或个人密码 Wi-Fi。Wi-Fi 密码经标准输入传给 nmcli。切换网络可能中断会话。ifupdown 管理的网卡需先迁移。打开网络页自动读取活动网卡及生效中的 IPv4、子网掩码、网关和 DNS。选择 DHCP 或静态地址，静态模式下分别填写 IP、子网掩码（或前缀长度）和可选网关。首选和备用 DNS 均留空时使用 DHCP 提供的 DNS，备用栏可用逗号分隔多个地址。试用和保存系统连接需要 NetworkManager 的恢复点、网络控制和系统连接修改权限。试用前通过 busctl 建立恢复点，确认后才保存。30 秒未确认或关闭面板会请求回退，进程意外中止时由 NetworkManager 在创建恢复点 60 秒后兜底。恢复点仅覆盖 IPv4 与 DNS 试用。
- 声音通过 pactl 设置默认输出、麦克风、音量及静音，使用 paplay 播放测试音。需要 PulseAudio 或 PipeWire 的 PulseAudio 兼容服务。仅安装 wpctl 时可从本机概览和悬浮栏调节输出音量。
- 网络页可设置 IPv4 路由跃点数。相同目的和前缀长度下，数值越小越优先。选择「自动」交由 NetworkManager 决定，随网卡配置一起试用和确认。
- **断网自动恢复**。默认沿用 NetworkManager 的自动连接策略。管理员可在「设备设置 → 网络 → 断网自动恢复」选择一条当前有线或 Wi-Fi 连接并应用。全屏 X11 桌面每 5 秒检查一次。指定网卡处于断开状态时按原连接 UUID 重试，重试间隔从 10 秒逐步增加到 120 秒。试用网卡配置期间暂停检测。在有线网络页手动断开后，重新连接、重新应用策略或重启桌面可解除暂停。
- **唤醒远程电脑**。管理员在「设备设置 → 网络 → 局域网唤醒」选择 RDP 或 Moonlight 桌面，填写远程网卡 MAC 并保存。回到主页点击「唤醒电脑」选择目标。远程电脑需要启用 Wake-on-LAN，且局域网允许 IPv4 广播。发送提示只确认本机已发包。更换远程主机地址后需重新绑定，留空保存可移除绑定。唤醒地址与恢复策略保存在本机桌面偏好中。
- **网络与硬件监控**。「设备设置 → 性能监控」可选择默认网关或已配置的远程主机，查看最近 60 次 ICMP 探测的平均往返延迟、丢包率和相邻有效样本的平均延迟变化。离开页面即停止探测。目标可能禁用 ICMP。默认网卡的接收和发送错误是累计值，GPU 频率、负载及风扇转速按硬件提供的传感器显示。

### 显示、输入与个性化

- 显示支持已启用屏幕的分辨率、刷新率、主显示器、相对位置、旋转和软件亮度。试用模式或布局后需在 15 秒内确认，超时或关闭时尝试恢复。全屏 X11 桌面启动时尝试恢复已保存的显示、鼠标、键盘、默认音频设备与 DPMS 息屏偏好。显示输出名称和模式须匹配。电源页可设置闲置挂起和连接期间保持唤醒，依赖 X11 的 libXss 和系统挂起权限。蓝牙页可显示设备上报的电量。
- 管理员解锁后，在「设备设置」左侧按分组筛选或搜索「时区」「DNS」等关键词。「通用」可修改主机名和管理员闲置锁定时间，默认 2 分钟。「日期与时间」可切换时区、开关网络校时和查看同步状态。切换时区后部分程序需重启。
- 专用终端通过 `deploy/kiosk.py enable` 安装 `thinos-settings.socket` 和 `thinos-settings@.service`。系统服务只接受指定桌面账户的请求，核对本机 thinosd 进程和管理员会话后执行上述三项操作。独立桌面未安装该服务时沿用 Linux 系统授权。管理员会话失效后请重新解锁。
- 「外观」可选择浅色、深色或自动模式（本地时间 07:00 至 19:00 使用浅色）、强调色和背景。「辅助功能」可调整文字和指针大小、增强对比度、减少悬浮栏动画。指针大小在下次桌面启动时生效。「桌面与启动」可调整主页时钟。修改默认桌面、自动连接和倒计时后，请返回管理员页面保存配置。
- 蓝牙使用 BlueZ，支持扫描、无需输入 PIN 的配对、连接、断开和移除。为已配对的设备开启「自动连接此设备」后，桌面会在蓝牙权限允许时轮询并尝试连接。手动断开会暂停重试，主动连接或重启桌面后恢复。移除设备会清除该设备的偏好。蓝牙音频还需系统音频服务支持。电源操作需确认，挂起和休眠取决于硬件、系统配置与 logind 授权。

在「外观」开启随时间切换背景，清晨、白天、夜间分别显示海湾、层峦、暮色。低功耗模式延长状态栏和主题刷新间隔，将性能采样间隔调整为 3 秒。

### 系统保护与自愈

- 「恢复默认」会把有效的当前偏好写入手动备份，可勾选保留网络自动恢复和远程唤醒设置。
- 可选根分区写保护适用于已安装 overlayroot 的专用终端。先备份配置，以 root 运行 `/opt/ThinOS-linux/deploy/protect.sh status` 查看挂载情况。使用 `enable` 后重启，根分区临时修改随重启丢弃，独立挂载的分区按原策略写入。要持久更新先运行 `/opt/ThinOS-linux/deploy/protect.sh maintenance` 并重启，确认根分区恢复可写。


![深色模式下的系统保护，包含心跳、配置状态、自动备份和恢复记录](docs/screenshots/protection.png)

- 管理员进入「设备设置 → 管理与维护 → 系统保护」，可检查桌面心跳、配置服务、偏好文件、自动备份和用户分区空间，查看最近 30 条记录。空间低于分区容量的 10% 和 1 GiB 两者中的较小值时，主页显示预警。「一键修复」经确认清理旧指针缓存，修复可恢复的偏好和自动备份。两份均损坏时请从下方的手动备份恢复。
- 「自动自愈」「自动备份桌面偏好」默认开启，开关即时保存。系统在启动及保存偏好时校验内容，使用同目录临时文件和原子替换。最近有效副本保存在 automatic.json，两项开关都打开时可自动恢复缺失或损坏的 system.json。恢复范围是本机桌面偏好，账号、远程桌面和安全策略由配置服务单独管理。
- 桌面每 2 秒发送本地心跳。启动器每 5 秒检查本机配置服务，持续约 45 秒无响应时重新启动受管进程，当前远程会话会中断。异常退出按 2、5、15、30、60、300 秒退避，连续 3 次故障后进入安全模式，暂停自动连接、网络自动恢复和启动时硬件偏好应用。桌面与服务连续正常 60 秒后清除故障计数，下次启动恢复正常模式。关闭自愈后仍保留操作系统原有的 tty1 登录和 systemd 服务重启机制。专用终端的独立服务看门狗通过 kiosk.py enable 安装，由 systemd 管理。
- 「存储空间」可查看用户分区和清理旧版指针缓存。「系统保护」下的「系统维护」提供诊断与日志摘要，可备份、恢复或重置本机桌面偏好。偏好文件为 `~/.config/thinos/system.json`，同目录的 `backup.json` 保留最近一次手动备份。远程桌面配置和账号请通过管理服务另行备份。「关于本机」显示系统和客户端版本，点击检查更新可查询 GitHub 主分支最新提交。

## 外设与安全策略

管理员在「设备设置 → 安全策略」设置终端上限，关闭面板后点击「保存配置」。默认允许查看外部设备、硬件和性能，以及按桌面配置共享普通剪贴板。USB 存储、本机打印管理、摄像头预览、文件传输和新增重定向默认关闭。旧配置沿用原有声音、剪贴板开关。Qt 和 Web 的 RDP 编辑器均可展开「外设重定向」。策略优先于桌面设置，放开权限后重新连接生效。同步时若撤回当前会话申请并已获准的通道，终端会断开 RDP 连接。

- 「外部设备」每两秒刷新 USB 标识和端口。「USB 管理」可挂载和安全卸载 USB 磁盘卷，先退出使用该卷的程序，全部卷卸载后再拔出。专用终端通过 polkit 和按需启动的 thinos-policy 服务控制 thinos-seat 的 UDisks 新挂载请求。存储权限关闭时阻止 USB 和总线未知的挂载请求，已挂载卷需单独卸载。独立应用沿用运行账户的系统权限。
- 映射 USB 存储需要同时打开「使用 USB 存储」「RDP 文件传输」及桌面的对应开关。连接时映射 /media 或 /run/media 下符合路径要求的已挂载 USB 卷。文件传输关闭时剪贴板使用 FreeRDP 3.15 的 /clipboard:files-to:off。
- 打印机使用 CUPS 已配置队列，支持设置默认和打印测试页。麦克风在「声音」中点击测试后显示实时峰值，摄像头在「摄像头」中选择并开始预览。离开页面会停止本地采集。
- 在 RDP 桌面的「外设重定向」中点击「刷新设备」，选择扬声器、麦克风和 CUPS 队列。扬声器需开启「播放远程声音」。默认使用系统输入输出，开启打印重定向后默认共享全部队列。指定设备离线时，连接窗口会提示检查设备。Web 编辑器可填写 PulseAudio 设备名和 CUPS 队列名。
- USB 摄像头通过 FreeRDP URBDRC 转发。只有一台时可自动选择，多台时按型号和物理端口指定。Web 标识格式为厂商号:产品号@端口，例如 1234:abcd@1-2.3。更换接口后需重新选择。含音频接口时还要允许并勾选麦克风。指定 USB 外设使用「外部设备」中的厂商号和产品号，限唯一匹配、接口均为厂商专用类的设备。客户端需编译相应通道，运行账户需有设备访问权限，远端需允许重定向。

### USB 转 TTL 串口

- USB 转 TTL 串口支持 CH340、CH341、CP210x、FTDI 和 PL2303。先在「设备设置 → 安全策略」允许「重定向指定 USB 外设」，再在 RDP 桌面「外设重定向 → USB 串口」勾选设备，设置 COM1 至 COM99，点击「完成」「确定」并保存配置。每个会话内 COM 号和设备各自唯一。同一串口由一个会话独占，同型号的原始 USB 透传与串口映射互斥。
- 设备标识绑定型号、物理接口和串口通道。Web 编辑时从终端串口列表复制标识，每行填写一个映射，例如 `COM3=1a86-5523-pci-0000_00_1d_0-usb-0_1_1_1_0-0`。远端 Windows 需允许 COM 端口重定向，在串口助手中设置波特率、数据位、停止位和校验。已配置的设备可离线启动会话，在原接口插入后重新打开远程 COM 口。更换接口或新增映射需保存并重新连接。悬浮栏「连接信息」可查看串口在线状态。
- 专用终端由 deploy/kiosk.py 安装 70-thinos-serial.rules，按当前活动座席授权并在 /dev/serial/thinos 创建稳定链接。独立安装需由管理员部署同一规则并重新插入设备。

### 会话占用与硬件监控

- 同一 USB 外设、摄像头或麦克风由一个 RDP 会话占用。自动选择会保留该类设备，USB 存储按全部可映射卷统一占用。切回主页仍保留占用，断开会话后释放。悬浮栏「连接信息」显示本次申请的设备和映射卷数，展开期间每两秒检查 USB 设备和挂载变化。插拔后断开并重新连接以更新映射。
- 「硬件信息」显示系统可读取的设备和 VA-API 解码能力。「性能监控」默认每秒采集本机 CPU、内存、磁盘、温度及非回环网卡合计流量。远程会话也可从悬浮栏进入。Moonlight 统计还显示呈现帧率、RTT、解码方式、平均解码耗时（回读单独在呈现阶段执行）、视频载荷码率及采样期内被新帧替换的未呈现帧数。缺失的传感器或权限受限的序列号会显示不可用。

## 单机 Web 管理

![单机管理页，可编辑桌面、调整顺序并设置默认连接](docs/screenshots/web.png)

本机浏览器打开 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)。服务仅监听回环地址。若终端已配置 SSH，管理员可在自己的电脑上建立隧道，把 `user@device` 换成终端的 SSH 用户和地址。

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 user@device
```

保持隧道运行，在管理员电脑上打开同一网址。登录后点击「添加桌面」或铅笔图标编辑。用星标设置默认桌面，上下箭头调整顺序。在右侧「启动设置」修改自动连接和倒计时后点「保存设置」。回到终端主页核对卡片。

### 管理员账号

Web 登录和 Qt 管理解锁共用一个账号。默认用户名为 `admin`，初始化或重置时可添加 `--username 名称` 指定用户名。密码由管理员设置，至少 8 个字符，最多 1024 个 UTF-8 字节，首尾空格会保留。未初始化时仅支持终端读取桌面配置。升级时沿用原状态目录，旧的 `admin.token` 已失效。

- 登录 Web 后选择「修改密码」，输入当前密码和新密码。忘记密码时在设备维护终端重新执行对应部署方式的初始化命令。若之前指定了用户名，重置时再次指定该用户名。
- 修改或重置密码会使所有管理员会话失效。连续输错 5 次后，两端暂停验证 30 秒。会话最长 8 小时，服务重启后需重新登录。Qt 管理界面闲置 2 分钟自动锁定。
- 独立应用的状态目录为 `~/.local/share/thinos/`。管理员加盐哈希及桌面配置保存在 `config.db`，`viewer.token` 供 Qt 内部只读访问。备份应保留目录的私有权限。

两端约每 3 秒同步。冲突时请重新载入，不要覆盖其他人的新配置。
启动倒计时结束会请求输入 RDP 密码，不保存密码。使用 NLA 和可信证书；主机名须匹配证书。
已建立的会话断线后，FreeRDP 默认最多尝试重连 3 次，实际恢复取决于服务器和网络。认证失败时请手动核对凭据。

## 集中管理中心

![集中管理仪表盘，按分组查看在线率和最近任务](docs/screenshots/fleet.png)

### 启动与注册

在中心主机上准备与访问域名匹配的 TLS 证书和私钥，以及独立的私有状态目录（Linux 权限 0700）。状态目录和私钥放在 `web/dist` 外。中心使用自己的 SQLite 数据库和管理员账号。以下命令从解压后的应用目录运行，替换域名与证书路径。Windows 源码构建后可加 `--server ../release/thinosd.exe`。

```sh
python3 -I deploy/manager.py --state ../fleet-state --host fleet.example.com:8443 --listen :8443 --cert ../tls/fullchain.pem --key ../tls/key.pem --init-admin
```

首次按提示设置管理员，后续启动去掉 `--init-admin`。浏览器和终端使用同一个地址 `https://fleet.example.com:8443`。主机名和非默认端口须与 `--host` 一致。使用私有 CA 时，在浏览器信任该 CA，并将 PEM 根证书放在各终端状态目录的 `manager-ca.pem`，重启本机配置服务后生效。独立应用使用 `~/.local/share/thinos`，专用终端使用 `/var/lib/thinos`，后者由 `thinos-config` 读取。

1. 在中心「终端管理」生成一次性注册码，15 分钟内有效。每台终端使用独立的码。
2. 在终端解锁管理员，打开「设备设置 → 集中管理」，填写中心地址、设备名称和注册码，点击「申请注册」。
3. 在中心核对设备并批准。终端主动连接中心，通常每 5 秒同步一次。20 秒未收到心跳显示离线。「等待桌面」表示配置服务在线，尚未收到近期桌面状态。
4. 退管时在中心移除设备并在本机解除绑定。重新注册需新码。只读配置使用 `viewer.token`，桌面心跳、任务领取与回执使用独立的 `seat.token`。

### 示例：向一个分组下发办公桌面

1. 在「终端管理」勾选已批准的终端，点击「调整分组」，输入「办公区」。确认这些设备已完成首次配置同步。
2. 先只选一台测试终端。进入「配置模板」，从所选设备复制，编辑桌面和启动项，命名并保存模板。
3. 点击「下发至 1 台」，在「任务队列」确认完成，到终端核对桌面、默认连接和外设权限。
4. 返回「终端管理」，按「办公区」筛选，点击「选中筛选结果」，核对总数后下发同一模板。若只需调整权限，用「安全策略」下发。
5. 检查任务回执。遇到「版本冲突」先刷新并核对本机修改。「结果未知」时先确认设备实际状态，尤其是重启和关机任务。

### 批量管理

在终端列表选择设备，设置每批台数（1–500）和间隔（0–86400 秒）。例如选择 30 台，每批 10 台、间隔 60 秒，三批分别在提交后 0、60 和 120 秒进入可执行时间。提交前核对跳过数量和离线数量。唤醒任务保留离线目标。任务页支持按名称、任务 ID、操作和状态筛选，管理员可批量取消筛选结果中仍在排队的任务。


- 终端批准后同步桌面配置、设备权限、硬件、IP、MAC 和当前会话状态。中心可分组、筛选并选中设备，一次最多操作 500 台。选择会跨页面保留，确认时核对目标数量。
- 「配置模板」下发完整配置，会覆盖桌面、启动设置和权限。「安全策略」仅合并权限。终端详情可恢复历史配置。遇到版本冲突，先刷新核对本机变更再下发。
- 「终端管理」支持刷新、音量、静音、断开会话和电源操作。音量控制依赖 pactl，电源操作依赖本机会话权限。操作可能中断正在使用的会话。「远程诊断」检查网关、默认桌面解析与端口、声音、显示、USB 和客户端，日志只返回事件类别。
- 「任务队列」可取消排队中的任务。普通任务默认有效 1 小时。终端重启前未能确认的外部操作显示结果未知，需核对实机。中心展示最近 500 条任务、100 条配置历史和 300 条操作日志。

### 远程设备控制

在「终端管理 → 详情」选择「读取设备与扫描热点」。终端通过 NetworkManager、X11、PulseAudio 兼容服务、BlueZ、UDisks 和 CUPS 查询当前设备。完成后可按网络、声音、显示和外设切换，设备变化后重新读取清单。

- IPv4 支持 DHCP 和带前缀长度的静态地址、网关、DNS。Wi-Fi 通过所选网卡和热点 BSSID 连接。中心仅在内存短暂保存 Wi-Fi 密码，终端以标准输入交给 nmcli。中心重启后需要重新提交尚未领取的密码。
- 网络和显示变更先试用 45 秒，在详情中点击「确认保留」。预留心跳传输时间。超时或连接中断，终端请求回退。NetworkManager 另设 100 秒恢复点。显示设置作用于当前 X11 会话。试用期间请避免同时在本机改动同一设备。
- 声音可指定默认输出和麦克风，分别设置音量与静音。蓝牙可连接或断开已知设备。USB 存储支持挂载及安全卸载，拔出前需卸载全部卷。打印机可设为默认或发送测试页。实际操作受终端账户、本地服务和设备权限限制。

### 监控、告警与自动化

「实时监控」按终端展示最近一小时的 CPU、内存、系统盘、温度与上下行速率，网络统计覆盖整台终端。CPU 温度达到 85 °C、系统盘占用达到 90% 或心跳中断超过 20 秒时触发告警。在「告警中心」标记处理人，指标恢复后自动记录结束时间。缺失采样不会作为零值处理。

「自动化计划」按 UTC 输入起始时间，支持一次、每天及每周指定日期，下一次时间按浏览器本地时区显示。计划执行时匹配当前组成员。默认跳过离线终端，勾选补执行后最近一次计划可在 24 小时内执行。明确失败的任务可重试 0–3 次，任务队列显示执行结果。删除计划同时取消排队任务。

「远程唤醒」由中心向本地 IPv4 广播地址的 UDP 9 端口发送 Wake-on-LAN 数据包。优先使用终端上报的物理有线网卡地址，要求固件和网卡开启唤醒且广播可达。发送结果与后续上线状态分别查看。

### 用户、审计与备份

初始中心账号为超级管理员。在「用户与权限」添加账号或重置密码和角色。重置与删除会使该账号的旧会话失效。

| 角色 | 管理范围 |
| --- | --- |
| 超级管理员 | 全部设备、账号、审计和数据库备份 |
| 运维管理员 | 全部设备、分组、模板、策略、计划、升级和远程操作 |
| 普通管理员 | 一个指定分组内的终端配置、远程操作、监控和告警处理 |
| 只读用户 | 查看终端、任务与监控，导出设备清单 |

「备份与恢复」可导出 Excel 兼容的 UTF-8 CSV。勾选设备后下载配置 JSON，按设备 ID 批量恢复时会覆盖桌面、启动设置与权限。一次最多导入 500 台、500 KiB，较大备份需拆分。版本冲突会在任务中提示。「操作日志」支持按操作人、操作或目标检索最近 300 条记录，并可导出全部日志。

超级管理员可下载 SQLite 一致性快照。恢复中心数据库时先停止中心并备份整个私有状态目录，在新的私有状态目录中将快照命名为 `config.db`，按需复制 `release.pub`，再使用新路径启动中心。恢复前核对计划和待执行任务，快照也会恢复当时的账号及设备授权。

### 签名升级与回退

GitHub Releases 提供的 `.tar.gz` 用于独立安装。管理中心批量升级需要使用自己的签名密钥将它封装为 `.thinos`。

构建时为每次发布设置唯一的 `THINOS_VERSION`，默认值为 `0.1-dev`，CI 使用提交 SHA。使用安装了 Python cryptography 的离线签名机，在已创建的私有目录中生成一次 Ed25519 密钥，再签署 `deploy/package.py` 生成的应用包。

```sh
python3 -I deploy/update.py keygen ../signing
python3 -I deploy/update.py sign ../signing/release.key ../release/ThinOS-linux-amd64.tar.gz ../release/ThinOS-linux.thinos
```

私钥留在签名机。将二进制 `release.pub` 分发到中心和各终端的状态目录。专用终端还需由 root 安装同一公钥到 `/etc/thinos-release.pub`，仅 root 可写。中心和终端均校验签名，安装器解包前再次验签。

在「系统升级」上传 `.thinos` 文件（最大 256 MiB），选择批次大小和间隔。每批自计划时间起有效 24 小时。独立应用需通过 `deploy/start` 启动桌面，运行账户需可写安装目录的上级目录。专用终端由 `thinos-update.path` 触发安装。升级会重启应用，要求 Linux 文件系统支持 `renameat2` 原子交换。

安装器最多检查 45 次，连续 3 次确认本机 8765 端口报告目标版本且桌面有近期心跳后判定成功。启动检查失败时尝试换回旧版并重启。升级成功后旧版位于安装目录同级的 `.ThinOS-linux-previous-*/candidate`。配置数据库独立保存，回退只切换应用目录。若断电导致结果未知，请核对运行版本、备份目录与服务状态。

## 独立应用停止及回滚

预览及回滚需要 Debian 的 util-linux（flock）。在本地结束当前会话后退出窗口，纯服务模式按 Ctrl+C。停用解压版：`sh deploy/ROLLBACK.sh`。
它只把解压目录重命名为 ThinOS-linux.disabled，保留用户数据，不卸载系统包。
恢复时从上级目录运行 `mv -T -n ThinOS-linux.disabled ThinOS-linux`。备份私有配置时先停服务，再复制整个状态目录并保留权限。

## 常见问题

| 现象 | 如何排查 |
| --- | --- |
| 下载的文件无法直接启动 | 在 Releases 的 Assets 里核对文件名。ISO 需要写入启动介质，`.tar.gz` 需要在 amd64 Linux 上校验并解压。若校验失败，重新下载同一版本的文件和校验清单。 |
| 启动提示端口冲突 | 用 `ss -ltnp 'sport = :8765'` 检查。图形桌面已经启动本机服务，使用现有服务即可。 |
| RDP 登录失败 | 核对 Windows 远程桌面权限、用户名与域、端口、NLA 和证书信任。管理员密码用于管理 ThinOS，连接时输入 Windows 账户密码。 |
| Moonlight 找不到主机或黑屏 | 手填主机 IPv4，确认 Sunshine 正在运行且能捕获活动桌面。先试 H.264、720p、SDR 和软件解码，再用 `vainfo` 检查硬解支持。 |
| 手机已配对但离线 | 在手机无线调试主页重新读取连接端口。USB 模式先解锁手机并确认授权，在解压目录执行 `./android/adb devices -l` 检查状态。 |
| 远程看不到打印机、串口或摄像头 | 检查本机识别、终端安全策略、该桌面的重定向选项和服务端策略。先断开占用设备的其他会话，再重新连接。 |
| 终端显示「等待桌面」 | 配置服务已联网，检查 Qt 桌面是否在运行。专用模式可查看 `journalctl -u thinos.service -b`，并检查 tty1 会话。 |
| 开机进入安全模式 | 管理员打开「系统保护」，检查故障记录与可用空间，核对偏好备份，必要时执行「一键修复」。连续健康运行 60 秒后再重启桌面。 |

## 源码构建

### 在 Debian 13 amd64 构建应用包和 ISO

以下命令在仓库根目录的 Bash 中执行。准备 Git、Go 1.24+、Node.js 22.12+ 和 npm，使用新的输出目录。完整构建环境和发布步骤见 [GitHub Actions 工作流](.github/workflows/iso.yml)。

```bash
set -euo pipefail
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  ca-certificates curl git golang-go python3 python3-cryptography xorriso dpkg-dev \
  meson ninja-build patch libsdl3-dev libusb-1.0-0-dev libdrm-dev \
  libavformat-dev libswresample-dev build-essential cmake pkg-config \
  libsdl2-dev libva-dev libavcodec-dev libavutil-dev libswscale-dev \
  libopus-dev libssl-dev libcurl4-openssl-dev libtinyxml2-dev

mkdir release
(
  cd server
  go test ./...
  CGO_ENABLED=0 go build -buildvcs=false -trimpath -ldflags="-s -w" -o ../release/thinosd .
)
(
  cd web
  npm ci
  node --test
  npm run build
)
python3 -I -B tests/release.py -v
python3 -I -B tests/image.py -v
python3 -I -B tests/update.py -v
curl -fL --retry 3 -o release/MoonlightSrc.tar.gz \
  https://github.com/moonlight-stream/moonlight-qt/releases/download/v6.2.0/MoonlightSrc-6.2.0.tar.gz
sh deploy/build-stream.sh release
sh deploy/build-scrcpy.sh release
THINOS_VERSION="$(git rev-parse HEAD)" python3 -I -B deploy/package.py release
(cd release && sha256sum -c SHA256SUMS)
```

只需应用包时可在这里结束。串流引擎脚本会校验上游源码并执行 CTest，Scrcpy 构建会应用横竖屏适配补丁。打包器还会获取并校验匹配版本的 ADB 与 Scrcpy 服务端。分发自定义构建时应为每次发布指定唯一的 `THINOS_VERSION`。

制作网络安装镜像时，继续在同一目录执行以下命令。构建器核验 Debian 基础镜像、应用包、引导记录和写入后的安装文件。

```bash
base=debian-13.8.0-amd64-netinst.iso
mirror=https://cdimage.debian.org
curl -fL --retry 3 -o "$base" "$mirror/debian-cd/current/amd64/iso-cd/$base" ||
  curl -fL --retry 3 -o "$base" "$mirror/cdimage/archive/13.8.0/amd64/iso-cd/$base"
python3 -I -B deploy/image.py "$base" release
(cd release && sha256sum -c ThinOS-13.8-amd64-netinst.iso.sha256)
```

制作离线版请在可访问 Debian 13 软件源的 amd64 构建环境执行以下命令。

```sh
python3 -I -B deploy/image.py "$base" release --offline
(cd release && sha256sum -c ThinOS-13.8-amd64-offline.iso.sha256)
```

### 用虚拟机验收离线安装

在启用了 KVM 的 Linux amd64 主机上，安装 `qemu-system-x86 xorriso cpio python3-pil openssl`，确保当前用户可以访问 `/dev/kvm`，从仓库根目录执行以下命令。

```sh
(cd release && sha256sum -c ThinOS-13.8-amd64-offline.iso.sha256)
/usr/bin/python3 -u tests/offline_vm.py release/ThinOS-13.8-amd64-offline.iso
```

测试使用 3 GiB 内存、16 GiB 临时空盘和无网卡的虚拟机。脚本从 ISO 提取安装内核和图形安装环境，向临时副本注入测试账户及分区应答，挂载原始 ISO 读取软件包。随后移除介质，从虚拟硬盘启动，检查标志、进度条变化和桌面画面。截图保存在 `evidence/`，GitHub Actions 在发布前执行同一测试并上传 `offline-boot`。安装菜单选择、实际显卡切换和加密卷解锁需另行验证。

### 在 Windows 验证桌面和管理端

使用 Git Bash、Go 1.24+、Node.js 22.12+、Python 3.13、PySide6、cryptography、Playwright 与 Chrome。联调脚本使用临时状态目录和测试设备。

```bash
set -e
mkdir -p ../release
(cd server && go test ./... && go build -o ../../release/thinosd.exe .)
(cd web && npm ci && node --test && npm run build)
QT_QPA_PLATFORM=offscreen python -I -B -X utf8 -m unittest discover -s desktop
python -I -B -X utf8 tests/sync.py ../release/thinosd.exe ../release
python -I -B -X utf8 tests/fleet.py ../release/thinosd.exe
python -I -B -X utf8 tests/operations.py ../release/thinosd.exe
```
