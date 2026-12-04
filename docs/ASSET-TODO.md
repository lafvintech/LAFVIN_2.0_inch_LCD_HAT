# 教程素材与信息待补清单

> 本文件供项目负责人在发布前逐项补齐，**不参与 Sphinx 构建**。
> 教程正文中缺失的图片一律以 RST 注释 `.. TODO 配图：…` 标记，可在 `docs/source` 下全文检索 `TODO` 找到。

## 1. 必须补齐的信息（发布阻塞项）

| 项目 | 现状 | 需要做什么 |
| --- | --- | --- |
| 项目源码获取地址 | 未公开。教程第 1 章“快速开始”只写了"以购买页面或套件提供的下载地址为准" | 确定仓库地址或发行包地址后，补充到 `docs/source/Tutorial/1.quick_start.rst`（文件内有 `.. TODO(发布前)` 注释标出位置），并确认快速开始中的获取、安装步骤连贯 |
| 产品购买／介绍页面 | 未确定 | 若文档需要引导用户购买，补到“产品介绍”页；没有就保持不写 |
| 许可证 | 尚未确定 | 许可证确定后再在仓库根目录添加 LICENSE；教程正文目前不声明许可证 |
| 版本号表述 | 命令参考与测试范围注明预发布 0.1.7 | 正式发布时核对命令与测试记录，再统一更新版本号 |
| 素材版权 | 现有实拍照片来自项目内部验证记录 | 发布前确认这些照片可用于公开文档 |

## 2. 待补拍实机照片

拍摄要求：光线充足、背景干净、屏幕内容对焦清晰；横构图；建议宽度 ≥ 1600 px。
拍摄完成后放到 `docs/source/img/product/`，按"建议文件名"命名，并把正文对应 `.. TODO 配图` 注释替换为 `.. figure::` 指令。

| 序号 | 建议文件名 | 拍摄内容 | 用于章节 |
| --- | --- | --- | --- |
| 1 | `hat-front.jpg` | 产品正面整体：LCD、摇杆、A/B/C/D、顶部按键、丝印标注齐全 | 套件介绍（现有 `front.jpg` 可替换得更规范） |
| 2 | `hat-back.jpg` | 产品背面：40 针排母、器件布局、RGB 指示灯位置 | 套件介绍、快速开始 |
| 3 | `hat-pinout.jpg` | 40 针排针与 HAT 排母对位示意（可加箭头或文字标注 1 号针脚方向） | 快速开始 |
| 4 | `hat-on-pi.jpg` | HAT 已安装到树莓派上的侧视图，展示排针是否完全压紧 | 快速开始 |
| 5 | `install-check.png` | `python3 install.py --check` 的终端输出（真实运行结果） | 快速开始 |
| 6 | `install-done.png` | `python3 install.py` 安装成功的终端输出 | 快速开始 |
| 7 | `desktop-default.jpg` | 安装重启后的 LCD 桌面，当前默认缩放 0.8、逆时针 90° 的真实画面 | 快速开始（首次验收）、使用 LCD 桌面 |
| 8 | `desktop-rgb-blue.jpg` | 摇杆移动时 RGB 呈蓝色 | 使用 LCD 桌面 |
| 9 | `desktop-rgb-green.jpg` | 按下 A／中键时 RGB 呈绿色 | 使用 LCD 桌面 |
| 10 | `desktop-rgb-red.jpg` | 按下 D 或顶部按键时 RGB 呈红色 | 使用 LCD 桌面 |
| 11 | `desktop-scale-05.jpg` | 缩放到 0.5 后的桌面（可与默认 0.8 并排对比） | 使用 LCD 桌面 |
| 12 | `hdmi-normal-mode.jpg` | 普通模式下 HDMI 桌面完整显示（顶部栏、窗口边界完整） | 使用 LCD 桌面 |
| 13 | `mode-status.png` | `sudo lafvin-lcd-hat mode normal` 执行成功的输出，以及 `systemctl is-enabled lafvin-lcd-hat` 显示 `disabled` | 使用 LCD 桌面 |
| 14 | `snake-real.jpg` | 贪吃蛇在 LCD 上的实机运行画面 | 贪吃蛇游戏 |
| 15 | `snake-test-pattern.jpg` | 四角测试图实机画面（TL 红 / TR 绿 / BL 黄 / BR 白） | 贪吃蛇游戏 |
| 16 | `buttons-rgb.png` | `examples/buttons_rgb.py` 的终端输出（PRESS/RELEASE 打印） | 按键与 RGB 示例 |
| 17 | `status.png` | `lafvin-lcd-hat status` 的真实输出 | 快速开始、故障排查 |
| 18 | `uninstall-check.png` | `sudo python3 uninstall.py --check` 的预览输出 | 更新与卸载 |

可沿用但需注明来源的现有素材：

| 文件 | 说明 | 使用限制（已在正文图注中遵守） |
| --- | --- | --- |
| `img/product/front.jpg` | 产品正面实拍，屏幕为早期彩条测试画面 | 屏幕内容不代表安装后的桌面 |
| `img/product/desktop-ccw90.jpg` | 早期 LCD 桌面照片，逆时针 90° | 当时并非 0.8 缩放，不代表当前默认布局的完整验收 |
| `img/product/clipping-browser.jpg`、`clipping-settings.jpg` | 早期显示不全故障现象 | 仅用于说明症状，不能当作正常结果图 |
| `img/product/snake-title.png`、`snake-running.png` | 用 `python3 games/snake.py --preview` 生成的程序渲染图（320 × 240） | **非实拍**，图注必须写明；不能替代实机验收证据 |

## 3. 正文中需要人工复核的表述

发布前请逐条确认（这些都影响对外承诺口径）：

- 24 MHz 只作为"请求 SPI 频率"出现，没有"额定""实测""最高支持"等表述。
- 没有承诺所有 32 位镜像、所有 VNC 场景、所有桌面应用完整适配、游戏流畅或长时间稳定。
- 没有把"停止外设服务"写成"关闭 LCD"。
- 没有把"普通模式"写成自动恢复 HDMI 分辨率或自动创建 VNC 虚拟输出。
- 贪吃蛇章节强调"从 SSH 或文字控制台启动"。
- 卸载章节区分了保留式卸载（`install.py --uninstall`）与完整清理（`uninstall.py`），并说明"恢复"不等于回退系统更新。
- GPIO 表同时给出 BCM 编号与 40 针物理针脚号。

## 4. 构建与发布

本地构建：

```bash
cd docs
python -m sphinx -W --keep-going -b html source build/html
```

构建产物在 `docs/build/html/index.html`（已被 `.gitignore` 忽略）。
Read the Docs 使用 `.readthedocs.yaml` + `docs/requirements.txt` 构建，配置未改动。

发布前检查：

1. 构建无 warning（尤其检查 `Title underline too short`、`undefined label`、`image file not readable`）。
2. 全文检索 `TODO`，补齐或删除所有占位注释。
3. 按第 1 节补齐发布阻塞项。
