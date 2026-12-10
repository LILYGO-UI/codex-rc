# Codex RC

[English](README.md) | **简体中文**

Codex RC 是 Codex 桌面端的遥控器。用 CM0 或 T-Display-K230 通过 Wi-Fi 与主机配对，就能在板端打开桌面上的项目、查看任务进度、追加指令和处理审批。
板端和 SDL2 桌面模拟器共用基于 C++17、LILYGO UI AppKit 和 LVGL 的界面。
任务在已配对的开发机上运行。ChatGPT 云端聊天和其他主机上的任务需使用各自的服务。

## 预览

| Wi-Fi 配对 | 命令审批 |
| --- | --- |
| <img src="assets/previews/pairing.png" alt="横屏下的四位配对码输入界面" width="500"> | <img src="assets/previews/preview1.png" alt="竖屏下等待审批的命令和工作目录" width="200"> |

## 功能

### 用配对码连接

1. **安装并启动主机。** 确认运行 Codex 的电脑已安装 Python 3.9 或更高版本，并使用与桌面应用相同的系统用户。在 `codex-rc` 仓库根目录，请 Codex agent 运行 `sh host/start-bridge.sh`，也可以手动运行。Windows 用户请让 agent 运行 `host/start-bridge.bat`，或直接双击该文件。无界面入口会安装缺少的主机连接程序，启动或复用 Codex App Server，检查桥接连接并启动配对服务。主机就绪后会输出 `CODEX_RC_BRIDGE_READY`。如果希望设置时同时打开桌面应用，macOS 或 Linux 运行 `sh host/start.sh`，Windows 使用 [start-windows.bat](host/start-windows.bat)。
2. **安装板端应用。** 将对应架构的 `.deb` 复制到设备，在软件包所在目录运行安装命令。CM0 使用 `sudo apt install ./lilygo-ui-codex-rc_0.3.0_arm64.deb`，K230 Debian 使用 `sudo apt install ./lilygo-ui-codex-rc_0.3.0_riscv64.deb`。版本号请按实际文件名调整。APT 会从已配置的软件源安装所需的 Python 依赖。
3. **在主机上获取配对码。** 将主机和板子连到同一 Wi-Fi。macOS 或 Linux 运行 `~/.local/bin/codex-rc pair`，Windows 在命令提示符中运行 `"%LOCALAPPDATA%\LilyGo\CodexRC\bin\codex-rc.cmd" pair`。命令会显示四位配对码和主机的局域网地址。板端的 **Install the Codex RC host** 面板会显示安装命令，**Get a pairing code** 面板可以切换操作系统并显示取码命令。
4. **在板端连接。** 打开 **Codex RC**，输入全部四位数字，保留开头的 `0`。点 **Pair and connect**、按回车或点数字键盘的对勾均可提交。配对码五分钟内有效，成功配对一次后失效。获取新码会替换旧码。
5. **下次重连。** 再次打开应用时，板端会用已保存的设备凭据自动连接。若主机先前离线，等它上线后点 **Reconnect**。若自动发现失败或出现多台主机，在 **Connection options** 中填入目标主机显示的 IPv4 地址和端口，再执行配对或重连。

配对服务通过 Bonjour/mDNS 发布，并监听所选局域网接口，默认使用 TCP 端口 `41783`。双方通过 SPAKE2 验证一次性码并绑定主机 TLS 证书，每个配对码最多允许五次尝试。重连时板端核对已保存的证书指纹。主机可以授权多台板子，用 `codex-rc pair devices` 查看设备，用 `codex-rc pair revoke 设备ID` 撤销授权并断开该设备。

运行 `codex-rc --help` 查看主机命令。`codex-rc pair start` 和 `codex-rc pair stop` 用于启动和停止配对服务，`codex-rc bridge --check` 检查与共享 App Server 的连接。如果安装目录不在 `PATH` 中，请使用第 3 步里的完整命令路径。

