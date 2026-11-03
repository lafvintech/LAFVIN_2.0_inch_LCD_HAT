# 贪吃蛇：启动、退出与恢复

游戏是 `games/snake.py` 与 `games/common.py` 两个 Python 文件，复用本项目硬件配置及已有 GPIO 依赖。无需另装游戏包、Pygame 或 Pillow，也不新增游戏服务。

## 启动

先按[项目首页](../README.md)完成 LCD 配置，保存桌面工作。从 **SSH 或文字控制台** 运行，不从 LCD 桌面中的图形终端启动：游戏会停止图形会话，图形终端可能随之关闭。

已切换为普通模式时，先按[模式切换](usage.md#hat-模式与普通模式)恢复 `hat` 并重启，再运行游戏；普通模式重启后不会提供 LCD framebuffer。运行游戏期间不能切换模式或更新项目。

```bash
sudo python3 games/snake.py --check
sudo python3 games/snake.py
```

旧版 `lb020.service` 仍在运行时，游戏会提示先运行 `python3 install.py` 完成服务迁移；不会停掉桌面后再与旧服务争用 GPIO。旧游戏留下的恢复记录仍可通过 `--recover` 处理。

第一条只读检查不启停服务；报错时先排查。第二条临时暂停原先运行的桌面和鼠标服务，在 LCD 原生 320 × 240 像素上显示游戏。默认游戏旋转为 `270`，无需额外输入参数。

首次可先显示 10 秒四角图案：

```bash
sudo python3 games/snake.py --test-pattern --duration 10
```

左上 TL 红、右上 TR 绿、左下 BL 黄、右下 BR 白，文字与边界应完整。结束后恢复原活动服务。

## 控制

| 输入 | 游戏行为 |
| --- | --- |
| A／摇杆中键 | 开始、暂停后继续、结束后再来一局 |
| 摇杆四向 | 改变方向，不允许直接反向 |
| B | 暂停／继续 |
| C | 重开本局 |
| D | 退出并恢复原服务 |
| SW5 | 保留，不分配操作 |

吃食物加 10 分并逐渐加速，撞墙或自身后结束。最高分仅保留在本次进程内。RGB：开始青色、运行绿色、暂停蓝色、结束红色、通关黄色，退出熄灭。

桌面中 D 只是红灯输入；游戏中 D 用于退出。退出恢复的是原服务和桌面会话，已关闭应用的工作现场不会恢复。

## 参数与后台运行

`--duration 120` 可限时运行，`--no-rgb` 关闭游戏 RGB，`--fps 5` 降低提交频率；默认提交上限为 10，不代表面板实际帧率。Zero 2 W 曾报告游戏卡顿，保留为后续性能优化项。

前台模式按 D 或 Ctrl+C 退出。确认显示和恢复正常后，可从 SSH 以普通后台进程运行：

```bash
mkdir -p validation/local
sudo -v
sudo nohup python3 games/snake.py > validation/local/snake.log 2>&1 < /dev/null &
```

后台模式继续用 D 退出。此方式不创建服务，也不改变开机模式。

## 恢复与报告

游戏只暂停原先活动的 `lafvin-lcd-hat.service` 和 `display-manager.service`，退出只恢复它们。LCD 内核驱动保留，游戏不另行申请 SPI 或 LCD 控制引脚。

正常退出、Ctrl+C、SIGTERM 和一般异常会执行清理。强制杀进程或掉电可能留下恢复记录。若提示遗留记录或退出后桌面未恢复，先保存输出，再执行：

```bash
sudo python3 games/snake.py --recover
systemctl status display-manager lafvin-lcd-hat --no-pager
```

仍有游戏持锁时，恢复命令会拒绝，不同时启动第二个游戏，不直接删除状态文件。前台 Ctrl+C 对应退出码 130，可以正常执行清理；结合桌面、鼠标与报告确认恢复。

默认报告为 `validation/local/snake-last-run.json`。多次测试可以用 `--report validation/local/自定文件名.json` 分开保存，报告中的 `hardware_passed` 由实屏观察判断。
