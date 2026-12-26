from __future__ import annotations

"""Controller layouts in pad units.

All models share the shell and shoulder outlines in pad_reference. Each model
supplies the positions, labels and lights for its controls.
"""

import math
from dataclasses import dataclass, replace

import pad_reference as REF


STICK_TRAVEL = 0.17      # maximum stick displacement in pad units


@dataclass(frozen=True)
class PadCallout:
    """Position a count label relative to a control.

    The gap sets the distance from the control. The drop offsets the label
    perpendicular to the connector, and elbow selects a right-angle bend.
    """

    side: str                                  # right | left | above | below
    gap: float
    drop: float = 0.0
    elbow: bool = False


@dataclass(frozen=True)
class PadElement:
    """A control's geometry, label and optional counter.

    The outline defines its footprint. The stick well, flange and cap each
    have a separate centre.
    """

    element_id: str
    label: str
    x: float                                   # centre
    y: float
    width: float
    height: float
    kind: str                                  # pill | face | small | cross | arm | stick
    outline: tuple[tuple[float, float], ...]
    counted: bool = True
    shows_count: bool = False                  # display the count inside the control
    glyph: str = ""                            # view | menu | up | down | left | right
    axis: str = ""                             # left or right stick
    tilt: float = 0.0                          # angle in degrees
    rings: tuple[tuple[float, float, float, float], ...] = ()
    callout: PadCallout | None = None          # external counter position

    def moved(self, dx: float, dy: float) -> "PadElement":
        return replace(
            self,
            x=self.x + dx,
            y=self.y + dy,
            outline=tuple((px + dx, py + dy) for px, py in self.outline),
            rings=tuple((cx + dx, cy + dy, rx, ry) for cx, cy, rx, ry in self.rings),
        )


@dataclass(frozen=True)
class PadLight:
    """Outline, colour and glow radius of a controller light."""

    light_id: str
    outline: tuple[tuple[float, float], ...]
    colour: str                # "rgb" for the wave or a fixed hex colour
    reach: float = 0.10        # glow radius in pad units
    lit: bool = True           # unlit player indicators still occupy a slot

    @property
    def animated(self) -> bool:
        return self.colour == "rgb"

    def moved(self, dx: float, dy: float) -> "PadLight":
        return replace(self, outline=tuple((x + dx, y + dy) for x, y in self.outline))


@dataclass(frozen=True)
class PadLayout:
    layout_id: str
    name: str
    elements: tuple[PadElement, ...]
    outline: tuple[tuple[float, float], ...]          # the shell
    width: float
    height: float
    shoulder: tuple[tuple[float, float], ...] = ()    # paddles and the trim
    paddles: tuple[tuple[tuple[float, float], ...], ...] = ()
    panels: tuple[tuple[tuple[float, float], ...], ...] = ()
    hexagon: tuple[tuple[float, float], ...] = ()
    led: tuple[float, float] | None = None            # the pairing pinhole
    lights: tuple[PadLight, ...] = ()
    # Cable outlines for the wired model.
    cable: tuple[tuple[tuple[float, float], ...], ...] = ()

    @property
    def keys(self) -> tuple[PadElement, ...]:
        """Expose controls through the shared keyboard canvas interface."""
        return self.elements

    def labels(self) -> dict[str, str]:
        """Map counted control IDs to this model's display names."""
        return {
            element.element_id: element.label
            for element in self.elements
            if element.counted
        }


def _signed_area(points) -> float:
    total = 0.0
    for index, (x, y) in enumerate(points):
        nx, ny = points[(index + 1) % len(points)]
        total += x * ny - nx * y
    return total


def _clockwise(points) -> tuple[tuple[float, float], ...]:
    return tuple(points if _signed_area(points) >= 0.0 else list(reversed(points)))


def _ellipse(cx: float, cy: float, rx: float, ry: float, steps: int = 48):
    return _clockwise([
        (
            cx + rx * math.cos(2.0 * math.pi * index / steps),
            cy + ry * math.sin(2.0 * math.pi * index / steps),
        )
        for index in range(steps)
    ])


def _arc(cx: float, cy: float, radius: float, start: float, sweep: float, steps: int = 7):
    return [
        (
            cx + radius * math.cos(math.radians(start + sweep * step / steps)),
            cy + radius * math.sin(math.radians(start + sweep * step / steps)),
        )
        for step in range(steps + 1)
    ]