如需在无图形界面的主机或 AI agent 中启动服务，运行 `sh host/start-bridge.sh`。Windows 使用 [start-bridge.bat](host/start-bridge.bat) 或 [start-bridge.ps1](host/start-bridge.ps1)。入口会先安装缺少的主机连接程序，再启动或复用 App Server、检查桥接连接并启动配对服务。输出 `CODEX_RC_BRIDGE_READY` 且退出码为 `0` 表示服务就绪。更新板端应用时，同步更新主机连接程序并重启配对服务，审批详情和连接错误也会显示为英文。macOS 或 Linux 运行 `sh host/install.sh`，Windows 使用 [install.cmd](host/install.cmd)。

全新安装只创建一个命令 `codex-rc`（Windows 为 `codex-rc.cmd`）。升级会保留已有的 `codex-rc-pair`、`codex-rc-bridge` 和 `agent-rc-*` 入口。旧版板端若要通过 SSH 连接全新安装的主机，可给安装脚本加上 `--legacy-launchers` 参数。

从 Agent RC 升级时，先在主机运行 `agent-rc-pair stop`，再启动 Codex RC。板端新包会替换 `lilygo-ui-agent-rc`。两端继续使用已有的配对记录和主机证书。已有的 `AGENT_RC_` 环境变量仍可使用，新设置使用 `CODEX_RC_` 前缀。旧版 [macOS 启动脚本](host/open-desktop-macos.sh) 会转到 `host/start.sh`。

### 在两端使用

- **桌面项目**按桌面端的名称和顺序显示，包括空项目和未归入项目的任务。主机桥接程序会只读合并旧版项目归属，保留历史任务的位置。选定项目后可翻页或创建任务。板端发出的首条指令保存后，主机会通过会话链接在桌面打开该任务，并以指令开头作为默认标题。
- **Needs attention** 位于首页顶部，跨项目显示等待审批或输入的任务。打开任务可查看最近几轮消息、命令输出和实时进展。板端最多显示 16 条消息，每条保留最近 1800 个字符。
- **Send**、**Steer** 和 **Stop** 分别用于开始下一轮、向运行中的任务补充指令和中断当前轮次。打开历史任务时只读取已保存的消息，点 **Send** 才尝试恢复对话。若其他 Codex 进程占用写入权，板端会保留草稿。对方释放后，返回列表重新打开任务即可继续。
- **拼音输入**支持实体键盘和屏幕键盘。在板端安装可选离线词库（`sudo apt install ./lilygo-ui-pinyin_0.1.0_all.deb`），点任务中的 **Message Codex** 输入框，单按 Shift 或点「EN / 中」切换语言。输入 `nihao`，按空格或点候选「你好」，再点 **Send** 或 **Steer**。默认语言在 **Settings → Keyboard → Chinese Pinyin** 中设置。
- **审批卡**显示命令、工作目录、原因或所申请的权限，并按主机提供的选项显示 **Allow once**、**Allow this turn**、**Deny** 或 **Deny and stop**。需要桌面交互、内容显示不全或授权范围超出本次操作时，请在电脑上处理。任一端完成审批后，板端卡片会消失。

首次联调时，在电脑和板端打开同一个任务，处理一项待审批请求，确认两端出现相同的执行结果。断线后重新连接并打开任务，即可查看尚未处理的审批。若发送后断线，请先查看任务进展，再决定是否重发。

## 开发环境搭建

构建命令均在 `codex-rc` 仓库根目录执行。软件包版本和架构映射见 [lpm.toml](lpm.toml)，模拟器和设备的构建预设见 [CMakePresets.json](CMakePresets.json)。

### 获取源码

从 LILYGO-UI 工作区运行 `cd codex-rc` 进入应用仓库，再初始化锁定版本的 AppKit 子模块。AppKit 自带 LVGL 源码。

```sh
git submodule update --init --recursive
```

### 主机依赖

构建模拟器需要支持 C++17 的工具链、Make、CMake 3.21 或更高版本（含 CTest 和 CPack）、`pkg-config`、`patch`、SDL2、FreeType 和 json-c。LPM 需要 Python 3.11 或更高版本。仅运行主机配对服务时，需要 Python 3.9 或更高版本，以及支持 App Server 的 Codex 可执行文件。

