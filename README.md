# Codex RC

**English** | [简体中文](README.zh-CN.md)

Codex RC lets you follow a Codex task on a CM0 or T-Display-K230 while it runs on your computer.
Pair the board over Wi-Fi to browse desktop projects, send follow-up instructions and review approvals.
The board and the SDL2 desktop simulator use the same C++17 interface built with LILYGO UI AppKit and LVGL.
Codex RC works with tasks on the paired development computer. Cloud chats and tasks on other hosts use their respective services.

## Preview

| Wi-Fi pairing | Command approval |
| --- | --- |
| <img src="assets/previews/pairing.png" alt="Four-digit pairing form in landscape" width="500"> | <img src="assets/previews/preview1.png" alt="Command and working directory awaiting approval in portrait" width="200"> |

## Features

### Pair with a Code

1. **Install and start the host.** On the computer that runs Codex, make sure Python 3.9+ is available and use the same OS user as the desktop app. From the `codex-rc` repository, ask the Codex agent to run `sh host/start-bridge.sh`, or run it yourself. On Windows, ask the agent to run `host/start-bridge.bat`, or open it directly. These headless entry points install missing host helpers, start or reuse the Codex App Server, check the bridge and start the pairing service. They print `CODEX_RC_BRIDGE_READY` after the host is ready. To open the desktop app as part of setup, run `sh host/start.sh` on macOS or Linux, or use [start-windows.bat](host/start-windows.bat) on Windows.
2. **Install the board app.** Copy the `.deb` for your board to the device. From the directory containing it, run `sudo apt install ./lilygo-ui-codex-rc_0.3.0_arm64.deb` on CM0, or `sudo apt install ./lilygo-ui-codex-rc_0.3.0_riscv64.deb` on K230 Debian. Use the filename for the version you have. APT installs the required Python packages from the configured repositories.
3. **Get a code on the host.** Connect the board and computer to the same Wi-Fi. Run `~/.local/bin/codex-rc pair` on macOS or Linux. In Windows Command Prompt, run `"%LOCALAPPDATA%\LilyGo\CodexRC\bin\codex-rc.cmd" pair`. The command prints a four-digit code and the host's LAN address. The board's **Install the Codex RC host** panel shows the setup command and the **Get a pairing code** panel shows the pairing command for the selected OS.
4. **Connect on the board.** Open **Codex RC**, enter all four digits including any leading zero, then tap **Pair and connect**, press Enter or tap the keypad checkmark. The code lasts five minutes and authorizes one device. A new code replaces the previous one.
5. **Reconnect.** On subsequent launches the board uses its saved credential. If the host was offline, tap **Reconnect** once it is back. If discovery fails or several hosts appear, enter the IPv4 address and port printed by the host under **Connection options**, then pair or reconnect.

The pairing service advertises over Bonjour/mDNS and listens on the selected LAN interface on TCP port `41783` by default. SPAKE2 binds the one-time code to the host's TLS certificate. Each code allows up to five attempts. The board pins the certificate for future connections. To manage multiple boards, run `codex-rc pair devices` on the host. `codex-rc pair revoke DEVICE_ID` disconnects that board and revokes its credential.

Run `codex-rc --help` for host commands. `codex-rc pair start` and `codex-rc pair stop` control the pairing service. `codex-rc bridge --check` checks the connection to the shared App Server. If the install directory is outside your `PATH`, use the full path shown in step 3.

For a headless host or an AI agent, run `sh host/start-bridge.sh`. On Windows use [start-bridge.bat](host/start-bridge.bat) or [start-bridge.ps1](host/start-bridge.ps1). The entry point installs missing helpers before it starts or reuses the App Server, checks the bridge and starts the pairing service. Exit status `0` and `CODEX_RC_BRIDGE_READY` indicate readiness. When updating the board app, also update the host helpers so approval details and connection errors appear in English. Run `sh host/install.sh` or open [install.cmd](host/install.cmd), then restart the pairing service.

A fresh install creates one launcher, `codex-rc` (`codex-rc.cmd` on Windows). Upgrades preserve existing `codex-rc-pair`, `codex-rc-bridge` and `agent-rc-*` launchers. For an older SSH client that needs those names on a fresh host, pass `--legacy-launchers` to the installer.

When upgrading from Agent RC, run `agent-rc-pair stop` on the host before starting Codex RC. The board package replaces `lilygo-ui-agent-rc`, and both sides reuse their pairing records and host certificate. Existing `AGENT_RC_` settings still work. Use the `CODEX_RC_` prefix for new settings. The older [macOS launcher](host/open-desktop-macos.sh) forwards to `host/start.sh`.

### Use Both Devices

