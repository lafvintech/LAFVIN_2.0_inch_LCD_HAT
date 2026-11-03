# 配置文件说明

- `board.json`：本板 BCM 引脚、有效电平和显示硬件描述。
- `runtime.json`：输入、虚拟鼠标、RGB 及加速默认参数。
- `desktop/lb020-kanshi.conf`：受校验的桌面模板；统一安装器为新安装选择缩放 0.8。
- `drm/lb020-init.txt`、`drm/lb020-st7789p3.bin`：可读初始化命令及对应固件。
- `drm/lb020-config.txt`：用于旧安装哈希兼容和回退的 8 MHz 基础模板；统一安装完成后，新安装默认请求频率保存为 **24 MHz**。
- `drm/lb020-firmware-hook`：将面板固件加入 initramfs。
- `system/`：服务、GPIO／uinput 权限和模块加载配置。

修改 SPI 频率或缩放使用项目根目录的 `install.py` 参数，不直接修改受管理模板或目标机上的哈希记录。系统安装后的可调运行参数位于 `/etc/lb020/runtime.json`。

固件二进制可通过 `python3 -m lb020.firmware --check` 核对。板级数据已去除开发电脑绝对路径；不需要原工程中的 PDF 才能运行项目。