#### Debian 12 / Ubuntu 24.04 或更高版本

```sh
sudo apt update
sudo apt install build-essential cmake git pkg-config patch libsdl2-dev \
  libfreetype6-dev libjson-c-dev python3 python3-venv python3-pip
```

#### macOS

按需安装 Xcode Command Line Tools，再通过 Homebrew 安装构建依赖。

```sh
xcode-select --install
brew install git cmake pkg-config patch sdl2 freetype json-c python
```

#### LPM

CMake 在配置阶段调用 `lpm metadata --format cmake`。用 Python 3.11 或更高版本在项目虚拟环境中安装 LPM。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install "git+https://github.com/LILYGO-UI/lpm.git"
lpm metadata --format cmake
```

在新终端中重新激活 `.venv` 后即可使用 `lpm`。也可在配置 CMake 时通过 `-DLPM_EXECUTABLE=/absolute/path/to/lpm` 指定已有的 LPM。

### 设备交叉编译器

按目标板选择下表中的工具。目标 sysroot 中需要有 json-c、FreeType 和 DRM 的头文件和库。

| 目标设备 | Debian / Ubuntu 构建主机 | macOS 构建主机 |
| --- | --- | --- |
| CM0（`arm64`） | `sudo apt install gcc-aarch64-linux-gnu g++-aarch64-linux-gnu dpkg-dev` | Apple Silicon 上运行 `brew install aarch64-unknown-linux-gnu dpkg` |
| K230 Debian（`riscv64`） | `sudo apt install gcc-riscv64-linux-gnu g++-riscv64-linux-gnu dpkg-dev` | `brew install llvm lld dpkg` |

## 构建与测试

### 桌面模拟器

在有图形桌面的会话中运行模拟器。

```sh
lpm start --foreground
```

通过 Wi-Fi 配对时，模拟器默认使用 `sh host/install.sh` 创建的 Python 环境。如需指定其他已安装[配对依赖](host/pair-requirements.txt)的解释器，将其绝对路径写入 `CODEX_RC_PAIR_PYTHON`。试用拼音时，将 `LILYGO_UI_PINYIN_DICTIONARY` 设为词库项目生成的 `pinyin-v1.tsv` 的绝对路径。

### 测试

```sh
lpm test
```

| CTest 测试名 | 覆盖内容 |
| --- | --- |
| `codex-rc-core` | 主机名和配对码校验、指令编码与状态解码 |
| `codex-rc-host-cli` | 主机命令分发、全新安装和旧命令兼容性 |
| `codex-rc-bridge` | 项目归属、历史任务、轮次写入权和审批决定 |
| `codex-rc-pinyin` | 任务输入框的拼音组合和候选词选择 |
| `codex-rc-render-portrait`、`codex-rc-render-landscape`、`codex-rc-render-compact` | 分别在 568 × 1232、1232 × 568 和 320 × 480 视口下验证界面交互 |

修改 UI 后，请检查 `build/host-simulator/` 下的 `codex-rc-*.ppm` 渲染图。也可以直接用主机预设配置、构建并运行 CTest。

```sh
cmake --preset host-simulator
cmake --build --preset host-simulator --parallel
ctest --preset host-simulator
```

另有两项可选测试使用主机连接程序的 Python 环境。在使用默认安装路径的 macOS 或 Linux 上，从应用仓库运行以下命令。

```sh
sh host/install.sh
~/.local/share/lilygo-codex-rc/venv/bin/python -B tests/test_pairing.py
~/.local/share/lilygo-codex-rc/venv/bin/python -B tests/live_smoke.py --paired
```

配对测试覆盖一次性码、证书绑定、重连和撤销。双端冒烟测试用两个客户端连接真实 Codex App Server，工作区和配置位于临时目录，模型响应由回环地址上的测试服务提供。可通过 `CODEX_RC_TEST_CODEX` 指定 Codex 可执行文件。项目此前验证过终端版 `0.156.0` 和桌面内置版 `0.171.0-alpha.13`。

### CM0 设备构建

```sh
lpm pack --arch arm64
```

`cm0-cross` 使用 Release 配置，首次配置时下载 CM0 BSP `0.1.0`、校验 SHA-256，并将 sysroot 缓存在 `.cache/cm0-bsp/0.1.0/sysroot`。如需更改缓存位置，配置时传入 `-DCM0_BSP_CACHE_DIR=/path/to/cache`。CPack 将 ARM64 `.deb` 输出到 `dist/`，其中包含板端应用、配对程序和启动器条目。运行依赖包括 `lilygo-ui-appkit-dev` 0.1.0 或更高版本、json-c 和 Python 配对库。

直接使用 CMake 和 CPack 时，运行同一设备预设。

```sh
cmake --preset cm0-cross
cmake --build --preset cm0-cross --parallel
cpack --config build/cm0-cross/CPackConfig.cmake -B dist
```

### 常见问题

| 现象 | 处理方法 |
| --- | --- |
| 板端找不到主机 | 检查 Wi-Fi，并允许配对服务通过主机的局域网防火墙。在 **Connection options** 中输入主机显示的地址。如需切换网卡，先运行 `codex-rc pair stop`，再运行 `codex-rc pair --bind 本机局域网IP`。 |
| 能看到历史任务，却收不到实时审批 | 用同一系统用户、同一 `CODEX_HOME` 和同一 App Server 启动桌面与桥接程序。若 Windows 使用已有的本地 WebSocket 端点，启动前将 `CODEX_RC_APP_SERVER_URL` 设为该地址，例如 `ws://127.0.0.1:<port>/rpc`。 |
| 启动脚本找不到 Codex，或打开的界面不符合预期 | 用 `CODEX_RC_CODEX_CLI` 指定 Codex 可执行文件。Linux 可设置 `CODEX_RC_OPEN_DESKTOP=1` 在服务启动后打开桌面，或设置 `CODEX_RC_SKIP_DESKTOP=1` 只启动后台服务。 |
| 已有设备使用 SSH | 打开 **Connection options → Use SSH**，填写原来的主机别名或 `user@host`。旧版 SSH 设置 `CODEX_RC_HOST` 和模拟器的 `CODEX_RC_LOCAL_BRIDGE` 仍可使用。 |
| CMake 找不到 LPM、AppKit 或 json-c | 激活 `.venv`、初始化子模块并安装开发库。交叉编译时，检查目标 sysroot 中是否有 `json-c/json.h` 和 `libjson-c`。 |