- **Desktop projects** follow the desktop's names and order, including empty projects and tasks outside a project. The bridge reads older desktop project assignments to keep historical tasks in place. You can page through a project's tasks or create one. After the board's first message is saved, the host opens the task in the desktop app using a session link. The opening words supply the default title.
- **Pending tasks** appear under **Needs attention** on the home screen across projects. Open a task to see recent messages, command output and live progress. The board shows up to 16 messages and the last 1,800 characters of each.
- **Task controls** let you send the next instruction with **Send**, add a follow-up to a running turn with **Steer**, or interrupt it with **Stop**. Opening a historical task reads its saved messages. Sending attempts to resume it. If another Codex process holds write access, the board keeps your draft. Reopen the task after the other process releases it.
- **Pinyin input** works with the physical and on-screen keyboards. Install the optional offline dictionary on the board (`sudo apt install ./lilygo-ui-pinyin_0.1.0_all.deb`). Tap the task input, press and release Shift or tap **EN / 中**, type `nihao`, then press Space or tap **你好** before sending. Set the default in **Settings → Keyboard → Chinese Pinyin**.
- **Approval cards** show the command, working directory, reason or requested permissions. The host determines which decisions are available, including **Allow once**, **Allow this turn**, **Deny**, or **Deny and stop**. Handle requests that need more context on the computer. Resolving a request on either device clears the card on the board.

To check the connection, open the same task on both devices and review a pending approval. Both should show the same result. After a disconnect, reopen the task to see outstanding approvals and check its progress before resending an instruction.

## Development Environment

Run build commands from the `codex-rc` repository root. The package version and architecture mappings are in [lpm.toml](lpm.toml), and the simulator and device build settings are in [CMakePresets.json](CMakePresets.json).

### Get the Source

From the LILYGO-UI workspace, run `cd codex-rc`. In the application checkout, initialize the pinned AppKit submodule and its bundled LVGL sources.

```sh
git submodule update --init --recursive
```

### Host Dependencies

The simulator needs a C++17 toolchain, Make, CMake 3.21+ with CTest and CPack, `pkg-config`, `patch`, SDL2, FreeType and json-c. LPM requires Python 3.11+. Running just the host pairing service requires Python 3.9+ and a Codex executable with App Server support.

#### Debian 12 / Ubuntu 24.04 or Later

```sh
sudo apt update
sudo apt install build-essential cmake git pkg-config patch libsdl2-dev \
  libfreetype6-dev libjson-c-dev python3 python3-venv python3-pip
```

#### macOS

Install the Xcode Command Line Tools if needed, then the build dependencies with Homebrew.

```sh
xcode-select --install
brew install git cmake pkg-config patch sdl2 freetype json-c python
```

#### LPM

