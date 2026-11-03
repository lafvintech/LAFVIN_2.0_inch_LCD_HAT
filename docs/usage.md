# 安装后的使用与配置

版本 0.1.7。以下命令在项目根目录执行；HAT 模式下日常桌面控制随开机服务自动运行，无需再次启动 Python 程序。

## 服务与默认行为

```bash
lafvin-lcd-hat status
sudo systemctl stop lafvin-lcd-hat
sudo systemctl start lafvin-lcd-hat
```

停止服务会停止鼠标和 RGB；LCD 桌面继续由内核显示。重新启动时松开摇杆和鼠标按钮。不要同时启动两个输入程序申请同一组 GPIO。

桌面方向为逆时针 90°，缩放 0.8。摇杆前 0.35 秒保持基础速度，随后用 0.85 秒升至 3 倍；松开、换向和直斜方向互换时重置。A／中键为左键，B 为右键，C 为中键，D 与 SW5 是两个独立红灯输入。RGB 优先级为 D／SW5、鼠标按钮、方向动作。

## HAT 模式与普通模式

| 模式 | 重启后的显示 | 鼠标／RGB 开机服务 |
| --- | --- | --- |
| `hat`，安装默认 | 启用 LCD，应用已保存的缩放及旋转 | 启用 |
| `normal` | 禁用项目 LCD 输出，使用系统原有 HDMI／VNC 设置 | 停用 |

暂时不用 HAT 时无需卸载。先保存桌面工作、退出游戏，以实际桌面用户从 SSH 切换：

```bash
sudo lafvin-lcd-hat mode normal
sudo reboot
```

只有第一条成功后再重启。普通模式会立即停用鼠标／RGB 服务，显示配置在重启后生效；不会自动重启或重启图形会话。需要移除 HAT 时先关机断电。

重新使用 HAT 时：关机断电装好 HAT，开机后执行：

```bash
sudo lafvin-lcd-hat mode hat
sudo reboot
```

恢复已有的 SPI 频率和桌面缩放，安装默认值为 24 MHz 与 0.8。`hat` 命令只启用下次开机的外设服务，不立即申请 GPIO；重启后进入 HAT 桌面。

首次拉取本版本、尚未更新系统里的命令时，可直接使用新版项目目录的入口：

```bash
sudo python3 hatctl.py mode normal
# 下次恢复 HAT 时：sudo python3 hatctl.py mode hat
```

此入口要求此前已完成安装并使用 `lafvin-lcd-hat.service`。旧服务仍为 `lb020.service` 时先运行 `python3 install.py` 完成迁移。完成正式更新后，两种入口功能相同。

只预览、不修改配置或服务：

```bash
sudo python3 hatctl.py mode normal --check
```

其他账号代为操作时加 `--user 实际桌面用户名`；安装时使用了自定义用户配置目录的，同时传入原来的 `--user-config /绝对路径`。切换保留软件、配置备份和用户的其他桌面规则；受管理启动区块或服务被手工修改时会拒绝覆盖。失败时尝试回滚，意外中断后再次执行模式命令会先尝试恢复。

用户已确认模式切换后 HDMI 恢复。其他组合可按以下方法验收：普通模式重启后，HDMI 的顶部栏、桌面边界和最大化窗口应完整，`systemctl is-enabled lafvin-lcd-hat` 应显示 `disabled`；再切回 HAT 并重启，检查 LCD 方向、缩放、鼠标和 RGB 恢复。切换本身不设置 HDMI 固定分辨率、不调整 VNC 客户端的缩放，也不自动新建虚拟输出。无屏 VNC 没有桌面或仍显示异常时，先采集显示报告，单独核对 VNC 服务和虚拟输出。

`lafvin-lcd-hat status` 的 `configured_mode` 表示已保存的下次启动模式；切换后尚未重启时，当前显示驱动和画面仍可能属于上一模式。旧版已部署命令可改用 `python3 hatctl.py status` 查看。

