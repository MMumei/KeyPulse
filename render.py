from __future__ import annotations

"""Shared projection, colour scales, animation and repaint logic for both devices."""

import math
import time
from typing import Iterable, Sequence

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPolygonF,
    QRegion,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from i18n import CHINESE, language


CANVAS_BG = QColor("#FFFFFF")
ACCENT = QColor("#1FA58E")
WHITE = QColor("#FFFFFF")
ZOOM_MIN = 60
ZOOM_MAX = 230

# Keyboard heat scale, from pale mint to dark teal.
IDLE_CAP = QColor("#EDF2F0")
ACTIVE_CAP = QColor("#8CF0D8")
CAP_SHADE = QColor("#5E706B")
CAP_EDGE = QColor("#94A5A0")
HEAT_STOPS = (
    (0.00, QColor("#DFEDE8")),
    (0.32, QColor("#A9DFCE")),
    (0.58, QColor("#69C7B0")),
    (0.80, QColor("#33A891")),
    (1.00, QColor("#15806F")),
)

# Scene dimensions use the pitch of a standard key as one unit.
PITCH_DEG = 51.0          # camera elevation above the deck plane
CAMERA_DISTANCE = 25.0    # smaller == stronger perspective
CAP_HEIGHT = 0.48         # keycap height above the plate
CASE_DEPTH = 1.02         # chassis thickness below the plate
WELL_DROP = 0.08          # how deep the key well is recessed
DECK_PAD_X = 0.36
DECK_PAD_TOP = 0.42
DECK_PAD_BOTTOM = 0.32
CANVAS_PAD = 26           # margin around the projected chassis
GROUND_PAD = 22           # shadow and light spill
PULSE_SECONDS = 0.38
SINK_SECONDS = 0.11

# RGB wave settings
WAVE_STOPS = 13           # gradient stops per wave
WAVE_SPREAD = 0.78        # hue range across the keyboard
WAVE_SATURATION = 0.74
# Limit the glow to the area around each switch.
LIGHT_RIM = 118           # opacity of the innermost lighting pass
STRIKE_SECONDS = 0.30     # flash duration after a press

# Shading follows the top face edges in back, right, front, left order.
FACE_SHADE = (0.56, 0.40, 0.48, 0.24)


def compact_number(value: int) -> str:
    """Abbreviate summary counts with K, M, B in English and 万, 亿 in Chinese."""
    if language() == CHINESE:
        if value < 10_000:
            return f"{value:,}"
        if value < 100_000_000:
            return f"{value / 10_000:.1f}万"
        return f"{value / 100_000_000:.1f}亿"
    if value < 1_000:
        return f"{value:,}"
    if value < 1_000_000:
        return f"{value / 1_000:.1f}K"
    if value < 1_000_000_000:
        return f"{value / 1_000_000:.1f}M"
    return f"{value / 1_000_000_000:.1f}B"


# Keyboard and controller labels share the same abbreviation threshold.
WRITTEN_OUT_BELOW = 10_000


def written(count: int) -> str:
    """Format a count for a keycap or button label."""
    return compact_number(count) if count >= WRITTEN_OUT_BELOW else f"{count:,}"


def mix(first: QColor, second: QColor, amount: float) -> QColor:
    amount = max(0.0, min(1.0, amount))
    return QColor(
        round(first.red() + (second.red() - first.red()) * amount),
        round(first.green() + (second.green() - first.green()) * amount),
        round(first.blue() + (second.blue() - first.blue()) * amount),
    )


def lerp(first: QPointF, second: QPointF, amount: float) -> QPointF:
    return QPointF(
        first.x() + (second.x() - first.x()) * amount,
        first.y() + (second.y() - first.y()) * amount,
    )


def signed_area(points: Sequence[QPointF]) -> float:
    total = 0.0
    for index, current in enumerate(points):
        following = points[(index + 1) % len(points)]
        total += current.x() * following.y() - following.x() * current.y()
    return total


def faces_camera(quad: Sequence[QPointF]) -> bool:
    # With y increasing downwards, a visible side quad ordered top_a, top_b, base_b,
    # base_a has a negative signed area.
    return signed_area(quad) < 0.0


def shifted(points: Iterable[QPointF], dx: float = 0.0, dy: float = 0.0) -> QPolygonF:
    return QPolygonF([QPointF(point.x() + dx, point.y() + dy) for point in points])


