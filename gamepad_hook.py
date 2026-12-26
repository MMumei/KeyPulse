from __future__ import annotations

"""Poll XInput for button transitions and stick positions."""

import ctypes
import threading
import time
from ctypes import wintypes
from typing import Callable


ERROR_SUCCESS = 0
MAX_SLOTS = 4

# XInput dead zones in raw axis units.
LEFT_DEADZONE = 7849
RIGHT_DEADZONE = 8689
# Separate thresholds prevent repeated presses near the trigger boundary.
TRIGGER_PRESS = 40
TRIGGER_RELEASE = 22

BUTTON_BITS: tuple[tuple[int, str], ...] = (
    (0x0001, "DPAD_UP"),
    (0x0002, "DPAD_DOWN"),
    (0x0004, "DPAD_LEFT"),
    (0x0008, "DPAD_RIGHT"),
    (0x0010, "START"),
    (0x0020, "BACK"),
    (0x0040, "LS"),
    (0x0080, "RS"),
    (0x0100, "LB"),
    (0x0200, "RB"),
    (0x0400, "GUIDE"),
    (0x1000, "FACE_DOWN"),
    (0x2000, "FACE_RIGHT"),
    (0x4000, "FACE_LEFT"),
    (0x8000, "FACE_UP"),
)


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", wintypes.WORD),
        ("bLeftTrigger", ctypes.c_ubyte),
        ("bRightTrigger", ctypes.c_ubyte),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", wintypes.DWORD), ("Gamepad", XINPUT_GAMEPAD)]


def _load_xinput():
    """Prefer ordinal 100 for Guide support. XInputGetState masks that button."""
    for name in ("XInput1_4.dll", "XInput1_3.dll", "XInput9_1_0.dll"):
        try:
            library = ctypes.WinDLL(name)
        except OSError:
            continue
        get_state = None
        try:
            get_state = library[100]
        except (AttributeError, ValueError, OSError):
            get_state = None
        if get_state is None:
            get_state = library.XInputGetState
        get_state.argtypes = [wintypes.DWORD, ctypes.POINTER(XINPUT_STATE)]
        get_state.restype = wintypes.DWORD
        return library, get_state, name
    return None, None, ""


def deaden(value: int, deadzone: int) -> float:
    """Map the active range of a stick axis to [-1, 1]."""
    magnitude = abs(value)
    if magnitude <= deadzone:
        return 0.0
    span = 32767.0 - deadzone
    scaled = min(1.0, (magnitude - deadzone) / span)
    return scaled if value > 0 else -scaled


class GamepadHook(threading.Thread):
    """Track the first connected controller and report button changes.

    on_axes receives (left_x, left_y, right_x, right_y) in screen coordinates.
    on_connection receives the slot index or -1 on disconnect.
    """

    def __init__(
        self,
        on_press: Callable[[str], None],
        on_release: Callable[[str], None],
        on_axes: Callable[[float, float, float, float], None] | None = None,
        on_connection: Callable[[int], None] | None = None,
    ) -> None:
        super().__init__(name="KeyPulseGamepadHook", daemon=True)
        self.on_press = on_press
        self.on_release = on_release
        self.on_axes = on_axes
        self.on_connection = on_connection
        # The UI translates errors before formatting them.
        self.error: str | None = None
        self.error_params: dict = {}
        self.slot = -1
        self.runtime = ""
        self._library = None
        # Thread.join() needs the inherited _stop method.
        self._stopping = threading.Event()
        self._ready = threading.Event()
        self._held: set[str] = set()
        self._axes = (0.0, 0.0, 0.0, 0.0)

    def wait_until_ready(self, timeout: float = 2.0) -> bool:
        self._ready.wait(timeout)
        return self.error is None

    def stop(self) -> None:
        self._stopping.set()

    def run(self) -> None:
        # Keep the DLL loaded while get_state is in use.
        self._library, get_state, self.runtime = _load_xinput()
        if get_state is None:
            self.error = "No XInput runtime was found, so controllers cannot be read."
            self._ready.set()
            return
        self._ready.set()

        state = XINPUT_STATE()
        slot = -1
        packet = -1
        # Scan empty slots once a second.
        next_scan = 0.0
        while not self._stopping.is_set():
            now = time.monotonic()
            if slot < 0:
                if now >= next_scan:
                    next_scan = now + 1.0
                    for candidate in range(MAX_SLOTS):
                        if get_state(candidate, ctypes.byref(state)) == ERROR_SUCCESS:
                            slot = candidate
                            packet = -1
                            self.slot = slot
                            self._announce(slot)
                            break
                self._stopping.wait(0.10)
                continue

            if get_state(slot, ctypes.byref(state)) != ERROR_SUCCESS:
                self._release_all()
                slot = -1
                self.slot = -1
                self._announce(-1)
                next_scan = now + 0.5
                continue

            if state.dwPacketNumber != packet:
                packet = state.dwPacketNumber
                self._apply(state.Gamepad)
            self._stopping.wait(0.008)

        self._release_all()

    def _announce(self, slot: int) -> None:
        if self.on_connection is not None:
            self.on_connection(slot)

    def _apply(self, pad: XINPUT_GAMEPAD) -> None:
        held = {name for bit, name in BUTTON_BITS if pad.wButtons & bit}
        for trigger, name in ((pad.bLeftTrigger, "LT"), (pad.bRightTrigger, "RT")):
            threshold = TRIGGER_RELEASE if name in self._held else TRIGGER_PRESS
            if trigger >= threshold:
                held.add(name)

        for name in held - self._held:
            self.on_press(name)
        for name in self._held - held:
            self.on_release(name)
        self._held = held

        # Ignore small axis fluctuations between polls.
        self._push_axes((
            round(deaden(pad.sThumbLX, LEFT_DEADZONE), 3),
            round(-deaden(pad.sThumbLY, LEFT_DEADZONE), 3),
            round(deaden(pad.sThumbRX, RIGHT_DEADZONE), 3),
            round(-deaden(pad.sThumbRY, RIGHT_DEADZONE), 3),
        ))

    def _push_axes(self, axes: tuple[float, float, float, float]) -> None:
        if axes == self._axes:
            return
        self._axes = axes
        if self.on_axes is not None:
            self.on_axes(*axes)

    def _release_all(self) -> None:
        for name in self._held:
            self.on_release(name)
        self._held = set()
        self._push_axes((0.0, 0.0, 0.0, 0.0))