## 文档

| 指南 | 内容 |
| --- | --- |
| [应用模板总览](docs/00-overview.md) | AppKit 集成、项目元数据、构建目录和打包约定 |
| [UI 开发规范](docs/01-user-interface.md) | 响应式布局、输入与字体、控件生命周期和视觉检查 |
| [主机桥接说明](AGENTS.md)（英文） | 无界面启动入口和服务就绪检查 |

## 致谢

板端界面使用 LILYGO UI AppKit 和 LVGL，桌面模拟器使用 SDL2。主机和板端通过 websockets、spake2 和 zeroconf 实现配对与设备发现。

## K230 Debian 打包

```sh
lpm pack --arch riscv64
```

`k230-debian` 预设用 SHA-256 校验锁定版本的 `LILYGO-UI/canaan-gen` BSP，后续构建会复用 `.cache/k230-bsp/20261116T104343Z/sysroot`。生成的 `riscv64` Debian 包位于 `dist/`。运行一次 `lpm set-target k230` 后，后续可直接运行 `lpm pack`。

使用自定义 Debian sysroot 时，在首次配置前设置 `LILYGO_UI_DEBIAN_SYSROOT`，或向 CMake 传入 `-DLILYGO_UI_DEBIAN_SYSROOT=/path/to/sysroot`。以下是对应的底层打包命令。另一个 `k230-cross` 预设用于 Buildroot。

```sh
cmake --preset k230-debian
cmake --build --preset k230-debian --parallel
cpack --config build/k230-debian/CPackConfig.cmake -B dist
```