def _corner_ratio(point: QPointF, neighbour: QPointF, radius: float) -> float:
    span = math.hypot(neighbour.x() - point.x(), neighbour.y() - point.y())
    return 0.5 if span < 1e-6 else min(0.5, radius / span)


def rounded_path(points: Sequence[QPointF], radius: float) -> QPainterPath:
    """Round corners with a fixed pixel radius across different key widths."""
    path = QPainterPath()
    if len(points) < 3:
        return path
    for index, point in enumerate(points):
        previous = points[index - 1]
        following = points[(index + 1) % len(points)]
        entry = point + (previous - point) * _corner_ratio(point, previous, radius)
        exit_point = point + (following - point) * _corner_ratio(point, following, radius)
        if index == 0:
            path.moveTo(entry)
        else:
            path.lineTo(entry)
        path.quadTo(point, exit_point)
    path.closeSubpath()
    return path


def inset_ring(points: Sequence[QPointF], distance: float) -> list[QPointF]:
    """Offset vertices along adjacent edge normals to preserve concave corners.

    Positive distances inset the ring. Negative distances expand it.
    """
    count = len(points)
    result: list[QPointF] = []
    for index, point in enumerate(points):
        total_x = total_y = 0.0
        for first, second in ((points[index - 1], point), (point, points[(index + 1) % count])):
            dx, dy = second.x() - first.x(), second.y() - first.y()
            span = math.hypot(dx, dy)
            if span > 1e-9:
                total_x += -dy / span
                total_y += dx / span
        span = math.hypot(total_x, total_y)
        if span < 1e-9:
            result.append(point)
            continue
        result.append(QPointF(
            point.x() + total_x / span * distance,
            point.y() + total_y / span * distance,
        ))
    return result


def convex_hull(points: Sequence[QPointF]) -> list[QPointF]:
    """Find the silhouette of a convex solid from its face vertices."""
    ordered = sorted({(round(p.x(), 3), round(p.y(), 3)) for p in points})
    if len(ordered) < 3:
        return [QPointF(x, y) for x, y in ordered]

    def turn(o, a, b) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    chain: list[tuple[float, float]] = []
    for pass_points in (ordered, reversed(ordered)):
        start = len(chain) + 1
        for point in pass_points:
            while len(chain) > start and turn(chain[-2], chain[-1], point) <= 0:
                chain.pop()
            chain.append(point)
        chain.pop()
    return [QPointF(x, y) for x, y in chain]


def ring_path(points: Sequence[QPointF]) -> QPainterPath:
    """Close a path through the supplied points without additional smoothing."""
    path = QPainterPath()
    if len(points) < 3:
        return path
    path.moveTo(points[0])
    for point in points[1:]:
        path.lineTo(point)
    path.closeSubpath()
    return path


class Projection:
    """Project a device from key units into screen coordinates.

    The x axis points right, y towards the viewer and z up from the plate.
    PITCH_DEG sets the camera elevation.
    """

    __slots__ = (
        "unit", "origin", "_centre_x", "_centre_y", "_sin", "_cos", "_distance",
    )

    def __init__(
        self,
        width: float,
        height: float,
        unit: float,
        pitch_deg: float = PITCH_DEG,
        distance: float = CAMERA_DISTANCE,
    ) -> None:
        self.unit = unit
        self.origin = QPointF(0.0, 0.0)
        self._centre_x = width * 0.5
        self._centre_y = height * 0.5
        self._distance = distance
        pitch = math.radians(pitch_deg)
        self._sin = math.sin(pitch)
        self._cos = math.cos(pitch)

    def raw(self, x: float, y: float, z: float = 0.0) -> QPointF:
        away = self._centre_y - y
        distance = self._distance + away * self._cos - z * self._sin
        scale = self._distance / max(1.0, distance) * self.unit
        return QPointF(
            (x - self._centre_x) * scale,
            -(away * self._sin + z * self._cos) * scale,
        )

    def at(self, x: float, y: float, z: float = 0.0) -> QPointF:
        point = self.raw(x, y, z)
        return QPointF(point.x() + self.origin.x(), point.y() + self.origin.y())

    def quad(self, corners: Sequence[tuple[float, float]], z: float = 0.0) -> list[QPointF]:
        return [self.at(x, y, z) for x, y in corners]

    def ring(self, points: Sequence[tuple[float, float]], z: float = 0.0) -> list[QPointF]:
        return [self.at(x, y, z) for x, y in points]


def unit_for_zoom(zoom: int) -> float:
    return 58.0 * zoom / 100.0


