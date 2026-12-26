from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

import storage
import gallery
from gallery import FrameCard, Snapshot, read_snapshots
from layouts import KEY_LABELS
from storage import DEFAULT_SETTINGS, GAMEPAD_DEVICE, KEYBOARD_DEVICE, SettingsStore, StatsStore
from ui import MainWindow, render_snapshot_image


class TemporaryDataDir:
    """Use a temporary data directory for gallery tests."""

    def __enter__(self) -> Path:
        self._temporary = tempfile.TemporaryDirectory()
        self._saved = storage.DATA_DIR, storage.STATS_PATH, storage.SETTINGS_PATH
        directory = Path(self._temporary.name)
        storage.DATA_DIR = directory
        storage.STATS_PATH = directory / "stats.json"
        storage.SETTINGS_PATH = directory / "settings.json"
        return directory

    def __exit__(self, *_) -> None:
        storage.DATA_DIR, storage.STATS_PATH, storage.SETTINGS_PATH = self._saved
        self._temporary.cleanup()


class AnswerTheBox:
    """Click the requested button in the next modal dialog from the Qt event loop."""

    def __init__(self, role) -> None:
        self.role = role

    def __enter__(self) -> "AnswerTheBox":
        self.saved = QMessageBox.exec
        role = self.role

        def answer(box) -> int:
            for button in box.buttons():
                if box.buttonRole(button) == role:
                    button.click()
                    break
            return 0

        QMessageBox.exec = answer
        return self

    def __exit__(self, *_) -> None:
        QMessageBox.exec = self.saved


def file_a_run(device: str, layout: str, key: str, presses: int, when: datetime) -> Path:
    """Create a matching JSON and PNG snapshot pair."""
    stats = StatsStore(device=device)
    for _ in range(presses):
        stats.record(key)
    stats.started_at = (when - timedelta(hours=5)).isoformat(timespec="seconds")
    path = stats.archive(dict(KEY_LABELS), when, {"layout": layout, "layout_name": layout.upper()})
    render_snapshot_image(stats, layout, when, device).save(str(path.with_suffix(".png")), "PNG")
    return path


class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Qt requires an application before rendering the first snapshot.
        cls.app = QApplication.instance() or QApplication([])

    def test_a_run_carries_both_ends_of_its_own_clock(self) -> None:
        with TemporaryDataDir():
            stats = StatsStore()
            self.assertIsNone(stats.started_at)
            stats.record("A")
            self.assertIsNotNone(stats.started_at)
            started = stats.started_at
            stats.save()
            # The start time must survive a restart.
            self.assertEqual(StatsStore.load().started_at, started)

            moment = datetime(2026, 8, 30, 13, 42, 5)
            payload = json.loads(stats.archive({}, moment).read_text(encoding="utf-8"))
            self.assertEqual(payload["started_at"], started)
            self.assertEqual(payload["archived_at"], moment.isoformat(timespec="seconds"))

            # Reset clears the start time.
            stats.reset()
            self.assertIsNone(stats.started_at)
            self.assertIsNone(StatsStore.load().started_at)

    def test_the_wall_is_filled_oldest_first(self) -> None:
        with TemporaryDataDir():
            base = datetime(2026, 8, 20, 9, 0)
            for day in range(3):
                file_a_run(KEYBOARD_DEVICE, "tkl", "A", 10 + day, base + timedelta(days=day))
            file_a_run(GAMEPAD_DEVICE, "xbox", "FACE_DOWN", 7, base + timedelta(days=1))

            walls = read_snapshots()
            board = walls[KEYBOARD_DEVICE]
            self.assertEqual(len(board), 3)
            self.assertEqual([piece.number for piece in board], [1, 2, 3])
            self.assertEqual(board[0].archived_at, base)
            self.assertEqual(board[0].total, 10)
            self.assertEqual(board[-1].archived_at, base + timedelta(days=2))
            self.assertEqual(board[0].layout_name, "TKL")
            self.assertEqual(board[0].date_text, "2026-08-20")
            self.assertIsNotNone(board[0].image_path)
            self.assertGreater(board[0].ratio, 1.0)
            # Number snapshots separately for each device.
            pad = walls[GAMEPAD_DEVICE]
            self.assertEqual([piece.number for piece in pad], [1])
            self.assertEqual(pad[0].device, GAMEPAD_DEVICE)
            self.assertEqual(pad[0].noun, "presses")

    def test_an_archive_from_before_the_clock_still_hangs(self) -> None:
        with TemporaryDataDir() as directory:
            older = directory / storage.SNAPSHOT_DIR_NAME
            older.mkdir(parents=True, exist_ok=True)
            path = older / "keypulse-2026-08-30_132001.json"
            path.write_text(
                json.dumps(
                    {
                        "kind": "reset_snapshot",
                        "archived_at": "2026-08-30T13:20:01+08:00",
                        "covers": {"first_day": "2026-08-26", "last_day": "2026-08-30"},
                        "keys": {"A": 3},
                        "total_keystrokes": 3,
                        "ranking": [{"key": "A", "label": "A", "count": 3}],
                    }
                ),
                encoding="utf-8",
            )
            piece = Snapshot.read(path)
            assert piece is not None
            # Legacy files have no device ID or start timestamp.
            self.assertEqual(piece.device, KEYBOARD_DEVICE)
            self.assertTrue(piece.start_is_day_only)
            self.assertEqual(piece.started_at, datetime(2026, 8, 26))
            self.assertIsNone(piece.image_path)
            self.assertEqual(piece.distinct, 1)

    def test_a_run_hangs_from_its_device_folder_or_from_beside_it(self) -> None:
        """Load both archive formats and suppress duplicate filenames."""
        with TemporaryDataDir() as directory:
            filed = file_a_run(KEYBOARD_DEVICE, "tkl", "A", 4, datetime(2026, 9, 1, 12, 0))
            self.assertEqual(filed.parent.name, "keyboard")
            loose = directory / storage.SNAPSHOT_DIR_NAME / "keypulse-2026-08-30_132001.json"
            loose.write_text(
                json.dumps(
                    {
                        "kind": "reset_snapshot",
                        "archived_at": "2026-08-30T13:20:01+08:00",
                        "keys": {"A": 3},
                        "total_keystrokes": 3,
                    }
                ),
                encoding="utf-8",
            )
            hung = read_snapshots()[KEYBOARD_DEVICE]
            self.assertEqual([piece.json_path.name for piece in hung], [loose.name, filed.name])

            storage.file_loose_runs()
            hung = read_snapshots()[KEYBOARD_DEVICE]
            self.assertEqual([piece.json_path.name for piece in hung], [loose.name, filed.name])
            self.assertTrue(all(piece.json_path.parent.name == "keyboard" for piece in hung))

    def test_a_file_that_is_not_an_archive_is_not_hung(self) -> None:
        with TemporaryDataDir():
            folder = storage.ensure_snapshot_dir()
            (folder / "notes.json").write_text("{\"kind\": \"something else\"}", encoding="utf-8")
            (folder / "broken.json").write_text("{ not json", encoding="utf-8")
            self.assertEqual(read_snapshots()[KEYBOARD_DEVICE], [])


class GalleryPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _window(self) -> MainWindow:
        settings = SettingsStore(frozen=True)
        settings.values = DEFAULT_SETTINGS.copy()
        return MainWindow(
            StatsStore(device=KEYBOARD_DEVICE), StatsStore(device=GAMEPAD_DEVICE), settings
        )

    def test_the_wall_opens_on_the_device_that_was_on_screen(self) -> None:
        with TemporaryDataDir():
            file_a_run(KEYBOARD_DEVICE, "tkl", "A", 5, datetime(2026, 8, 28, 10, 0))
            file_a_run(GAMEPAD_DEVICE, "xbox", "FACE_DOWN", 9, datetime(2026, 8, 29, 10, 0))
            window = self._window()
            window._device_chosen(GAMEPAD_DEVICE)
            window._show_page("gallery")
            self.assertIs(window.pages.currentWidget(), window.gallery)
            self.assertEqual(window.gallery.device, GAMEPAD_DEVICE)
            self.assertEqual(len(window.gallery.cards), 1)
            self.assertEqual(window.gallery.cards[0].snapshot.total, 9)

            window.gallery.show_device(KEYBOARD_DEVICE)
            self.assertEqual(window.gallery.cards[0].snapshot.total, 5)
            window._show_page("monitor")
            self.assertIs(window.pages.currentWidget(), window.live_page)
            window.quitting = True
            window.close()

    def test_a_reset_hangs_its_run_on_the_wall(self) -> None:
        with TemporaryDataDir():
            window = self._window()
            for _ in range(4):
                window.on_key_press("A")
            window._show_page("gallery")
            self.assertEqual(window.gallery.cards, [])

            window._show_page("monitor")
            path = file_a_run(KEYBOARD_DEVICE, "tkl", "A", 4, datetime(2026, 8, 30, 12, 0))
            window.gallery.invalidate(path)
            window._show_page("gallery")
            self.assertEqual(len(window.gallery.cards), 1)
            self.assertTrue(window.gallery.cards[0].fresh)
            window.quitting = True
            window.close()

    def test_a_card_shows_the_picture_it_was_filed_with(self) -> None:
        with TemporaryDataDir():
            path = file_a_run(KEYBOARD_DEVICE, "tkl", "A", 6, datetime(2026, 8, 30, 12, 0))
            piece = Snapshot.read(path)
            assert piece is not None
            card = FrameCard(piece)
            self.assertIsNone(card._thumb)
            card.load()
            self.assertIsNotNone(card._thumb)
            self.assertLessEqual(
                card._thumb.width() / card._thumb.devicePixelRatio(), card.width()
            )

    def test_a_print_is_mounted_with_its_label_below_the_picture(self) -> None:
        """Reserve room for the date and count below the thumbnail."""
        with TemporaryDataDir():
            path = file_a_run(KEYBOARD_DEVICE, "tkl", "A", 6, datetime(2026, 8, 30, 12, 0))
            piece = Snapshot.read(path)
            assert piece is not None
            card = FrameCard(piece, QSize(360, 160))
            self.assertEqual(card.width(), 360 + gallery.PRINT_BORDER * 2)
            self.assertEqual(card.height(), 160 + gallery.PRINT_BORDER + gallery.PRINT_FOOT)
            self.assertGreater(gallery.PRINT_FOOT, gallery.PRINT_BORDER)

    def test_clicking_a_picture_opens_the_run_behind_it(self) -> None:
        with TemporaryDataDir():
            file_a_run(KEYBOARD_DEVICE, "tkl", "A", 6, datetime(2026, 8, 30, 12, 0))
            window = self._window()
            window.resize(1280, 800)
            window.show()
            window._show_page("gallery")
            card = window.gallery.cards[0]
            QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=card.rect().center())
            self.assertEqual(window.gallery.stack.currentIndex(), 1)
            self.assertIs(window.gallery.detail.snapshot, card.snapshot)
            QTest.keyClick(window.gallery, Qt.Key.Key_Escape)
            self.assertEqual(window.gallery.stack.currentIndex(), 0)
            window.quitting = True
            window.close()

    def test_the_album_starts_in_the_top_left_and_fills_to_the_right(self) -> None:
        """Check the grid origin, spacing and wrap order."""
        with TemporaryDataDir():
            base = datetime(2026, 8, 1, 9, 0)
            for day in range(7):
                file_a_run(KEYBOARD_DEVICE, "tkl", "A", 5 + day, base + timedelta(days=day))
            window = self._window()
            window.resize(1440, 900)
            window.show()
            window._show_page("gallery")
            self.app.processEvents()
            cards = window.gallery.cards
            self.assertEqual(len(cards), 7)
            self.assertEqual(cards[0].snapshot.number, 1)
            corner = min(card.x() for card in cards), min(card.y() for card in cards)
            self.assertEqual((cards[0].x(), cards[0].y()), corner)
            self.assertEqual(cards[1].y(), cards[0].y())
            self.assertGreater(cards[1].x(), cards[0].x())
            self.assertEqual({card.size() for card in cards}, {cards[0].size()})
            rows = sorted({card.y() for card in cards})
            self.assertGreater(len(rows), 1)
            first_row = [card for card in cards if card.y() == rows[0]]
            self.assertGreater(len(first_row), 1)
            below = [card for card in cards if card.y() == rows[1]]
            self.assertEqual(below[0].x(), cards[0].x())
            window.quitting = True
            window.close()

    def test_a_print_is_neither_tiny_nor_the_whole_wall(self) -> None:
        with TemporaryDataDir():
            file_a_run(KEYBOARD_DEVICE, "tkl", "A", 9, datetime(2026, 8, 2, 9, 0))
            file_a_run(GAMEPAD_DEVICE, "xbox", "FACE_DOWN", 9, datetime(2026, 8, 2, 9, 5))
            window = self._window()
            window.resize(1440, 900)
            window.show()
            window._show_page("gallery")
            self.app.processEvents()
            for device in (KEYBOARD_DEVICE, GAMEPAD_DEVICE):
                window.gallery.show_device(device)
                self.app.processEvents()
                card = window.gallery.cards[0]
                wall = window.gallery.wall.width()
                self.assertGreater(card.width(), 240)
                self.assertLess(card.width(), wall * 0.62)
                # The frame should fit the image aspect ratio without excess
                # padding.
                opening = (card.width() - gallery.PRINT_BORDER * 2) / (
                    card.height() - gallery.PRINT_BORDER - gallery.PRINT_FOOT
                )
                self.assertAlmostEqual(opening, card.snapshot.ratio, delta=0.06)
            window.quitting = True
            window.close()

    def test_a_full_wall_grows_tall_enough_to_scroll(self) -> None:
        with TemporaryDataDir():
            base = datetime(2026, 8, 1, 9, 0)
            for day in range(12):
                file_a_run(KEYBOARD_DEVICE, "tkl", "A", 5 + day, base + timedelta(days=day))
            window = self._window()
            window.resize(1280, 800)
            window.show()
            window._show_page("gallery")
            self.assertEqual(len(window.gallery.cards), 12)
            wall = window.gallery.wall
            self.assertGreater(wall.minimumHeight(), window.gallery.scroll.viewport().height())
            # Cards must have distinct positions inside the grid.
            spots = {(card.x(), card.y()) for card in window.gallery.cards}
            self.assertEqual(len(spots), 12)
            for card in window.gallery.cards:
                self.assertLessEqual(card.geometry().right(), wall.width())
            window.quitting = True
            window.close()

    def test_an_empty_wall_says_so_in_the_middle_of_the_card(self) -> None:
        """Check the empty-state overlay before and after resize and device changes."""
        with TemporaryDataDir():
            window = self._window()
            window.resize(1280, 800)
            window.show()
            window._show_page("gallery")
            wall = window.gallery.wall
            notice = wall.empty
            self.assertEqual(len(window.gallery.cards), 0)
            self.assertTrue(wall.showing_empty)
            self.assertTrue(notice.isVisible())
            self.assertEqual(notice.size(), wall.size())
            self.assertGreater(wall.width(), 600)
            window.resize(1420, 900)
            self.app.processEvents()
            self.assertEqual(notice.size(), wall.size())
            window.gallery.show_device(GAMEPAD_DEVICE)
            self.app.processEvents()
            self.assertEqual(notice.size(), wall.size())
            window.quitting = True
            window.close()

    def test_a_wall_that_fills_up_puts_the_notice_away(self) -> None:
        with TemporaryDataDir():
            file_a_run(KEYBOARD_DEVICE, "tkl", "A", 7, datetime(2026, 8, 30, 9, 0))
            window = self._window()
            window.resize(1280, 800)
            window.show()
            window._show_page("gallery")
            wall = window.gallery.wall
            self.assertFalse(wall.showing_empty)
            self.assertFalse(wall.empty.isVisible())
            self.assertEqual(len(window.gallery.cards), 1)
            window.quitting = True
            window.close()

    def test_taking_an_exhibit_down_removes_both_of_its_files(self) -> None:
        """Confirming removal must delete both files as well as the gallery entry."""
        with TemporaryDataDir():
            path = file_a_run(KEYBOARD_DEVICE, "tkl", "A", 6, datetime(2026, 8, 30, 12, 0))
            picture = path.with_suffix(".png")
            self.assertTrue(path.exists())
            self.assertTrue(picture.exists())
            window = self._window()
            window._show_page("gallery")
            piece = window.gallery.cards[0].snapshot
            window.gallery.show_detail(piece)
            self.assertEqual(window.gallery.stack.currentIndex(), 1)
            self.assertIn('"total_keystrokes": 6', window.gallery.detail.json_view.toPlainText())
            self.assertIn("2026-08-30", window.gallery.detail.rows["until"].value.text())

            with AnswerTheBox(QMessageBox.ButtonRole.AcceptRole):
                window.gallery.detail._remove()
            self.assertFalse(path.exists())
            self.assertFalse(picture.exists())
            self.assertEqual(window.gallery.cards, [])
            self.assertEqual(window.gallery.stack.currentIndex(), 0)
            window.quitting = True
            window.close()

    def test_cancelling_leaves_the_exhibit_hanging(self) -> None:
        with TemporaryDataDir():
            path = file_a_run(KEYBOARD_DEVICE, "tkl", "A", 6, datetime(2026, 8, 30, 12, 0))
            window = self._window()
            window._show_page("gallery")
            window.gallery.show_detail(window.gallery.cards[0].snapshot)
            with AnswerTheBox(QMessageBox.ButtonRole.RejectRole):
                window.gallery.detail._remove()
            self.assertTrue(path.exists())
            self.assertTrue(path.with_suffix(".png").exists())
            self.assertEqual(len(window.gallery.cards), 1)
            window.quitting = True
            window.close()


    def test_show_file_asks_explorer_for_the_file_not_the_folder(self) -> None:
        """Show File must select the file in Explorer."""
        with TemporaryDataDir():
            path = file_a_run(KEYBOARD_DEVICE, "tkl", "A", 6, datetime(2026, 8, 30, 12, 0))
            window = self._window()
            window._show_page("gallery")
            window.gallery.show_detail(window.gallery.cards[0].snapshot)

            asked: list[str] = []
            saved = gallery.subprocess.run
            gallery.subprocess.run = lambda command, **kwargs: asked.append(command)
            try:
                window.gallery.detail._show_file()
            finally:
                gallery.subprocess.run = saved

            if sys.platform == "win32":
                self.assertEqual(len(asked), 1)
                # Explorer requires a quoted path immediately after /select, even
                # with spaces.
                self.assertIn(f'/select,"{path}"', asked[0])
            window.quitting = True
            window.close()


if __name__ == "__main__":
    unittest.main()
