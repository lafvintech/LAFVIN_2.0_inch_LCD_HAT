# LAFVIN 2.0 inch LCD HAT 用户教程编写规范

本文件供维护者使用，不参与 Sphinx 构建。当前教程采用产品介绍、5 章教程、3 页参考资料的结构。

## 1. 读者与写法

读者会复制命令，但不需要理解内核驱动才能完成安装。使用简体中文，技术名称、命令和参数保留原文。

- 首次使用只走快速开始和桌面操作；游戏、开发、维护和参考资料按需阅读。
- 按实际操作顺序写。简单步骤直接给操作与结果，复杂或容易失败的步骤再补前提和处理方法。
- 不强制每一步套“前提、命令、预期结果、失败方向”，不规定每页行数，不为凑篇幅增加表格或重复提醒。
- 一项概念在最合适的位置解释清楚，其他页面用一句话或交叉引用带过。安全与数据删除提醒仍放在操作旁。
- 正文只保留普通用户需要的操作。默认配置可以使用时，不要求用户先理解或修改参数；调试、内部模块和异常恢复不展开为必读步骤。
- 正文面向用户，不写“不能宣称”“能写到什么程度”“表述口径”“缺少证据所以不能宣传”等内部审校用语。
- 用具体限制和办法替代免责声明，例如“32 位系统尚缺完整实机验证记录”。
- 不使用“我们”“笔者”、营销腔和 emoji。
- 按键统一称为 A、B、C、D 和顶部按键，正文、表格、图注不附带 SW 编号。代码中的固定事件键名保留原样，并说明对应的按键。

## 2. 事实来源

命令、路径、默认值、硬件参数与验证结论以以下本地材料为依据：