def frame_for(projection: Projection, samples: Iterable[tuple[float, float, float]]) -> tuple[QSize, QPointF]:
    """Compute a canvas size and origin enclosing the projected samples."""
    xs: list[float] = []
    ys: list[float] = []
    for x, y, z in samples:
        point = projection.raw(x, y, z)
        xs.append(point.x())
        ys.append(point.y())
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    size = QSize(
        math.ceil(max_x - min_x) + CANVAS_PAD * 2,
        math.ceil(max_y - min_y) + CANVAS_PAD * 2 + GROUND_PAD,
    )
    return size, QPointF(CANVAS_PAD - min_x, CANVAS_PAD - min_y)


class DeviceCanvas(QWidget):
    """Base canvas for heat colours, lighting and partial repaints.

    Subclasses supply geometry, measure damage regions and paint the device.
    """

    def __init__(self, stats, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.stats = stats
        self.zoom = 78
        self.layout_spec = None
        self._draw_order: tuple = ()
        self._active: dict[str, float] = {}
        self._peak_cache: int | None = None
        self._heat_cache: dict[int, QColor] = {}
        self._light_phase = 0.0
        self._wave_cache: tuple[QColor, ...] = ()
        # Disabling lighting also stops the animation timer.
        self.lighting = True
        self._projection = Projection(1.0, 1.0, unit_for_zoom(self.zoom))
        self._suspended = False
        # Cache screen bounds for partial repaints.
        self._key_rects: tuple[QRect, ...] = ()
        self._key_rect_by_id: dict[str, QRect] = {}
        self._light_region = QRegion()
        self.canvas_size = QSize(1, 1)
        # Track cap damage separately so a lighting tick can repaint only the gaps.
        self._light_tick = False
        self._caps_pending = False
        self._cap_damage = QRegion()
        self._legend_fonts: dict[tuple[str, str, str], QFont] = {}

        self._animation = QTimer(self)
        self._animation.setInterval(16)
        self._animation.timeout.connect(self._animate)
        self._light_timer = QTimer(self)
        self._light_timer.setInterval(50)
        self._light_timer.timeout.connect(self._advance_lighting)

        # The paint handler fills the entire clip region.
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _frame(self, unit: float) -> tuple[QSize, QPointF]:
        raise NotImplementedError

    def _measure_regions(self) -> None:
        raise NotImplementedError

    def _counted_ids(self) -> Iterable[str]:
        raise NotImplementedError

    def set_zoom(self, zoom: int) -> None:
        zoom = max(ZOOM_MIN, min(ZOOM_MAX, int(zoom)))
        if zoom == self.zoom:
            return
        self.zoom = zoom
        self._rebuild_projection()
        self.update()

    def set_lighting(self, on: bool) -> None:
        on = bool(on)
        if on == self.lighting:
            return
        self.lighting = on
        self._wave_cache = ()
        if on and self.isVisible() and not self._suspended:
            self._light_timer.start()
        elif not on:
            self._light_timer.stop()
        self.redraw_caps()

    def size_for_zoom(self, zoom: int) -> QSize:
        return self._frame(unit_for_zoom(zoom))[0]

    def redraw_caps(self) -> None:
        """Invalidate the full canvas, including the keycaps."""
        self._caps_pending = True
        self._cap_damage = QRegion(self.rect())
        self.update()

    def damage_cap(self, key_id: str) -> None:
        """Invalidate a control and its surrounding glow."""
        rect = self._key_rect_by_id.get(key_id)
        if rect is None:
            return
        self._caps_pending = True
        self._cap_damage = self._cap_damage.united(QRegion(rect))
        self.update(rect)

    def caps_to_redraw(self, event) -> QRegion | None:
        """Consume pending damage once per frame. Return None for a lighting-only
        frame.
        """
        pending, damage, tick = self._caps_pending, self._cap_damage, self._light_tick
        self._caps_pending, self._cap_damage, self._light_tick = False, QRegion(), False
        exposed = event.region()
        if tick and not pending and self._owned_by_lighting(exposed):
            return None
        return damage if not damage.isEmpty() else exposed

    def _owned_by_lighting(self, exposed: QRegion) -> bool:
        """Check whether the entire exposed area lies within the lighting region.

        Qt may combine a lighting tick with a resize or expose event. In that case
        the newly exposed caps also need painting.
        """
        return QRegion(exposed).subtracted(self._light_region).isEmpty()

    def _make_projection(self, unit: float) -> Projection:
        """Use the same camera for frame measurement and rendering."""
        return Projection(self.layout_spec.width, self.layout_spec.height, unit)

    def _rebuild_projection(self) -> None:
        unit = unit_for_zoom(self.zoom)
        size, origin = self._frame(unit)
        projection = self._make_projection(unit)
        projection.origin = origin
        self._projection = projection
        self._legend_fonts.clear()
        # The widget still has the previous projection's dimensions.
        self.canvas_size = size
        self._measure_regions()
        self.setFixedSize(size)
        self._caps_pending = True
        self._cap_damage = QRegion(QRect(0, 0, size.width(), size.height()))

    def pulse(self, key_id: str) -> None:
        # Allow a small overshoot at high counts to avoid rescaling the entire
        # heatmap on every press.
        count = self.stats.count(key_id)
        peak = self._peak_cache
        rescaled = peak is not None and count > peak and (
            peak < 64 or count > peak * 1.02 + 8
        )
        if rescaled:
            self._peak_cache = count
            self._heat_cache.clear()
        if not self.isVisible():
            # Update the heat scale even while the canvas is hidden.
            return
        self._active[key_id] = time.monotonic()
        if not self._suspended and not self._animation.isActive():
            self._animation.start()
        if rescaled:
            self.redraw_caps()
        else:
            self.damage_cap(key_id)

    def refresh_counts(self) -> None:
        """Reload counts after an external change to the store."""
        self._peak_cache = None
        self._heat_cache.clear()
        self.redraw_caps()

    def release(self, key_id: str) -> None:
        # Keep short taps visible.
        if key_id in self._active:
            self._active[key_id] = min(self._active[key_id], time.monotonic() - 0.04)

    def _animate(self) -> None:
        now = time.monotonic()
        # Include expired pulses in the final repaint to clear their glow.
        region = QRegion()
        for key_id in self._active:
            rect = self._key_rect_by_id.get(key_id)
            if rect is not None:
                region = region.united(rect)
        self._active = {
            key: started for key, started in self._active.items() if now - started < PULSE_SECONDS
        }
        if not self._active:
            self._animation.stop()
        self._caps_pending = True
        self._cap_damage = self._cap_damage.united(region)
        self.update(region)

    def _advance_lighting(self) -> None:
        if not self.lighting or self._light_region.isEmpty():
            # Skip the tick when the model has no animated lights.
            return
        self._light_phase = (self._light_phase + 0.0094) % 1.0
        self._wave_cache = ()
        self._light_tick = True
        region = QRegion(self._light_region)
        for key_id in self._active:
            # A press can light the plate beyond the normal wave region.
            rect = self._key_rect_by_id.get(key_id)
            if rect is not None:
                region = region.united(QRegion(rect))
                self._caps_pending = True
                self._cap_damage = self._cap_damage.united(QRegion(rect))
        self.update(region)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # A newly exposed canvas needs a full frame, even during an animation.
        self._caps_pending = True
        if self.lighting and not self._suspended:
            self._light_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._light_timer.stop()
        super().hideEvent(event)

    def suspend(self) -> None:
        """Pause animation during interactive resizing or zooming."""
        self._suspended = True
        self._light_timer.stop()
        self._animation.stop()

    def resume(self) -> None:
        self._suspended = False
        if not self.isVisible():
            return
        if self.lighting:
            self._light_timer.start()
        if self._active and not self._animation.isActive():
            self._animation.start()

    def _peak(self) -> int:
        if self._peak_cache is None:
            self._peak_cache = max(
                (self.stats.count(key_id) for key_id in self._counted_ids()), default=0
            )
        return self._peak_cache

    def _heat_color(self, count: int) -> QColor:
        peak = self._peak()
        if count <= 0 or peak <= 0:
            return IDLE_CAP
        cached = self._heat_cache.get(count)
        if cached is not None:
            return cached
        # Log scaling keeps smaller counts distinguishable near a large peak.
        strength = max(0.0, min(1.0, math.log1p(count) / math.log1p(peak)))
        color = HEAT_STOPS[-1][1]
        for index in range(len(HEAT_STOPS) - 1):
            low_stop, low_color = HEAT_STOPS[index]
            high_stop, high_color = HEAT_STOPS[index + 1]
            if strength <= high_stop:
                span = high_stop - low_stop
                ratio = 0.0 if span <= 0 else (strength - low_stop) / span
                color = mix(low_color, high_color, ratio)
                break
        self._heat_cache[count] = color
        return color

    @staticmethod
    def _luminance(color: QColor) -> float:
        return (0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()) / 255.0

    def wave_color(self, position: float) -> QColor:
        """Sample the current wave at a normalized position."""
        hue = (self._light_phase + position * WAVE_SPREAD) % 1.0
        return QColor.fromHsvF(hue, WAVE_SATURATION, 1.0)

    def _wave_colors(self) -> tuple[QColor, ...]:
        if not self._wave_cache:
            self._wave_cache = tuple(
                self.wave_color(index / (WAVE_STOPS - 1)) for index in range(WAVE_STOPS)
            )
        return self._wave_cache

    def _wave_gradient(self, start: QPointF, end: QPointF, alpha: int) -> QLinearGradient:
        gradient = QLinearGradient(start, end)
        for index, color in enumerate(self._wave_colors()):
            tinted = QColor(color)
            tinted.setAlpha(alpha)
            gradient.setColorAt(index / (WAVE_STOPS - 1), tinted)
        return gradient

    def _draw_legend(
        self,
        painter: QPainter,
        key_id: str,
        label: str,
        count: int,
        face: QRectF,
        cap: QColor,
        show_count: bool = True,
        inline: bool = False,
    ) -> None:
        if face.width() < 8 or face.height() < 8:
            return
        # Use light text on dark keycaps.
        if self._luminance(cap) < 0.55:
            label_color = QColor(255, 255, 255, 246)
            count_color = QColor(255, 255, 255, 210)
        else:
            label_color = QColor("#223B35")
            count_color = QColor("#47605A") if count else QColor(122, 142, 136, 128)

        unit = self._projection.unit

        def fitted(area: QRectF, share: float) -> int:
            # Short bumper labels are constrained by height.
            return max(6, min(int(unit * share), int(area.height() * 0.58)))

        if not show_count:
            painter.setFont(self._legend_font(
                key_id, "label", label,
                fitted(face, 0.165 if len(label) > 4 else 0.205),
                QFont.Weight.DemiBold, face.width() - 3,
            ))
            painter.setPen(label_color)
            painter.drawText(face, Qt.AlignmentFlag.AlignCenter, label)
            return

        count_text = written(count)
        if inline:
            # Place the label and count side by side on a shallow bumper.
            room = QRectF(face.left() + face.width() * 0.06, face.top(),
                          face.width() * 0.88, face.height())
            painter.setFont(self._legend_font(
                key_id, "label", label, fitted(room, 0.150), QFont.Weight.DemiBold,
                room.width() * 0.45,
            ))
            painter.setPen(label_color)
            painter.drawText(
                room, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label
            )
            painter.setFont(self._legend_font(
                key_id, "count", count_text, fitted(room, 0.135), QFont.Weight.Medium,
                room.width() * 0.52,
            ))
            painter.setPen(count_color)
            painter.drawText(
                room, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, count_text
            )
            return

        label_area = QRectF(
            face.left(), face.top() + face.height() * 0.04, face.width(), face.height() * 0.50
        )
        count_area = QRectF(
            face.left(), face.top() + face.height() * 0.50, face.width(), face.height() * 0.44
        )

        painter.setFont(self._legend_font(
            key_id, "label", label,
            fitted(label_area, 0.165 if len(label) > 4 else 0.205),
            QFont.Weight.DemiBold, label_area.width() - 3,
        ))
        painter.setPen(label_color)
        painter.drawText(label_area, Qt.AlignmentFlag.AlignCenter, label)

        painter.setFont(self._legend_font(
            key_id, "count", count_text,
            fitted(count_area, 0.155), QFont.Weight.Medium, count_area.width() - 3,
        ))
        painter.setPen(count_color)
        painter.drawText(count_area, Qt.AlignmentFlag.AlignCenter, count_text)

    def _legend_font(
        self, key_id: str, role: str, text: str, size: int, weight: QFont.Weight, width: float
    ) -> QFont:
        """Find the largest font that fits and cache it until the projection changes."""
        cache_key = (key_id, role, text)
        font = self._legend_fonts.get(cache_key)
        if font is not None:
            return font
        font = QFont("Segoe UI Variable", size, weight)
        while size > 5 and QFontMetrics(font).horizontalAdvance(text) > width:
            size -= 1
            font.setPointSize(size)
        if len(self._legend_fonts) > 2048:
            # Bound the cache as new count strings accumulate.
            self._legend_fonts.clear()
        self._legend_fonts[cache_key] = font
        return font