def _stadium(cx: float, cy: float, width: float, height: float, tilt: float = 0.0):
    """Build a round-ended bar rotated by the specified angle in degrees."""
    radius = height * 0.5
    reach = width * 0.5 - radius
    points = _arc(reach, 0.0, radius, -90.0, 180.0, 12) + _arc(-reach, 0.0, radius, 90.0, 180.0, 12)
    angle = math.radians(tilt)
    cos, sin = math.cos(angle), math.sin(angle)
    return _clockwise([
        (cx + x * cos - y * sin, cy + x * sin + y * cos) for x, y in points
    ])


def _rounded(cx: float, cy: float, width: float, height: float, radius: float, steps: int = 8):
    radius = max(0.0, min(radius, width * 0.5, height * 0.5))
    left, right = cx - width * 0.5, cx + width * 0.5
    top, bottom = cy - height * 0.5, cy + height * 0.5
    points: list[tuple[float, float]] = []
    for ox, oy, start in (
        (right - radius, top + radius, -90.0),
        (right - radius, bottom - radius, 0.0),
        (left + radius, bottom - radius, 90.0),
        (left + radius, top + radius, 180.0),
    ):
        points += _arc(ox, oy, radius, start, 90.0, steps)
    return _clockwise(points)


def _cross_ring(cx: float, cy: float, width: float, height: float,
                bar_x: float, bar_y: float, radius: float):
    """Build the rounded outline shared by all four D-pad directions."""
    half_w, half_h = width * 0.5, height * 0.5
    bar_hw, bar_hh = bar_x * 0.5, bar_y * 0.5
    # Use a larger radius for the four concave corners.
    inner = radius * 1.5
    points: list[tuple[float, float]] = []
    points += _arc(cx + bar_hw - radius, cy - half_h + radius, radius, -90.0, 90.0)
    points += _arc(cx + bar_hw + inner, cy - bar_hh - inner, inner, 180.0, -90.0)
    points += _arc(cx + half_w - radius, cy - bar_hh + radius, radius, -90.0, 90.0)
    points += _arc(cx + half_w - radius, cy + bar_hh - radius, radius, 0.0, 90.0)
    points += _arc(cx + bar_hw + inner, cy + bar_hh + inner, inner, -90.0, -90.0)
    points += _arc(cx + bar_hw - radius, cy + half_h - radius, radius, 0.0, 90.0)
    points += _arc(cx - bar_hw + radius, cy + half_h - radius, radius, 90.0, 90.0)
    points += _arc(cx - bar_hw - inner, cy + bar_hh + inner, inner, 0.0, -90.0)
    points += _arc(cx - half_w + radius, cy + bar_hh - radius, radius, 90.0, 90.0)
    points += _arc(cx - half_w + radius, cy - bar_hh + radius, radius, 180.0, 90.0)
    points += _arc(cx - bar_hw - inner, cy - bar_hh - inner, inner, 90.0, -90.0)
    points += _arc(cx - bar_hw + radius, cy - half_h + radius, radius, 180.0, 90.0)
    return _clockwise(points)


def _fillet(before, corner, after, radius: float, steps: int = 6):
    """Round a corner with a quadratic Bézier curve."""
    points = []
    ends = []
    for other in (before, after):
        dx, dy = other[0] - corner[0], other[1] - corner[1]
        span = math.hypot(dx, dy) or 1.0
        share = min(0.45, radius / span)
        ends.append((corner[0] + dx * share, corner[1] + dy * share))
    entry, exit_point = ends
    for step in range(steps + 1):
        t = step / steps
        inverse = 1.0 - t
        points.append((
            inverse * inverse * entry[0] + 2 * inverse * t * corner[0] + t * t * exit_point[0],
            inverse * inverse * entry[1] + 2 * inverse * t * corner[1] + t * t * exit_point[1],
        ))
    return points