## 更新

使用 Git 克隆时，先拉取当前仓库：

```bash
git pull --ff-only
python3 install.py
```

下载文件夹的用户先用新版项目文件替换源码，再运行 `python3 install.py`。普通更新保留已保存的 SPI 频率、缩放和用户修改的配置；按安装器提示重启。

已切为 `normal` 时，更新保持 LCD 与外设服务停用；即使更新保存了新频率或缩放，也会等下次切回 `hat` 后生效。切换命令不创建新的 systemd 服务。

从旧版 `lb020.service` 升级时，正常运行本目录的安装命令即可。安装器先停用旧服务，再迁移到 `lafvin-lcd-hat.service`，移除自己管理的旧命令；升级失败会恢复原服务及其活动／自启状态。后续更新均从当前项目目录运行。

旧版配置目录 `/etc/lb020`、部署目录 `/opt/lb020` 和安装状态路径保留，因此现有设置可以继续使用。安装前先退出游戏；有遗留游戏记录时先按[恢复步骤](snake.md#恢复与报告)处理。

安装器只识别已支持的标准启动布局，不覆盖外部修改。报错时先按[故障排查](troubleshooting.md)保存输出。

## SPI 频率与缩放

新安装默认请求 24 MHz、缩放 0.8。已有设备对齐到相同配置：

```bash
python3 install.py --spi-hz 24000000 --desktop-scale 0.8
```

安装成功后执行 `sudo reboot`。配置保存后每次开机沿用；这些参数不需要每次启动重输。

频率支持 8／16／24 MHz。需要回退到 8 MHz：

```bash
python3 install.py --spi-hz 8000000
```

成功后重启；缩放保持原选择。使用安装器调频，不直接编辑受管理的 `config.txt` 区块。

| 缩放 | 横屏逻辑桌面 |
| --- | --- |
| 1 | 320 × 240 |
| 0.8，默认 | 400 × 300 |
| 0.5 | 640 × 480 |
| 0.4 | 800 × 600 |

例如执行 `python3 install.py --desktop-scale 0.5` 后按提示重启，可容纳更大的窗口，但文字会更小。LCD 物理像素仍为 320 × 240，部分应用的最小窗口仍可能超出桌面。

## 鼠标与 RGB 参数

运行配置位于 `/etc/lb020/runtime.json`。需要调整时编辑该文件，保留合法 JSON：

```bash
sudo nano /etc/lb020/runtime.json
```

| 参数 | 默认值 | 用途 |
| --- | --- | --- |
| `mouse_enabled` | `true` | 启用虚拟鼠标 |
| `rgb_mode` | `"activity"` | 输入反馈；也可选 `"off"` 或 `"cycle"` |
| `speed` | `100` | 基础鼠标速度 |
| `exit_button` | `null` | D 不退出正式服务 |
| `acceleration_enabled` | `true` | 启用同方向长按加速 |
| `acceleration_delay_seconds` | `0.35` | 开始加速前等待时间 |
| `acceleration_ramp_seconds` | `0.85` | 线性升至最大速度的时间 |
| `acceleration_max_multiplier` | `3` | 最大速度倍率 |

修改后生效：

```bash
sudo systemctl restart lafvin-lcd-hat
```

使用现有旧配置更新时，若 D 仍导致服务退出，将 `exit_button` 设置为 `null`。用户自己修改过的配置不会被更新流程直接替换。

## 单独测试 RGB

暂停正式服务，再以前台程序运行 RGB 循环：

```bash
sudo systemctl stop lafvin-lcd-hat
sudo python3 hatctl.py run --no-mouse --rgb-mode cycle --duration 15
```

测试结束后恢复服务：

```bash
sudo systemctl start lafvin-lcd-hat
```

前台 Ctrl+C 会执行资源清理。运行中不启动第二个申请相同输入或 RGB 的程序。LCD 驱动运行期间，不另用 SPI 程序申请 LCD 控制引脚。

## GPIO 引脚

所有 GPIO 数字均为 **BCM 编号**，与 40 针物理针脚编号不同。

| 功能 | BCM | 物理针脚 |
| --- | --- | --- |
| LCD MOSI | 10 | 19 |
| LCD SCLK | 11 | 23 |
| LCD CS | 8 | 24 |
| LCD DC | 25 | 22 |
| LCD RESET | 27 | 13 |
| LCD 背光 | 24 | 18 |
| A／SW1 | 21 | 40 |
| B／SW2 | 20 | 38 |
| C／SW3 | 16 | 36 |
| D／SW4 | 17 | 11 |
| SW5 | 22 | 15 |
| 摇杆上／左／下／右／中 | 5／6／19／26／13 | 29／31／35／37／33 |
| RGB 红／绿／蓝 | 23／12／18 | 16／32／12 |

按键与摇杆使用上拉、低电平有效；RGB 为共阳、低电平点亮。GPIO 控制器由软件自动查找，不固定 gpiochip 编号。

## 卸载

暂时不用 HAT 时使用[普通模式](#hat-模式与普通模式)。确定不再使用时，从 SSH 或文字控制台执行卸载，先退出游戏、保存工作。

| 入口 | 清理范围 |
| --- | --- |
| `python3 uninstall.py` | 清理项目程序、配置（包括用户修改过的项目配置）、可验证备份、报告和缓存；撤销显示及服务配置 |
| `python3 install.py --uninstall` | 撤销显示、服务和程序；保留用户改过的项目配置、备份、报告及账号 |

需要保留个人设置时，先另存 `/etc/lb020/`。不再使用时，直接运行完整清理入口，无需先运行保留式卸载：

```bash
python3 uninstall.py
```

程序会通过 sudo 请求权限；确认成功后执行 `sudo reboot`。HAT 模式和普通模式均可直接卸载。重启前当前内核仍可能保留 LCD 驱动；需要拆板时先关机断电。

先查看清理范围而不修改文件或服务：

```bash
sudo python3 uninstall.py --check
```

清理对象包括本项目拥有的 `/opt/lb020/` 程序文件、`/etc/lb020/` 板级和运行配置、服务和命令、udev／uinput 规则、LCD 固件及 initramfs hook、安装状态、可核验备份、已识别运行报告及对应 Python 缓存。空的项目专用目录会清理；含未知文件的目录保留并列出，不递归强删。桌面配置只撤销本项目区块，保留其他桌面规则。

专用 `lb020` 账号／组仅在安装记录证明由本项目创建、当前身份一致且未被使用时删除。旧安装没有创建记录时保留账号并提示；无法核验的备份、异常报告和其他未知文件也会列为保留项。系统共享依赖包（如 libgpiod、evdev、kanshi、initramfs-tools）、系统日志和克隆的源码目录保留；不会卸载系统组件、清空系统日志或回退系统更新。因此这里的恢复指撤销本项目的系统配置与服务，不保证整个系统与安装前逐字节一致。

若原项目目录已不存在，且此前已安装 0.1.7 或更新版本，可使用已部署入口：

```bash
sudo python3 /opt/lb020/uninstall.py --user 实际桌面用户名
```

旧版已部署入口只支持保留式卸载；要完整清理，请先取得新版项目源码并从源码目录运行，无需为了卸载重新安装。等价完整清理参数为 `python3 install.py --uninstall --purge`。

自定义用户配置目录时，同时提供原来的 `--user-config`。卸载会先校验所有受管理文件，外部改动导致拒绝时保留输出并核对差异，不删除状态文件绕过检查。卸载中断后，使用相同入口与选项重试；完成前不能运行安装或模式切换。无需删除源码目录；确认不再需要示例、配置与测试报告后，可自行处理克隆目录。