CMake uses `lpm metadata --format cmake` at configure time. Install LPM in a project-local environment with Python 3.11+.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install "git+https://github.com/LILYGO-UI/lpm.git"
lpm metadata --format cmake
```

Activate `.venv` again in each new shell to use `lpm`. CMake also accepts `-DLPM_EXECUTABLE=/absolute/path/to/lpm`.

### Device Cross Compiler

Install the tools for the board you are packaging for. The target sysroot must contain the headers and libraries for json-c, FreeType and DRM.

| Target | Debian / Ubuntu host | macOS host |
| --- | --- | --- |
| CM0 (`arm64`) | `sudo apt install gcc-aarch64-linux-gnu g++-aarch64-linux-gnu dpkg-dev` | `brew install aarch64-unknown-linux-gnu dpkg` on Apple Silicon |
| K230 Debian (`riscv64`) | `sudo apt install gcc-riscv64-linux-gnu g++-riscv64-linux-gnu dpkg-dev` | `brew install llvm lld dpkg` |

## Build and Test

### Desktop Simulator

Run the simulator in a graphical desktop session.

```sh
lpm start --foreground
```

For Wi-Fi pairing the simulator uses the Python environment created by `sh host/install.sh`. To select another interpreter with the [pairing dependencies](host/pair-requirements.txt), set `CODEX_RC_PAIR_PYTHON` to its absolute path. To try Pinyin, set `LILYGO_UI_PINYIN_DICTIONARY` to the absolute path of the dictionary project's `pinyin-v1.tsv`.

### Tests

```sh
lpm test
```

| CTest name | Coverage |
| --- | --- |
| `codex-rc-core` | Host and pairing-code validation, command encoding and state decoding |
| `codex-rc-host-cli` | Host command dispatch, fresh installation and legacy launchers |
| `codex-rc-bridge` | Project membership, task history, turn ownership and approval decisions |
| `codex-rc-pinyin` | Keyboard composition and candidate selection in the task input |
| `codex-rc-render-portrait`, `codex-rc-render-landscape`, `codex-rc-render-compact` | UI interactions at 568 × 1232, 1232 × 568 and 320 × 480 respectively |

After UI changes, inspect the `codex-rc-*.ppm` snapshots in `build/host-simulator/`. To configure, build and run CTest directly, use the host preset.

```sh
cmake --preset host-simulator
cmake --build --preset host-simulator --parallel
ctest --preset host-simulator
```

Two additional checks use the host helpers' Python environment. On macOS or Linux with the default installation path, run the following from the application checkout.

```sh
sh host/install.sh
~/.local/share/lilygo-codex-rc/venv/bin/python -B tests/test_pairing.py
~/.local/share/lilygo-codex-rc/venv/bin/python -B tests/live_smoke.py --paired
```

The pairing test covers one-time codes, certificate pinning, reconnection and revocation. The smoke test connects two clients to a real Codex App Server with a loopback model fixture and a temporary workspace and profile. Set `CODEX_RC_TEST_CODEX` to select a specific Codex binary. Earlier project checks covered CLI `0.156.0` and desktop-bundled `0.171.0-alpha.13`.

### CM0 Device Build

```sh
lpm pack --arch arm64
```

The `cm0-cross` Release preset downloads CM0 BSP `0.1.0` on first configure, verifies its SHA-256 and caches the sysroot in `.cache/cm0-bsp/0.1.0/sysroot`. To change the cache location, configure with `-DCM0_BSP_CACHE_DIR=/path/to/cache`. CPack writes the ARM64 `.deb` to `dist/`. It includes the board app, pairing helper and launcher entry. Runtime dependencies include `lilygo-ui-appkit-dev` 0.1.0 or later, json-c and the Python pairing libraries.

For a direct build, run the same preset through CMake and CPack.

```sh
cmake --preset cm0-cross
cmake --build --preset cm0-cross --parallel
cpack --config build/cm0-cross/CPackConfig.cmake -B dist
```

### Troubleshooting

| Symptom | What to check |
| --- | --- |
| The board cannot discover the host | Check the Wi-Fi and allow the pairing service through the host's LAN firewall. Enter the printed address in **Connection options**. To switch interfaces, run `codex-rc pair stop` then `codex-rc pair --bind HOST_LAN_IP`. |
| History is visible but live approvals do not arrive | Start the desktop and bridge with the same user, `CODEX_HOME` and App Server. On Windows with an existing local WebSocket endpoint, set `CODEX_RC_APP_SERVER_URL` to its address, e.g. `ws://127.0.0.1:<port>/rpc`, before starting. |
| The startup script cannot find Codex or opens the wrong UI | Set `CODEX_RC_CODEX_CLI` to the Codex executable. On Linux use `CODEX_RC_OPEN_DESKTOP=1` to open the desktop after startup, or use `CODEX_RC_SKIP_DESKTOP=1` to run only the services. |
| An existing setup uses SSH | Open **Connection options → Use SSH** and enter the configured SSH alias or `user@host`. The legacy `CODEX_RC_HOST` setting and the simulator's `CODEX_RC_LOCAL_BRIDGE` override are supported. |
| CMake cannot find LPM, AppKit or json-c | Activate `.venv`, initialize the submodule and install the development libraries. For a device build, check the target sysroot for `json-c/json.h` and `libjson-c`. |

## Documentation

| Guide | Contents |
| --- | --- |
| [Application template overview](docs/00-overview.md) (Chinese) | AppKit integration, metadata, build layout and packaging conventions |
| [UI development guidelines](docs/01-user-interface.md) (Chinese) | Responsive layout, keyboard and text rendering, widget lifetime and visual checks |
| [Host bridge instructions](AGENTS.md) | Headless startup and the readiness check |

## Acknowledgments

LILYGO UI AppKit and LVGL provide the board interface, and SDL2 provides the simulator display. The host and board use websockets, spake2 and zeroconf for pairing and discovery.

## K230 Debian packages

```sh
lpm pack --arch riscv64
```

The `k230-debian` preset verifies the pinned `LILYGO-UI/canaan-gen` BSP by SHA-256 and reuses `.cache/k230-bsp/20261116T104343Z/sysroot` on later builds. The `riscv64` Debian package appears in `dist/`. Run `lpm set-target k230` once to make this the default for `lpm pack`.

To use your own Debian sysroot, set `LILYGO_UI_DEBIAN_SYSROOT` before the first configure, or pass `-DLILYGO_UI_DEBIAN_SYSROOT=/path/to/sysroot` to CMake. The equivalent packaging commands are below. The separate `k230-cross` preset builds for Buildroot.

```sh
cmake --preset k230-debian
cmake --build --preset k230-debian --parallel
cpack --config build/k230-debian/CPackConfig.cmake -B dist
```