def _hexagon():
    """Build the symmetric panel surrounding the centre button."""
    top_left = REF.HEX_TOP_LEFT
    top_right = (2 * REF.AXIS - top_left[0], top_left[1])
    left = REF.HEX_LEFT
    right = (2 * REF.AXIS - left[0], left[1])
    bottom_left = REF.HEX_BOTTOM_LEFT
    bottom_right = (2 * REF.AXIS - bottom_left[0], bottom_left[1])
    walk = (top_right, top_left, left, bottom_left, bottom_right, right, top_right, top_left)
    points: list[tuple[float, float]] = []
    for index in range(1, len(walk) - 1):
        points += _fillet(walk[index - 1], walk[index], walk[index + 1], REF.HEX_R)
    return tuple(points)


def callout_box(element: PadElement, width: float,
                height: float) -> tuple[float, float, float, float] | None:
    """Position a counter in pad units using the text dimensions supplied by the
    canvas.
    """
    mark = element.callout
    if mark is None:
        return None
    if mark.side in ("left", "right"):
        sign = 1.0 if mark.side == "right" else -1.0
        near = element.x + sign * (element.width * 0.5 + mark.gap)
        return (near if sign > 0 else near - width,
                element.y + mark.drop - height * 0.5, width, height)
    sign = 1.0 if mark.side == "below" else -1.0
    near = element.y + sign * (element.height * 0.5 + mark.gap)
    return (element.x + mark.drop - width * 0.5,
            near if sign > 0 else near - height, width, height)


def _mirror(point):
    return (2 * REF.AXIS - point[0], point[1])


# Face buttons in clockwise order from the top. The left label clears Menu.
FACE_CALLOUTS = (
    PadCallout("right", 0.32, -0.24),
    PadCallout("right", 0.13),
    PadCallout("right", 0.42, 0.10),
    PadCallout("left", 0.45, 0.45),
)

# Position each D-pad count beyond the tip of its arm.
CROSS_CALLOUTS = {
    "DPAD_UP": PadCallout("above", 0.07),
    "DPAD_DOWN": PadCallout("below", 0.05),
    "DPAD_LEFT": PadCallout("left", 0.14),
    "DPAD_RIGHT": PadCallout("right", 0.14),
}

# Angled connectors keep the View and Menu labels clear of the sticks.
SMALL_CALLOUTS = (
    PadCallout("left", 0.40, -0.50, elbow=True),
    PadCallout("right", 0.40, -0.50, elbow=True),
)

# Move the left counter above the row to clear the Switch Home button.
SWITCH_FACE_CALLOUTS = FACE_CALLOUTS[:3] + (PadCallout("left", 0.45, -0.45),)

STICK_CALLOUTS = (PadCallout("left", 0.16), PadCallout("right", 0.16))


def _face(element_id: str, label: str, centre, glyph: str = "",
          diameter: float = REF.FACE_D, callout: PadCallout | None = None,
          counted: bool = True) -> PadElement:
    cx, cy = centre
    radius = diameter * 0.5
    return PadElement(
        element_id, label, cx, cy, diameter, diameter, "face",
        _ellipse(cx, cy, radius, radius), counted=counted,
        glyph=glyph or label, callout=callout,
    )


def _guide() -> PadElement:
    """Build the central Xbox button."""
    cx, cy = REF.GUIDE
    radius = REF.GUIDE_RING_R
    return PadElement(
        "GUIDE", "Guide", cx, cy, radius * 2, radius * 2, "guide",
        _ellipse(cx, cy, radius, radius),
    )


def _small(element_id: str, label: str, glyph: str, centre,
           callout: PadCallout | None = None) -> PadElement:
    cx, cy = centre
    return PadElement(
        element_id, label, cx, cy, REF.SMALL_W, REF.SMALL_H, "small",
        _rounded(cx, cy, REF.SMALL_W, REF.SMALL_H, REF.SMALL_R), glyph=glyph,
        callout=callout,
    )


def _bar(element_id: str, label: str, centre, width: float, tilt: float) -> PadElement:
    cx, cy = centre
    return PadElement(
        element_id, label, cx, cy, width, REF.LT_H, "pill",
        _stadium(cx, cy, width, REF.LT_H, tilt), shows_count=True, tilt=tilt,
    )


