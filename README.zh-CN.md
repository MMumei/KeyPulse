# KeyPulse

[English](README.md) · **简体中文**

KeyPulse 在 Windows 上统计键盘和手柄的按键次数。键帽上显示次数，颜色越深，按得越多。手柄视图也会标出各按键的次数和使用频率。

![键盘热力图](docs/preview-keyboard.png)

![手柄按键统计](docs/preview-gamepad.png)

## 开始使用

从 [Releases](../../releases) 下载 `KeyPulse_vX.Y.Z_Windows_x64.zip`，解压到可写的文件夹，双击 `KeyPulse.exe`。发布版未签名，Windows 可能会提示风险。运行前请核实下载来源。

程序启动后同时统计键盘和手柄。切换设备、配列或手柄型号只会改变显示内容。首次运行会尝试启用「开机自启」，可以在窗口中关闭。关闭窗口后，程序仍在后台统计。要停止统计，请右键单击托盘图标，选择「退出」。

- **键盘**支持全尺寸（104 键）、TKL（87 键）、75%（83 键）和 60%（61 键）。长按只计一次。
- **手柄**通过 XInput 读取。可选 Xbox、PlayStation、Switch Pro 或 Wired 外形。推动摇杆只改变画面，按下摇杆才计数。
- **视图**支持滚轮缩放和拖动平移。键盘和手柄的灯光默认关闭，开关分别保存。点顶栏的「中文」或「EN」切换语言。
- **重置**会先保存当前设备的图片和计数，再将该设备清零。可以在「画廊」里查看每次存档的排名、起止时间和原始数据。

详见[使用说明](docs/USER_GUIDE.zh-CN.txt)。

## 隐私与数据

KeyPulse 通过[键盘钩子](hook.py)接收 Windows 按键事件，再按键名[累加次数](storage.py)。程序在本地保存各键次数、每日总数和统计起止时间，不保存输入的文字、按键顺序、逐键时间戳或前台窗口信息，也不会上传这些数据。部分安全软件可能会提示键盘钩子正在运行。

默认情况下，数据和 `KeyPulse.exe` 放在同一目录。若该目录不可写，程序会优先使用 `%LOCALAPPDATA%\KeyPulse`。

| 路径 | 内容 |
| --- | --- |
| `stats.json` | 键盘和手柄的当前计数、每日总数、开始时间 |
| `settings.json` | 配列、手柄型号、缩放、灯光、语言等设置 |
| `snapshots/keyboard/` | 键盘存档，每次重置生成一张 PNG 和一份 JSON |
| `snapshots/gamepad/` | 手柄存档，格式与键盘相同 |

要完整备份，请先从托盘退出，再复制这两个 JSON 文件和整个 `snapshots` 目录。

## 从源码运行

在 Windows 上安装 Python 3.11 或更高版本，在项目根目录运行以下命令。

```powershell
python -m pip install -r requirements.txt
python main.py
```

| 参数 | 用途 |
| --- | --- |
| `--no-hook` | 关闭键盘和手柄监听 |
| `--background` | 启动后直接进入托盘 |
| `--demo` | 载入示例计数，建议配合截图参数使用 |
| `--screenshot PATH` | 保存窗口截图为 PNG 后退出 |
| `--device` | 选择 `keyboard` 或 `gamepad` |
| `--layout` | 键盘可选 `full`、`tkl`、`75`、`60`，手柄可选 `xbox`、`ps`、`switch`、`wired` |

`--demo` 单独运行时，退出程序会把示例计数写入当前数据目录。请在独立的源码目录里测试。

## 测试与打包

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

脚本会核对 `version_info.txt` 中的版本号，运行四组测试，再用 PyInstaller 打包。生成的 ZIP 位于 `release/`，包含程序、使用说明、许可证和第三方声明。打包前请先退出 KeyPulse，脚本会关闭正在运行的同名进程，并清理输出目录中的旧版发布包。

可用 `-OutDir` 指定输出目录，`-InstallTo` 将程序复制到已有目录，`-NoPause` 跳过结束时的等待。单独运行测试和各模块的说明见[开发指南](CONTRIBUTING.md)。

## 许可

KeyPulse 采用 [MIT 许可证](LICENSE)。Python、PySide6/Qt 和 PyInstaller 的许可及再分发说明见[第三方声明](THIRD_PARTY_NOTICES.txt)。

Xbox、PlayStation、DualSense 和 Nintendo Switch 的商标归各自权利人所有。型号名称仅用于区分手柄布局，KeyPulse 与这些厂商没有隶属或代言关系。
