# KeyPulse

**English** · [简体中文](README.zh-CN.md)

KeyPulse counts keyboard and gamepad presses on Windows. Each keycap shows
its count. Darker keys get more use. On the controller, the buttons change
colour and the counters sit alongside them.

![Keyboard heatmap](docs/preview-keyboard.png)

![Gamepad button counts](docs/preview-gamepad.png)

## Getting started

Download `KeyPulse_vX.Y.Z_Windows_x64.zip` from [Releases](../../releases),
extract it to a writable folder and run `KeyPulse.exe`. The executable is
unsigned. Windows may display a warning, so check the download source before
running it.

KeyPulse counts both devices while it runs. Switching views, layouts or
controller models keeps the same counts. On first launch, KeyPulse tries to
enable startup at sign-in. You can turn this off in the window. Closing the
window keeps KeyPulse running in the system tray. To stop counting, right-click
the tray icon and choose **Exit**.

- **Keyboard** layouts include Full Size (104 keys), TKL (87), 75% (83) and
  60% (61). Holding a key counts as one press.
- **Gamepad** input comes from XInput. Choose Xbox, PlayStation, Switch Pro
  or Wired to match the button arrangement. Moving a stick animates it.
  Clicking it adds a press.
- **View controls** let you zoom with the wheel and drag to pan. Lighting
  starts off and has a separate setting for each device. Use **中文** or
  **EN** in the header to switch languages.
- **Reset** saves the current device's heatmap and counts before clearing
  that device. Open **Gallery** to see past runs, rankings and raw data.

The [full user guide](docs/USER_GUIDE.zh-CN.txt) is available in Chinese.

## Privacy and local files

The [Windows keyboard hook](hook.py) receives key events. The
[storage module](storage.py) updates a counter for each key. KeyPulse saves
counts, daily totals and the start and end times of runs locally. It doesn't
save typed text, the sequence or time of individual presses, or the active
window. It doesn't upload your data. Security software may flag the keyboard
hook.

By default, KeyPulse stores its files next to `KeyPulse.exe`. If that folder
is read-only, it tries `%LOCALAPPDATA%\KeyPulse` first.

| Path | Contents |
| --- | --- |
| `stats.json` | Current counts, daily totals and start times for both devices |
| `settings.json` | Layout, controller model, zoom, lighting and language |
| `snapshots/keyboard/` | One PNG and one JSON file per keyboard reset |
| `snapshots/gamepad/` | Gamepad snapshots in the same format |

For a full backup, exit KeyPulse from the tray and copy both JSON files and
the entire `snapshots` folder.

## Running from source

Use Python 3.11 or later on Windows. Run these commands from the repository root.

```powershell
python -m pip install -r requirements.txt
python main.py
```

| Option | Effect |
| --- | --- |
| `--no-hook` | Disable keyboard and gamepad input |
| `--background` | Start in the system tray |
| `--demo` | Load sample counts for screenshots |
| `--screenshot PATH` | Save a PNG of the window and exit |
| `--device` | Select `keyboard` or `gamepad` |
| `--layout` | Use `full`, `tkl`, `75` or `60` for keyboards and `xbox`, `ps`, `switch` or `wired` for gamepads |

Running `--demo` on its own saves the sample counts on exit. Use a separate
checkout for testing.

## Testing and packaging

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

The script checks the version against `version_info.txt`, runs all four test
suites and builds the executable with PyInstaller. The ZIP in `release/`
includes the executable, user guide, licence and third-party notices.
Exit KeyPulse before building. The script stops running KeyPulse processes
and removes older KeyPulse ZIPs from the output folder.

Use `-OutDir` to change the output folder, `-InstallTo` to copy the executable
to an existing folder, or `-NoPause` to skip the final prompt. See the
[contributing guide](CONTRIBUTING.md) for individual test commands and the
source layout.

## Licence

KeyPulse uses the [MIT licence](LICENSE). See the [third-party notices](THIRD_PARTY_NOTICES.txt)
for Python, PySide6/Qt and PyInstaller licensing and redistribution terms.

Xbox, PlayStation, DualSense and Nintendo Switch are trademarks of their
respective owners. The names identify controller layouts. KeyPulse has no
affiliation with or endorsement from these companies.
