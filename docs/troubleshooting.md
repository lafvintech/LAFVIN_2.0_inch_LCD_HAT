# 故障排查

## 先保存状态

以下检查不会申请 GPIO、改启动配置或启停服务：

```bash
python3 install.py --check
mkdir -p validation/local
python3 scripts/desktop_preflight.py > validation/local/desktop.json
lafvin-lcd-hat status > validation/local/status.json
sudo journalctl -u lafvin-lcd-hat -b --no-pager > validation/local/service.log
```

`lafvin-lcd-hat status` 需完成安装后使用。报告读取实际型号、系统、位数、内核、GPIO 和桌面会话，不照抄其他机器的 UID、Wayland socket、DRM card 或 gpiochip 编号。SSH 的 `XDG_SESSION_TYPE` 不是本地桌面类型；报告同时读取 seat0 会话。

## 服务名称迁移

当前服务和用户命令统一为 `lafvin-lcd-hat`。旧版安装由本目录 `python3 install.py` 自动迁移；迁移前保存设置并退出游戏。安装器只移除自己的旧服务／旧命令；旧文件被人工改过或没有所有权记录时会拒绝迁移，先保留输出并核对差异。失败或中断时会依据原记录恢复服务，不手工同时启动新旧服务。

## 安装提示旧 LCD 配置不一致

典型信息：`Existing LCD trial differs or is incomplete`。

这表示当前配置、原备份、固件或 hook 与保存的哈希不一致，也可能是此前手动删改了 LCD 区块。重复运行安装不会直接覆盖外部修改。

保留这些文件和检查输出：

- `/boot/firmware/config.txt`
- `/boot/firmware/config.txt.lb020-before`
- `/boot/firmware/lb020-drm-state.json`
- `/var/lib/lb020-install/state.json`

先比较当前配置与备份，再核对固件和 hook 的哈希。针对另一台机器或另一份哈希的修复命令不能直接复用。不要删除状态文件来绕过校验。

普通更新中断且没有外部修改时，再运行原安装命令会先尝试恢复事务；配置被外部改动时需先审阅差异。

## 重启后没有 LCD 桌面

先查看 `lafvin-lcd-hat status` 的 `configured_mode`。普通模式会禁用 LCD，需按[模式切换](usage.md#hat-模式与普通模式)恢复 `hat` 并重启。

1. 确认安装已经成功并重启，HAT 排针方向及供电正确。
2. 保存 `desktop.json`，检查 `spi0.0` 是否绑定 `panel-mipi-dbi`，是否出现 LCD DRM 输出及本地桌面会话。
3. 确认使用带 labwc 的桌面系统，并且已经登录。Lite 不会自动获得完整桌面。
4. 通过 SSH 核对 kanshi 与实际桌面用户；默认配置只针对单 LCD，其他显示布局需另测。

SPI0 CE0 被内核 LCD 驱动接管后，不一定出现 `/dev/spidev0.0`；这个节点缺失本身不是故障。安装器要求对应 overlay、内核模块及标准 initramfs 布局；缺少时先核对本机镜像与内核。

## 鼠标或 RGB 不工作／GPIO busy

```bash
systemctl status lafvin-lcd-hat --no-pager
sudo journalctl -u lafvin-lcd-hat -b --no-pager -n 100
```

退出仍在运行的游戏或其他 GPIO 程序。松开摇杆和鼠标按键后重启服务；持续按住鼠标控制键可能触发启动保护。

正式服务通过专用账号与 udev 规则访问 GPIO、uinput；普通用户无权直接操作 `/dev/uinput` 不代表服务也无法工作。不要为此把设备改成所有用户可写。

旧配置的 D 行为、鼠标速度和 RGB 模式见[使用说明](usage.md#鼠标与-rgb-参数)。

## 拆掉 HAT 后 HDMI 或 VNC 桌面仍然很小／显示不全

SPI LCD 没有物理插拔检测，移除板子不会自动撤销启动配置。单独停止 `lafvin-lcd-hat.service` 只会停止鼠标和 RGB。

先保存工作、退出游戏，在新版项目目录执行 `sudo python3 hatctl.py mode normal`，成功后再 `sudo reboot`。完整切换步骤见[使用说明](usage.md#hat-模式与普通模式)。用户已确认 HDMI 在切换后恢复；无屏 VNC 仍需按实际服务验证。

重启后仍异常时，保留 `desktop.json` 和 `python3 hatctl.py status` 输出，同时记录 HDMI 屏幕型号／分辨率及 VNC 服务类型；不要先改回 LCD 的缩放值。纯 VNC 连接可能需要单独配置虚拟显示输出。

模式命令报告中断记录或外部修改时，不删除状态文件绕过检查；保留报错和启动／桌面配置，核对后再恢复。

## 桌面方向或缩放不正确

以真正使用桌面的账号运行：

```bash
python3 install.py --desktop-scale 0.8
```

成功后重启。其他账号代为安装时，可显式指定 `sudo python3 install.py --user 实际桌面用户名 --desktop-scale 0.8`。

自定义 `XDG_CONFIG_HOME` 或 kanshi 的 `--config` 路径需要先核对，不能同时启动两个显示管理程序。桌面配置从登录后生效，启动阶段的文字控制台不保证相同方向。

## 窗口太大、字体太小或画面卡顿

物理分辨率为 320 × 240，默认逻辑桌面为 400 × 300。部分应用有更大的最小窗口，切换为 0.5 可容纳更多内容，但文字也会缩小，见[缩放表](usage.md#spi-频率与缩放)。

Zero 2 W 曾报告游戏卡顿。分别在桌面和游戏运行时采集 `free -h` 与 `vmstat 1 61`，记录负载、交换、请求 SPI 频率和观察结果，再定位耗时；游戏可用 `--fps 5` 做单独对照。不要用 DRM 模式标称刷新率当作实测帧率。

24 MHz 发生花屏或停更时，可通过 `python3 install.py --spi-hz 8000000` 保存回退设置，成功后重启。程序保存的是请求频率，实际 SCLK 及长时间稳定性以测量和实机记录为准。

## 游戏退出后桌面未恢复

按[游戏恢复步骤](snake.md#恢复与报告)运行 `--recover`，保留游戏报告及服务日志。游戏恢复原服务，不恢复已经关闭的应用；桌面没有自动登录时，需要重新登录原用户。

## 卸载被拒绝

卸载会校验受管理文件。启动配置或服务文件被人工改过时，先保留副本、审阅差异，再恢复本项目区块；不直接覆盖其他应用配置。完整清理和保留式卸载入口见[使用说明](usage.md#卸载)。

提示 `An uninstall is incomplete` 时，先从保留的新版源码目录重试原卸载命令。完整清理使用 `python3 uninstall.py`，保留式卸载使用 `python3 install.py --uninstall`；两者不可在中断后混用。卸载保存进度，initramfs 刷新失败或部分文件已删除时仍可重试。

输出中的 `Retained:` 会说明保留项。旧安装没有账号创建记录、备份被改动、目录里存在未知文件时，脚本保留这些内容；不会按目录名递归删除。缺少安装状态时，也不会猜测文件归属并清理其他应用。
