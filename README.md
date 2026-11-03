# LAFVIN 2.0 inch LCD HAT

版本 **0.1.7**。适用于 ST7789P3、240 × 320 SPI LCD，提供系统桌面、摇杆虚拟鼠标、按键／RGB 和独立贪吃蛇示例。

新安装默认保存 **24 MHz SPI、缩放 0.8、桌面逆时针 90°**，横屏物理尺寸为 320 × 240，逻辑桌面为 400 × 300。重启后自动沿用。

## 准备

- 支持机型：Raspberry Pi Zero 2 W、Pi 3B+、Pi 4B、Pi 5。
- 使用 Raspberry Pi OS Bookworm／Trixie；桌面功能需要 labwc／Wayland。64 位作为首轮基线，具体镜像组合、32 位和持续运行分别验证。
- 断电安装 HAT，核对排针方向。准备可用的网络、sudo 权限和 SSH。
- 以实际桌面用户登录。需要开机自动进入桌面时，使用系统配置启用桌面自动登录。

Lite 系统会跳过桌面旋转配置；本安装器不会额外安装完整桌面。所有命令均在包含 `install.py` 的项目根目录执行。

2026-11-03 已确认以下四款机型使用当前代码正常，发布默认值保持 24 MHz 与 0.8 缩放：

| 机型 | 实机反馈 |
| --- | --- |
| Raspberry Pi Zero 2 W | 通过 |
| Raspberry Pi 3B+ | 通过 |
| Raspberry Pi 4B | 通过 |
| Raspberry Pi 5 | 通过 |

上述结果为整体使用测试反馈，不代表已逐一覆盖所有系统镜像、32 位系统或长期运行场景。

## 安装

克隆或下载本项目后，进入项目根目录。退出旧的输入／鼠标测试，然后运行：

```bash
python3 install.py
```

安装器自动识别型号、系统和用户空间位数，通过 sudo 配置依赖、LCD、权限和开机服务。确认安装成功后重启：

```bash
sudo reboot
```

进入桌面后，LCD 应自动横屏，摇杆移动光标。安装器自动配置 SPI，无需另行手动开启。项目只新增 `lafvin-lcd-hat.service` 一个服务。

已有安装会保留频率和缩放。需要统一为当前默认值时执行：

```bash
python3 install.py --spi-hz 24000000 --desktop-scale 0.8
```

成功后重启。安装前只查看环境可执行 `python3 install.py --check`。

## 暂时不用 HAT：恢复普通桌面

保存桌面工作、退出游戏，以实际桌面用户从 SSH 执行：

```bash
sudo lafvin-lcd-hat mode normal
sudo reboot
```

普通模式停用鼠标／RGB 服务，并在下次启动时禁用 LCD 输出和小屏桌面规则；HDMI 和 VNC 使用系统原有设置。软件及 HAT 参数保留，项目更新也会保留普通模式。此功能不自动创建 VNC 虚拟屏幕。

恢复 HAT：关机断电装好板子，开机后执行以下命令，成功后重启：

```bash
sudo lafvin-lcd-hat mode hat
sudo reboot
```

模式切换保留已保存的频率、缩放和旋转；原默认设置为 24 MHz、0.8、逆时针 90°。命令不会自动重启。尚未更新已部署命令时，可在新版项目目录使用 `sudo python3 hatctl.py mode normal`／`sudo python3 hatctl.py mode hat`。完整步骤及验证方法见[模式切换](docs/usage.md#hat-模式与普通模式)。

## 桌面控制

| 输入 | 默认行为 |
| --- | --- |
| 摇杆四向／斜向 | 移动光标；同方向长按逐渐加速 |
| A／摇杆中键 | 鼠标左键 |
| B | 鼠标右键 |
| C | 鼠标中键 |
| D／SW5 | 各自触发 RGB 红色，不退出服务 |

RGB：静置熄灭，移动蓝色，鼠标按钮绿色，D／SW5 红色。完整设置、GPIO 引脚和更新／卸载见[使用说明](docs/usage.md)。

## 贪吃蛇

从 **SSH 或文字控制台** 运行，先保存桌面工作：

```bash
sudo python3 games/snake.py --check
sudo python3 games/snake.py
```

游戏临时暂停桌面和鼠标服务，直接在 LCD 显示。A／中键开始，B 暂停，C 重开，D 退出并恢复原服务。返回时重新进入桌面，已关闭应用的现场不会恢复。

游戏无需单独安装，也不创建游戏服务。后台运行和异常恢复见[游戏说明](docs/snake.md)。

## 不再使用 HAT：卸载项目

先退出游戏并保存桌面工作。在新版项目目录执行：

```bash
python3 uninstall.py
```

确认卸载成功后执行 `sudo reboot`。脚本恢复项目修改的显示配置，删除项目服务、命令、部署程序、项目配置、可验证的备份和运行报告。专用账号仅在有本项目创建记录且检查通过时删除；旧安装无法确认归属的账号和未知文件会保留并列出。

此操作会删除用户修改过的项目配置，需保留时先另存 `/etc/lb020/`。只预览清理范围：`sudo python3 uninstall.py --check`。系统共享依赖包、克隆的源码目录及系统日志保留；卸载不会回退系统更新。临时停用仍使用前面的模式切换。更多说明见[卸载](docs/usage.md#卸载)。

## 自定义开发

从[按键／RGB 开发指南](docs/development.md)和 `examples/buttons_rgb.py` 开始：先停止正式外设服务，再用独立 Python 文件读取按键并执行自己的动作。改变 RGB、菜单或游戏逻辑只需少量 Python 代码。键盘按键／快捷键映射需要新增虚拟键盘处理，当前尚不能通过 `runtime.json` 直接配置。

## 查看状态与排查

```bash
lafvin-lcd-hat status
sudo journalctl -u lafvin-lcd-hat -b --no-pager -n 80
```

只读环境报告：

```bash
mkdir -p validation/local
python3 scripts/desktop_preflight.py > validation/local/desktop.json
```

报告保存在本机，默认不提交到 Git。问题处理见[故障排查](docs/troubleshooting.md)。

## 项目内容

| 目录／入口 | 用途 |
| --- | --- |
| `install.py`、`install.sh`、`uninstall.py` | 安装、更新与卸载 |
| `hatctl.py`、`lb020/` | 输入、鼠标、RGB、显示配置及运行模块 |
| `config/` | 板级配置、运行参数、固件和服务配置 |
| `games/` | 独立贪吃蛇示例 |
| `examples/` | 用户自定义开发的最小按键／RGB 示例 |
| `scripts/` | 两个只读环境采集入口 |
| `docs/` | 使用、游戏和排查说明 |
| `tests/` | 当前功能的离线回归检查 |

离线检查不操作真实 GPIO 或服务：

```bash
python3 -m unittest discover -s tests
```

当前版本通过 159 项离线检查，覆盖模式切换、卸载、失败恢复及更新兼容；并收到上述四款机型整体使用正常的实机反馈。无屏 VNC 还取决于系统的 VNC 服务与虚拟输出配置，见[故障排查](docs/troubleshooting.md)。

此目录可独立作为项目根目录，不依赖原开发工程中的文件。服务名为 `lafvin-lcd-hat.service`，用户命令为 `lafvin-lcd-hat`。安装器会迁移本项目原来的 `lb020.service` 与旧命令；内部 Python 模块、服务账号和已有系统数据路径保留兼容标识。

许可证：待项目方确定。