def _stick(element_id: str, label: str, axis: str, well, well_r,
           flange, flange_rx, flange_ry, cap, cap_rx, cap_ry,
           at=None, callout: PadCallout | None = None) -> PadElement:
    """Place a thumbstick's well, flange and cap at the requested position."""
    dx = dy = 0.0
    if at is not None:
        dx, dy = at[0] - well[0], at[1] - well[1]
    cx, cy = well[0] + dx, well[1] + dy
    return PadElement(
        element_id, label, cx, cy, well_r * 2.0, well_r * 2.0, "stick",
        _ellipse(cx, cy, well_r, well_r), glyph="", axis=axis, callout=callout,
        rings=(
            (cx, cy, well_r, well_r),
            (flange[0] + dx, flange[1] + dy, flange_rx, flange_ry),
            (cap[0] + dx, cap[1] + dy, cap_rx, cap_ry),
        ),
    )


def _left_stick(at=None, callout: PadCallout | None = None) -> PadElement:
    return _stick(
        "LS", "LS", "left", REF.LS_WELL, REF.LS_WELL_R,
        REF.LS_FLANGE, REF.LS_FLANGE_RX, REF.LS_FLANGE_RY,
        REF.LS_CAP, REF.LS_CAP_RX, REF.LS_CAP_RY, at,
        callout or STICK_CALLOUTS[0],
    )


def _right_stick(at=None, callout: PadCallout | None = None) -> PadElement:
    return _stick(
        "RS", "RS", "right", REF.RS_WELL, REF.RS_WELL_R,
        REF.RS_FLANGE, REF.RS_FLANGE_RX, REF.RS_FLANGE_RY,
        REF.RS_CAP, REF.RS_CAP_RX, REF.RS_CAP_RY, at,
        callout or STICK_CALLOUTS[1],
    )


def _cross(at=None) -> list[PadElement]:
    """Build one D-pad outline with four independently counted regions."""
    cx, cy = at or REF.DPAD
    ring = _cross_ring(cx, cy, REF.DPAD_W, REF.DPAD_H,
                       REF.DPAD_BAR_X, REF.DPAD_BAR_Y, REF.DPAD_R)
    reach_x, reach_y = REF.DPAD_W * 0.5, REF.DPAD_H * 0.5
    bar_x, bar_y = REF.DPAD_BAR_X * 0.5, REF.DPAD_BAR_Y * 0.5
    limbs = (
        ("DPAD_UP", "Up", "up", cx, cy - (reach_y + bar_y) * 0.5,
         bar_x * 2, reach_y - bar_y),
        ("DPAD_DOWN", "Down", "down", cx, cy + (reach_y + bar_y) * 0.5,
         bar_x * 2, reach_y - bar_y),
        ("DPAD_LEFT", "Left", "left", cx - (reach_x + bar_x) * 0.5, cy,
         reach_x - bar_x, bar_y * 2),
        ("DPAD_RIGHT", "Right", "right", cx + (reach_x + bar_x) * 0.5, cy,
         reach_x - bar_x, bar_y * 2),
    )
    elements = [PadElement("DPAD", "", cx, cy, REF.DPAD_W, REF.DPAD_H,
                           "cross", ring, counted=False)]
    elements += [
        PadElement(element_id, label, ax, ay, w, h, "arm",
                   _rounded(ax, ay, w, h, 0.0), glyph=glyph,
                   callout=CROSS_CALLOUTS[element_id])
        for element_id, label, glyph, ax, ay, w, h in limbs
    ]
    return elements


def _stud(element_id: str, label: str, centre, diameter: float) -> PadElement:
    """Add a decorative button that XInput does not report."""
    cx, cy = centre
    radius = diameter * 0.5
    return PadElement(
        element_id, label, cx, cy, diameter, diameter, "small",
        _ellipse(cx, cy, radius, radius), counted=False,
    )


def _cable() -> tuple[tuple[tuple[float, float], ...], ...]:
    """Build the wired controller's cable and strain relief."""
    lead = _rounded(REF.AXIS, 0.35, 0.230, 0.68, 0.1150)
    collar = _rounded(REF.AXIS, 0.77, 0.360, 0.52, 0.1100)
    return (lead, collar)


def _lamp(light_id: str, cx: float, cy: float, width: float, height: float,
          colour: str, radius: float | None = None, reach: float = 0.10,
          lit: bool = True) -> PadLight:
    if radius is None:
        radius = min(width, height) * 0.5
    return PadLight(light_id, _rounded(cx, cy, width, height, radius), colour, reach, lit)


