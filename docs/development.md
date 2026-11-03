# 自定义开发：按键、摇杆和 RGB

本教程针对本项目。会一点 Python 就可以从按键事件、RGB 或游戏逻辑开始，不需要重新开发 GPIO 驱动。

## 哪些可以直接配置

| 需求 | 当前入口 | 难度 |
| --- | --- | --- |
| 调整鼠标速度、长按加速、RGB 模式 | `/etc/lb020/runtime.json`，见[使用说明](usage.md#鼠标与-rgb-参数) | 改配置即可 |
| 按 A／B／C 执行自己的 Python 逻辑 | 本教程的 `examples/buttons_rgb.py` | 入门 |
| 交换现有鼠标按钮 | `lb020/mouse.py` 的 `BUTTON_INPUTS` | 少量代码修改 |
| 映射回车、空格、方向键或 Ctrl+C | 需要开发键盘输入模块；当前配置尚不支持 | 需要处理按下／松开和退出清理 |
| 修改游戏中的按键行为 | `games/snake.py` 的 `Snake.button()`、`Snake.turn()` | 入门到中等 |

目前 `runtime.json` 不支持添加 `keyboard_map` 等任意字段，未知字段会报错。`config/board.json` 描述硬件引脚与电平，行为映射应放在应用逻辑中，不通过改 GPIO 编号来换键。

## 先跑最小示例

先完成[安装](../README.md#安装)，保持 HAT 模式，以实际桌面用户通过 SSH 执行：

```bash
sudo systemctl stop lafvin-lcd-hat
sudo python3 examples/buttons_rgb.py
```

停止服务后 LCD 桌面继续显示。示例只使用输入和 RGB，不申请 LCD 的 GPIO，不注入鼠标或键盘事件，也不创建服务。A 红、B 绿、C 蓝、D 熄灭、SW5 白；摇杆及按键的按下／松开打印在终端。LED 保持最后一次选中的颜色，退出时熄灭。

按 Ctrl+C 退出，或运行 `sudo python3 examples/buttons_rgb.py --duration 20` 限时体验。正常退出后恢复桌面鼠标／RGB：

```bash
sudo systemctl start lafvin-lcd-hat
```

示例与正式服务不能同时申请同一组 GPIO。报 busy 时先确认服务、游戏及其他输入程序已经退出，不反复启动多个实例。修改自己的处理逻辑后，检查按下／松开事件、LED 反馈和退出清理是否符合预期。

## 自己改哪里

编辑 `examples/buttons_rgb.py`：

```python
COLORS = {
    "SW1/A": ("red",),
    "SW2/B": ("green",),
    "SW3/C": ("blue",),
    "SW4/D": (),
    "SW5/KEY": ("red", "green", "blue"),
}
```

例如把 A 对应值改为 `("red", "green")`，按 A 就亮黄色。再在 `on_press(name, led)` 中添加自己的函数调用：读取传感器、更新自己的菜单或记录一次操作。

事件名称：A 为 `SW1/A`，B 为 `SW2/B`，C 为 `SW3/C`，D 为 `SW4/D`，独立 SW5 为 `SW5/KEY`；摇杆为 `JOY_UP`、`JOY_DOWN`、`JOY_LEFT`、`JOY_RIGHT`、`JOY_CENTER`。`InputState.update()` 返回当前保持按下的名称集合与经过消抖的边沿事件。一次动作使用 `PRESS` 事件；需要持续移动时使用按下集合，不在每次采样时重复执行单击逻辑。

开发自己的程序时，复制此示例另取文件名，复用 `GPIOBackend`、`InputState` 和 `RGBController`。原有服务保持停止，程序退出后由用户恢复服务；不必再次安装整个项目。耗时操作会阻塞采样，应交给单独的工作任务，或让主循环分步执行。

## 如果要把按键变成键盘

当前虚拟鼠标只注册了鼠标按钮与相对位移。把 `BTN_LEFT` 简单改成 `KEY_ENTER` 并不能得到完整的键盘方案，需要为键盘注册正确的设备能力和处理逻辑。

可以沿用项目已有的 evdev／uinput 依赖，增加单独的键盘模块，读取同一份已消抖输入状态。设备能力声明及事件发送可参考 [Python-evdev 官方教程](https://python-evdev.readthedocs.io/en/latest/tutorial.html#injecting-input)：

1. 建立输入到键盘按键的映射，例如 A→Enter、B→Space、C→Esc。
2. 创建虚拟键盘并声明所需按键；按下发送键值 1，松开发送 0，随后同步事件，见 [Linux 输入事件协议](https://docs.kernel.org/input/event-codes.html#ev-key)。
3. 对 Ctrl+C 等组合键，先按修饰键，再按主键；释放时先主键、后修饰键。
4. Ctrl+C 退出、运行异常和停止服务时，释放所有仍按下的虚拟键。
5. 多个物理按钮对应同一个虚拟键时合并状态，避免松开其中一个就误释放另一个仍按住的键。

正式集成时让 GPIO 采样仍由一个程序负责，键盘、鼠标和 RGB 消费同一份状态。未来可增加独立的行为配置，让普通用户只改映射表；这是后续功能，当前版本尚未提供。

## 文件位置

| 模块 | 职责 |
| --- | --- |
| `lb020/gpio.py` | GPIO 控制器识别及 libgpiod v1／v2 兼容 |
| `lb020/inputs.py` | 输入状态与消抖 |
| `lb020/mouse.py` | 现有鼠标映射及加速 |
| `lb020/rgb.py` | 共阳 RGB 与活动反馈 |
| `lb020/runtime.py` | 统一采样、分发与退出清理 |
| `examples/buttons_rgb.py` | 独立开发起点 |

日常使用已部署到 `/opt/lb020/` 的服务。修改仓库里的正式模块后需运行 `python3 install.py` 更新部署；用户修改过的 `/etc/lb020/runtime.json` 会保留。仅修改独立示例时，直接再次运行示例即可。