1. 仓库根目录的 `tutorial-handoff.md`。它是 2026-11-03、预发布 0.1.7 的事实底稿；第 15 节推荐目录属于旧方案，不再约束页面结构。
2. 源项目 `F:\ZZZPROJECT\RPI_2inchLCD_HAT\LAFVIN_2.0_inch_LCD_HAT\` 的 README、`docs/usage.md`、`docs/snake.md`、`docs/development.md`、`docs/troubleshooting.md`。
3. 源项目 `config/board.json`、`config/runtime.json` 及相应实现文件。

教程调整不修改源项目。新增产品结论需有实现或实机材料支持；不编造下载地址、许可证、性能或兼容性结论。

## 3. 页面职责

| 页面 | 负责内容 |
| --- | --- |
| `index.rst` | 简短入口和目录 |
| `about_this_kit.rst` | 外观、规格、包装、自备物品和系统要求 |
| `Tutorial/1.quick_start.rst` | 仅分“下载代码”和“安装软件”两部分，安装部分包含检查、重启与结果确认 |
| `Tutorial/2.desktop.rst` | 按键与 RGB、HDMI／VNC 和 HAT 模式切换；缩放作为可选调整 |
| `Tutorial/3.snake.rst` | 一条命令启动、按键操作和退出；异常恢复链接到故障排查 |
| `Tutorial/4.development.rst` | 运行按键／RGB 示例、退出恢复鼠标、修改颜色；不展开模块和事件机制 |
| `Tutorial/5.maintenance.rst` | 更新、常规卸载和备份提醒；其他卸载入口查命令参考 |
| `Appendix/command_reference.rst` | 按场景查命令，备用入口和高级选项 |
| `Appendix/gpio_reference.rst` | 引脚、电平、完整运行参数、SPI 调整、路径和测试范围 |
| `Appendix/troubleshooting.rst` | 保存日志并按现象排查，不重复整章教程 |

系统烧录、硬件安装和首次登录放在 `Preparation/`，第 1 章开始前链接到准备部分。完整参数与备用命令留在参考资料，异常恢复放故障排查，不在正文重复。

## 4. 重要标签

重组前的主要页面标签已保留为新页面内的锚点。引用优先使用以下标签：

| 标签 | 所在页面／位置 |
| --- | --- |
| `about-this-kit`、`kit-contents`、`kit-accessories` | 产品介绍 |
| `kit-support-matrix`、`compatibility` | 产品介绍的系统要求 |
| `tutorial`、`appendix` | 旧目录入口，现分别指向快速开始、常用命令 |
| `quick-start` | 下载代码与安装软件 |
| `system-preparation`、`preparation-guide` | 准备部分入口 |
| `preparation`、`install-hat` | 准备部分的硬件安装 |
| `download-source` | 第 1 章的下载代码 |
| `installation`、`install-check` | 快速开始的检查并安装 |
| `install-acceptance`、`install-status` | 安装软件中的检查锚点，引用时写显式链接文字 |
| `desktop-operation`、`parameters` | 桌面操作、可选缩放 |
| `mode-switching`、`mode-normal`、`mode-hat` | 显示模式切换 |
| `snake-game`、`snake-controls` | 游戏启动与操作 |
| `snake-recovery` | 故障排查中的游戏恢复 |
| `development` | 按键与 RGB 示例 |
| `maintenance`、`maintenance-uninstall` | 更新与卸载 |
| `command-reference` | 常用命令 |
| `gpio-reference`、`parameters-runtime`、`runtime-fields`、`validation-status` | GPIO、配置与验证范围 |
| `troubleshooting`、`trouble-collect` | 故障排查与日志 |

新标签与引用同步添加，定义不能重复。锚点若需通过无标题的 `:ref:` 引用，必须放在标题前。

## 5. 排版与素材

- 标题依次使用 `=`、`-`、`^`、`~`，下划线不得短于显示宽度（中文占两列）。
- 每页最多使用三级小节，教程页标题从 1 到 5 编号。
- 命令使用 bash 代码块，不加提示符；Python 片段需对照源文件，说明必要的简化。
- 输出示例明确标注，不伪造成实机验收记录。
- 表格使用 `list-table`、`:header-rows: 1`，列宽合计 100；长命令表加 `:class: kit-overview-table`。
- 交叉引用使用 `:ref:`；列表、段落、指令块之间留空行。
- note 用于补充，tip 用于可选技巧，warning 用于硬件风险或数据删除等关键提醒。
- 图片从 `docs/source/img/product/` 引用，figure 配 alt、图注；缺图用 RST TODO 注释，不能在正文裸露占位符。
- `front.jpg` 是早期彩条实拍，`desktop-ccw90.jpg` 不是当前默认 0.8 布局，`clipping-*.jpg` 是故障照片。
- `snake-title.png`、`snake-running.png` 必须注明“程序渲染预览，非实拍”。

## 6. 必须保持准确的行为

- 项目只新增 `lafvin-lcd-hat.service`；`display-manager.service` 是系统原有服务。
- 停止外设服务只停鼠标和 RGB，LCD 桌面继续显示；暂停整个 HAT 使用普通模式。
- 安装、更新、显示参数、模式切换、卸载成功后，才单独执行重启；这些入口不会自动重启。
- 24 MHz 是请求频率，没有实测 SCLK；游戏 fps 是提交上限，不能代替面板实测帧率。
- 物理像素与逻辑桌面分清，只列 1／0.8／0.5／0.4 四档缩放，不保证具体应用适配。
- 普通模式不固定 HDMI 分辨率、不调整 VNC 客户端、不自动创建 VNC 虚拟输出。
- 不把 32 位、无屏 VNC、长期运行或新卸载流程的离线检查扩大为完整实机验证。
- 游戏从 SSH 或文字控制台启动，先保存工作；退出只恢复原先活动的服务，不恢复应用现场。
- 桌面 `transform 90` 与游戏 `--rotate 270` 分别生效。
- BCM 与物理针脚号分清；GPIO 控制器、UID、Wayland socket、DRM card 采用本机检测结果。
- 内部 `lb020` 标识保留；行为映射不通过改引脚实现；没有可直接配置的键盘映射。
- 完整清理删除用户改过的项目配置，保留式卸载保留；中断后重试原入口和选项，不删除状态、锁或备份绕过检查。

## 7. 交付检查

```bash
python docs/tools/check_rst.py docs/source
python -m sphinx -W --keep-going -b html docs/source docs/build/html
```

确认无重复标签、失效引用、丢失图片、未入目录页面与项目文档构建警告。重组后同步更新 README 和素材清单。
