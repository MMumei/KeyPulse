from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any


APP_NAME = "KeyPulse"
SNAPSHOT_DIR_NAME = "snapshots"


def _program_dir() -> Path:
    """Return the directory containing the executable or source module."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _writable(folder: Path) -> bool:
    """Test write access with a unique temporary file."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handle, probe = tempfile.mkstemp(prefix=f".{APP_NAME.lower()}-", suffix=".test", dir=folder)
        os.close(handle)
        os.unlink(probe)
    except OSError:
        return False
    return True


def _home_candidates() -> list[Path]:
    """List current and legacy data directories in lookup order.

    Early versions used the working directory, which can differ between a manual
    launch and startup at sign-in.
    """
    homes = [_choose_home(), _program_dir(), Path("D:/") / APP_NAME]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        homes.append(Path(local) / APP_NAME)
    homes.append(Path.home() / f".{APP_NAME.lower()}")
    try:
        homes.append(Path.cwd())
    except OSError:
        pass
    unique: list[Path] = []
    for home in homes:
        if home not in unique:
            unique.append(home)
    return unique


def _choose_home() -> Path:
    """Prefer the program directory, then Local AppData, then ~/.keypulse."""
    program = _program_dir()
    if _writable(program):
        return program
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / APP_NAME
    return Path.home() / f".{APP_NAME.lower()}"


DATA_DIR = _choose_home()
STATS_PATH = DATA_DIR / "stats.json"
SETTINGS_PATH = DATA_DIR / "settings.json"

# Keep keyboard counts at the root for compatibility with older stats files.
KEYBOARD_DEVICE = "keyboard"
GAMEPAD_DEVICE = "gamepad"
DEVICES = (KEYBOARD_DEVICE, GAMEPAD_DEVICE)

# Folder names are independent of the display language.
DEVICE_FOLDER = {KEYBOARD_DEVICE: "keyboard", GAMEPAD_DEVICE: "gamepad"}


class DataFolderError(RuntimeError):
    """Carry the error template and values to the localized startup dialog."""

    def __init__(self, folder: Path, reason: object) -> None:
        super().__init__(f"KeyPulse cannot use its folder {folder}: {reason}")
        self.message = "KeyPulse cannot use its folder {folder}."
        self.params = {"folder": folder}
        self.reason = str(reason)


def ensure_data_dir() -> Path:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise DataFolderError(DATA_DIR, error) from error
    return DATA_DIR


def snapshot_dir() -> Path:
    """Return the root of the current snapshot archive."""
    return DATA_DIR / SNAPSHOT_DIR_NAME


def device_snapshot_dir(device: str) -> Path:
    """Return the snapshot directory for one device."""
    return snapshot_dir() / DEVICE_FOLDER.get(device, DEVICE_FOLDER[KEYBOARD_DEVICE])


def ensure_snapshot_dir(device: str | None = None) -> Path:
    """Create the requested snapshot directory if needed."""
    ensure_data_dir()
    directory = snapshot_dir() if device is None else device_snapshot_dir(device)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def current_snapshot_folders() -> list[Path]:
    """Search device folders before the legacy flat archive."""
    archive = snapshot_dir()
    return [archive / name for name in DEVICE_FOLDER.values()] + [archive]


