# Contributing to KeyPulse

## Bug reports

Include your Windows and KeyPulse versions, how you started KeyPulse, the
steps to reproduce the problem and the result you expected. The executable's
Properties dialog lists the file version under Details. For a source checkout,
see `version_info.txt`.

For a counting or gallery issue, a small sample with invented counts is often
enough. Check screenshots and JSON snippets for dates, file paths and personal
usage data before posting. Report [security issues](SECURITY.md) privately.

## Development setup

Use Python 3.11 or later on Windows. Work in a separate checkout because
KeyPulse reads and writes data next to the source files.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py --no-hook
```

`--no-hook` disables both input listeners. Startup migration, settings and
saving still run. A first launch can also enable startup at sign-in. Keep
`stats.json`, `settings.json` and `snapshots/` out of commits.

This command saves a TKL preview with sample counts.

```powershell
python main.py --demo --device keyboard --layout tkl --screenshot keyboard.png
```

## Tests

Run these four suites from the repository root. The Qt tests use the offscreen
platform. The build script runs the same suites before packaging.

```powershell
$env:PYTHONPATH = $PWD
python tests\test_core.py
python tests\test_lighting.py
python tests\test_gallery.py
python tests\test_i18n.py
```

## Source layout

| Files | Responsibility |
| --- | --- |
| `main.py` | Command-line options, startup, single-instance check and input signals |
| `hook.py`, `gamepad_hook.py` | Windows keyboard events and XInput polling |
| `ui.py` | Main window, keyboard canvas, tray, reset and snapshot rendering |
| `render.py` | Projection, colours, animation and repaint regions for both devices |
| `layouts.py` | Keyboard layouts and key labels |
| `gamepads.py`, `pad_reference.py` | Controller layouts, button positions and outlines |
| `pad_canvas.py` | Controller rendering |
| `storage.py` | Counts, settings, snapshot migration and Windows startup |
| `gallery.py` | Thumbnail grid and snapshot details |
| `i18n.py` | English source strings and Chinese translations |

## Pull requests

Keep each change focused. Describe the problem and how you tested the fix.
Update [the user guide](docs/USER_GUIDE.zh-CN.txt) when behaviour changes.

- Keep input private. Never store typed text, key sequences, individual
  event times or the foreground window.
- Preserve existing data formats. Keyboard counts live at the top level of
  `stats.json` for compatibility. Other devices use `devices`. Include tests
  with older files when changing the format.
- Keep file keys and layout identifiers stable across languages. Check label
  widths and format placeholders when editing translations.
- Use type hints and `from __future__ import annotations`. Group standard
  library, PySide6 and local imports in that order. Aim for 88 columns.
- Document assumptions and edge cases. Discuss new dependencies in an issue
  before adding them.