def _assemble(layout_id: str, name: str, elements: list[PadElement],
              lights: list[PadLight] | None = None,
              led: tuple[float, float] | None = None,
              cable: tuple[tuple[tuple[float, float], ...], ...] = ()) -> PadLayout:
    lights = lights or []
    right_paddle = tuple(_mirror(point) for point in REF.PADDLE)
    right_panel = tuple(_mirror(point) for point in REF.PANEL)
    points = (
        list(REF.BODY) + list(REF.SHOULDER)
        + [point for element in elements for point in element.outline]
        + [point for ring in cable for point in ring]
    )
    dx = -min(x for x, _ in points)
    dy = -min(y for _, y in points)

    def shift(ring):
        return tuple((x + dx, y + dy) for x, y in ring)

    return PadLayout(
        layout_id,
        name,
        tuple(element.moved(dx, dy) for element in elements),
        shift(REF.BODY),
        max(x for x, _ in points) + dx,
        max(y for _, y in points) + dy,
        shift(REF.SHOULDER),
        (shift(REF.PADDLE), shift(right_paddle)),
        (shift(REF.PANEL), shift(right_panel)),
        shift(_hexagon()),
        None if led is None else (led[0] + dx, led[1] + dy),
        tuple(light.moved(dx, dy) for light in lights),
        tuple(shift(ring) for ring in cable),
    )


SMALL_LEFT = (REF.AXIS - REF.SMALL_DX, REF.SMALL_Y)
SMALL_RIGHT = (REF.AXIS + REF.SMALL_DX, REF.SMALL_Y)
LT_AT = REF.LT
LB_AT = REF.LB
RT_AT = _mirror(REF.LT)
RB_AT = _mirror(REF.LB)


def _shoulders(labels: tuple[str, str, str, str]) -> list[PadElement]:
    """Build the trigger and bumper bars with inline counts."""
    left_trigger, right_trigger, left_bumper, right_bumper = labels
    return [
        _bar("LT", left_trigger, LT_AT, REF.LT_W, REF.LT_TILT),
        _bar("RT", right_trigger, RT_AT, REF.LT_W, -REF.LT_TILT),
        _bar("LB", left_bumper, LB_AT, REF.LB_W, REF.LB_TILT),
        _bar("RB", right_bumper, RB_AT, REF.LB_W, -REF.LB_TILT),
    ]


def _face_diamond(labels: tuple[str, str, str, str],
                  callouts: tuple[PadCallout, ...] = FACE_CALLOUTS) -> list[PadElement]:
    up, right, down, left = labels
    return [
        _face("FACE_UP", up, REF.FACE_UP, callout=callouts[0]),
        _face("FACE_RIGHT", right, REF.FACE_RIGHT, callout=callouts[1]),
        _face("FACE_DOWN", down, REF.FACE_DOWN, callout=callouts[2]),
        _face("FACE_LEFT", left, REF.FACE_LEFT, callout=callouts[3]),
    ]


def _guide_lamp() -> PadLight:
    """Return the backlight ring around the Xbox button."""
    cx, cy = REF.GUIDE
    return _lamp("guide", cx, cy, REF.GUIDE_RING_R * 2, REF.GUIDE_RING_R * 2,
                 "#D9EEFB", reach=0.10)


MINOR_D = 0.40           # secondary round button

# DualSense Create, Options and PS button positions.
PS_SMALL_DX = 1.72
PS_SMALL_Y = 2.25
PS_GUIDE = (REF.AXIS, 4.05)

# The lower centre row holds Share, Turbo and Mode, or Capture and Home.
MIDDLE_ROW_Y = REF.SMALL_Y + 0.60
STUD_DX = 0.33


def _xbox() -> PadLayout:
    """Xbox layout with offset sticks and a backlit Guide button."""
    elements = _shoulders(("LT", "RT", "LB", "RB"))
    elements += [
        _guide(),
        _small("BACK", "View", "view", SMALL_LEFT, SMALL_CALLOUTS[0]),
        _small("START", "Menu", "menu", SMALL_RIGHT, SMALL_CALLOUTS[1]),
        _stud("SHARE", "Share", (REF.AXIS, MIDDLE_ROW_Y), 0.34),
        _left_stick(),
        _right_stick(),
    ]
    elements += _face_diamond(("Y", "B", "A", "X"))
    elements += _cross()
    # Only the Xbox model has the pairing indicator.
    return _assemble("xbox", "Xbox", elements, [_guide_lamp()], led=REF.LED)