def archive_device(path: Path) -> str | None:
    """Read the device ID, defaulting to keyboard for older snapshots."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict) or data.get("kind") != "reset_snapshot":
        return None
    device = data.get("device")
    return device if device in DEVICES else KEYBOARD_DEVICE


def is_archive(path: Path) -> bool:
    """Check whether a JSON file contains a KeyPulse snapshot."""
    return archive_device(path) is not None


def _move_run(source: Path, target: Path) -> bool:
    """Move a snapshot and restore the image if moving the JSON fails."""
    picture, moved = source.with_suffix(".png"), None
    if picture.exists():
        try:
            shutil.move(str(picture), str(target.with_suffix(".png")))
            moved = target.with_suffix(".png")
        except OSError:
            return False
    try:
        shutil.move(str(source), str(target))
    except OSError:
        if moved is not None:
            try:
                shutil.move(str(moved), str(picture))
            except OSError:
                pass
        return False
    return True


def file_loose_runs() -> list[Path]:
    """Sort legacy snapshots into device folders without overwriting existing files."""
    archive = snapshot_dir()
    try:
        loose = sorted(archive.glob("keypulse*.json"))
    except OSError:
        return []
    filed: list[Path] = []
    for source in loose:
        device = archive_device(source)
        if device is None:
            continue
        target = device_snapshot_dir(device) / source.name
        if target.exists():
            continue
        try:
            ensure_snapshot_dir(device)
        except OSError:
            continue
        if _move_run(source, target):
            filed.append(target)
    return filed


def legacy_data_dirs() -> list[Path]:
    """List distinct legacy directories, excluding the active data directory."""
    def settled(path: Path) -> Path:
        try:
            return path.resolve()
        except OSError:
            return path

    current = settled(DATA_DIR)
    older: list[Path] = []
    for home in _home_candidates():
        home = settled(home)
        if home != current and home not in older:
            older.append(home)
    return older


def adopt_orphaned_snapshots(sources: Iterable[Path] | None = None) -> list[Path]:
    """Copy missing snapshots from old directories, preserving the originals."""
    homes = list(sources) if sources is not None else legacy_data_dirs()
    adopted: list[Path] = []
    for home in homes:
        archive = home / SNAPSHOT_DIR_NAME
        found: list[Path] = []
        for folder in [archive] + [archive / name for name in DEVICE_FOLDER.values()]:
            try:
                found += sorted(folder.glob("keypulse*.json"))
            except OSError:
                continue
        for source in found:
            device = archive_device(source)
            if device is None:
                continue
            target = device_snapshot_dir(device) / source.name
            if target.exists():
                continue
            try:
                ensure_snapshot_dir(device)
                shutil.copy2(source, target)
            except OSError:
                continue
            picture = source.with_suffix(".png")
            if picture.exists():
                try:
                    shutil.copy2(picture, target.with_suffix(".png"))
                except OSError:
                    pass
            adopted.append(target)
    return adopted


def adopt_orphaned_state() -> list[Path]:
    """Import the newest copy of each state file if it is newer than the local one."""
    adopted: list[Path] = []
    for name in ("stats.json", "settings.json"):
        target = DATA_DIR / name
        newest, when = None, _written_at(target)
        for home in legacy_data_dirs():
            source = home / name
            stamp = _written_at(source)
            if stamp > when:
                newest, when = source, stamp
        if newest is None:
            continue
        try:
            ensure_data_dir()
            shutil.copy2(newest, target)
        except OSError:
            continue
        adopted.append(target)
    return adopted


def _written_at(path: Path) -> float:
    """Return the modification time or zero if the file is unavailable."""
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def snapshot_folders() -> list[Path]:
    """List device and flat archive directories for current and legacy locations."""
    folders: list[Path] = []
    for home in [DATA_DIR] + legacy_data_dirs():
        archive = home / SNAPSHOT_DIR_NAME
        folders += [archive / name for name in DEVICE_FOLDER.values()]
        folders.append(archive)
    return folders


def remove_snapshot(path: Path) -> list[tuple[Path, OSError]]:
    """Delete matching JSON and PNG files from all known snapshot locations.

    Removing every copy prevents reimport at startup. Return the paths and errors
    for files that could not be removed.
    """
    stem = path.stem
    beaten: list[tuple[Path, OSError]] = []
    seen: set[str] = set()
    for folder in [path.parent] + snapshot_folders():
        for suffix in (".json", ".png"):
            target = folder / f"{stem}{suffix}"
            key = str(target).casefold()
            if key in seen:
                continue
            seen.add(key)
            try:
                target.unlink()
            except FileNotFoundError:
                pass
            except OSError as error:
                beaten.append((target, error))
    return beaten


def _read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else default.copy()
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default.copy()


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    ensure_data_dir()
    fd, temporary = tempfile.mkstemp(prefix=f".{path.stem}-", suffix=".tmp", dir=DATA_DIR)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _section(document: dict[str, Any], device: str) -> dict[str, Any]:
    """Select the stats section for one device."""
    if device == KEYBOARD_DEVICE:
        return document
    devices = document.get("devices")
    if not isinstance(devices, dict):
        return {}
    section = devices.get(device)
    return section if isinstance(section, dict) else {}


@dataclass
class StatsStore:
    counts: dict[str, int] = field(default_factory=dict)
    daily: dict[str, int] = field(default_factory=dict)
    total: int = 0
    dirty: bool = False
    device: str = KEYBOARD_DEVICE
    # A run starts with the first press after reset.
    started_at: str | None = None

    @staticmethod
    def _today_key() -> str:
        return date.today().isoformat()

    @classmethod
    def load(cls, device: str = KEYBOARD_DEVICE) -> "StatsStore":
        raw = _section(_read_json(STATS_PATH, {}), device)
        counts = {
            str(key): max(0, int(value))
            for key, value in raw.get("keys", {}).items()
            if isinstance(value, (int, float))
        }
        daily = {
            str(key): max(0, int(value))
            for key, value in raw.get("daily_totals", {}).items()
            if isinstance(value, (int, float))
        }
        started = raw.get("started_at")
        return cls(
            counts=counts,
            daily=daily,
            total=sum(counts.values()),
            device=device,
            started_at=started if isinstance(started, str) else None,
        )

    def record(self, key_id: str) -> int:
        if self.started_at is None:
            self.started_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.counts[key_id] = self.counts.get(key_id, 0) + 1
        self.total += 1
        today = self._today_key()
        self.daily[today] = self.daily.get(today, 0) + 1
        self.dirty = True
        return self.counts[key_id]

    def count(self, key_id: str) -> int:
        return self.counts.get(key_id, 0)

    @property
    def today_total(self) -> int:
        return self.daily.get(self._today_key(), 0)

    @property
    def favorite(self) -> tuple[str, int] | None:
        if not self.counts:
            return None
        return max(self.counts.items(), key=lambda item: item[1])

    def archive(
        self,
        labels: dict[str, str] | None = None,
        moment: datetime | None = None,
        extra: dict[str, Any] | None = None,
    ) -> Path:
        """Write a JSON snapshot with per-key counts, daily totals and a ranking.

        The image and JSON share a timestamp. The caller supplies layout
        information in extra.
        """
        directory = ensure_snapshot_dir(self.device)
        labels = labels or {}
        moment = moment or datetime.now().astimezone()
        ranked = sorted(self.counts.items(), key=lambda item: (-item[1], item[0]))
        days = sorted(self.daily)
        payload = {
            "version": 1,
            "kind": "reset_snapshot",
            "device": self.device,
            # Legacy snapshots without a start time use the first recorded day.
            "started_at": self.started_at,
            "archived_at": moment.isoformat(timespec="seconds"),
            "covers": {
                "first_day": days[0] if days else None,
                "last_day": days[-1] if days else None,
            },
            "total_keystrokes": self.total,
            "distinct_keys": len(self.counts),
            "ranking": [
                {"key": key_id, "label": labels.get(key_id, key_id), "count": count}
                for key_id, count in ranked
            ],
            "keys": dict(self.counts),
            "daily_totals": dict(self.daily),
            "privacy": "Only per-key counts are stored; typed text is never stored.",
        }
        payload.update(extra or {})
        # Preserve the original filename pattern for keyboard snapshots.
        tag = "" if self.device == KEYBOARD_DEVICE else f"-{self.device}"
        stem = f"keypulse{tag}-{moment:%Y-%m-%d_%H%M%S}"
        path = directory / f"{stem}.json"
        # Disambiguate resets within the same second.
        attempt = 2
        while path.exists():
            path = directory / f"{stem}-{attempt}.json"
            attempt += 1
        _write_json_atomic(path, payload)
        return path

    def reset(self) -> None:
        """Clear this device and save immediately. Archive separately before
        resetting.
        """
        self.counts.clear()
        self.daily.clear()
        self.total = 0
        self.started_at = None
        self.dirty = True
        self.save(force=True)

    def save(self, force: bool = False) -> None:
        """Merge this device's section into the latest stats file and replace it
        atomically.

        The UI thread serializes saves for the two devices.
        """
        if not self.dirty and not force:
            return
        document = _read_json(STATS_PATH, {})
        document["version"] = 2
        document["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        document["privacy"] = "Only per-key counts are stored; typed text is never stored."
        if self.device == KEYBOARD_DEVICE:
            document["total_keystrokes"] = self.total
            document["keys"] = self.counts
            document["daily_totals"] = self.daily
            document["started_at"] = self.started_at
        else:
            devices = document.get("devices")
            if not isinstance(devices, dict):
                devices = {}
            devices[self.device] = {
                "total_presses": self.total,
                "keys": self.counts,
                "daily_totals": self.daily,
                "started_at": self.started_at,
            }
            document["devices"] = devices
        _write_json_atomic(STATS_PATH, document)
        self.dirty = False


DEFAULT_SETTINGS: dict[str, Any] = {
    "device": KEYBOARD_DEVICE,
    "layout": "full",
    "zoom": 78,
    "gamepad_model": "xbox",
    "gamepad_zoom": 130,
    "lighting": False,
    "gamepad_lighting": False,
    "close_to_tray": True,
    "tray_hint_shown": False,
    "language": "en",
}


class SettingsStore:
    def __init__(self, frozen: bool = False) -> None:
        # Screenshot mode keeps settings changes in memory.
        self.frozen = frozen
        # Apply startup defaults only on the first run.
        try:
            self.first_run = not SETTINGS_PATH.exists()
        except OSError:
            self.first_run = False
        self.values = DEFAULT_SETTINGS.copy()
        self.values.update(_read_json(SETTINGS_PATH, DEFAULT_SETTINGS))

    def get(self, key: str, default: Any = None) -> Any:
        return self.values.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.values[key] = value
        self.save()

    def save(self) -> None:
        if self.frozen:
            return
        _write_json_atomic(SETTINGS_PATH, self.values)


def _startup_command() -> str:
    if getattr(sys, "frozen", False):
        executable = Path(sys.executable)
        return f'"{executable}" --background'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    executable = pythonw if pythonw.exists() else Path(sys.executable)
    script = Path(sys.argv[0]).resolve()
    return f'"{executable}" "{script}" --background'


def is_startup_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_READ,
        ) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
        return value == _startup_command()
    except FileNotFoundError:
        return False


def set_startup_enabled(enabled: bool) -> None:
    if sys.platform != "win32":
        raise RuntimeError("Windows only.")
    import winreg

    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        0,
        winreg.KEY_SET_VALUE,
    ) as key:
        if enabled:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _startup_command())
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