def _playstation() -> PadLayout:
    """DualSense layout with aligned sticks and an upper-left D-pad."""
    elements = _shoulders(("L2", "R2", "L1", "R1"))
    elements += [
        _face("GUIDE", "PS", PS_GUIDE, glyph="PS", diameter=MINOR_D),
        _small("BACK", "Create", "view", (REF.AXIS - PS_SMALL_DX, PS_SMALL_Y),
               PadCallout("above", 0.05, 0.12)),
        _small("START", "Options", "menu", (REF.AXIS + PS_SMALL_DX, PS_SMALL_Y),
               PadCallout("above", 0.05, -0.12)),
        _left_stick(at=_mirror(REF.RS_WELL)),
        _right_stick(),
    ]
    elements += _face_diamond(("△", "○", "✕", "□"))
    elements += _cross(at=REF.LS_WELL)
    # Place a light strip on each side of the touchpad.
    cx, cy = REF.GUIDE
    lights = [
        _lamp("bar_left", cx - 0.98, cy + 0.02, 0.09, 0.36, "rgb", 0.045, reach=0.11),
        _lamp("bar_right", cx + 0.98, cy + 0.02, 0.09, 0.36, "rgb", 0.045, reach=0.11),
    ]
    return _assemble("ps", "PlayStation", elements, lights)


def _switch_pro() -> PadLayout:
    """Switch Pro layout with Capture and Home below the minus and plus buttons."""
    cx = REF.AXIS
    below = REF.SMALL_Y + 0.62
    elements = _shoulders(("ZL", "ZR", "L", "R"))
    elements += [
        _face("GUIDE", "Home", (cx + 0.30, below), glyph="⌂", diameter=MINOR_D),
        # XInput has no Capture bit.
        _face("CAPTURE", "Capture", (cx - 0.30, below), glyph="◉",
              diameter=MINOR_D, counted=False),
        _small("BACK", "Minus", "minus", SMALL_LEFT, SMALL_CALLOUTS[0]),
        _small("START", "Plus", "plus", SMALL_RIGHT, SMALL_CALLOUTS[1]),
        _left_stick(),
        _right_stick(),
    ]
    elements += _face_diamond(("X", "A", "B", "Y"), SWITCH_FACE_CALLOUTS)
    elements += _cross()
    # Show the first of four player indicators as active.
    lights = [
        _lamp(f"player{index + 1}", cx - 0.33 + index * 0.22, REF.GUIDE[1] - 0.62,
              0.13, 0.08, "#FDFEFF", 0.035, reach=0.06, lit=index == 0)
        for index in range(4)
    ]
    return _assemble("switch", "Switch Pro", elements, lights)


def _wired() -> PadLayout:
    """Wired XInput layout with Back, Start, Turbo and Mode buttons but no lights."""
    elements = _shoulders(("LT", "RT", "LB", "RB"))
    elements += [
        _guide(),
        _small("BACK", "Back", "view", SMALL_LEFT, SMALL_CALLOUTS[0]),
        _small("START", "Start", "menu", SMALL_RIGHT, SMALL_CALLOUTS[1]),
        _stud("TURBO", "Turbo", (REF.AXIS - STUD_DX, MIDDLE_ROW_Y), 0.30),
        _stud("MODE", "Mode", (REF.AXIS + STUD_DX, MIDDLE_ROW_Y), 0.30),
        _left_stick(),
        _right_stick(),
    ]
    elements += _face_diamond(("Y", "B", "A", "X"))
    elements += _cross()
    return _assemble("wired", "Wired", elements, cable=_cable())


MODELS: dict[str, PadLayout] = {
    model.layout_id: model
    for model in (_xbox(), _playstation(), _switch_pro(), _wired())
}

MODEL_ORDER = ("xbox", "ps", "switch", "wired")
DEFAULT_MODEL = "xbox"

# Use Xbox names as fallback labels for controls shared across models.
BUTTON_LABELS: dict[str, str] = {
    element.element_id: element.label
    for model_id in reversed(MODEL_ORDER)
    for element in MODELS[model_id].elements
    if element.counted
}
