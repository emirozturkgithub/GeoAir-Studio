import builtins
from importlib.util import find_spec
import os
from pathlib import Path
import sys
import tempfile
from threading import Event
import types
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.config import BOARD_SIZE, ROOT
from geoair.drawing import StrokeEngine
from geoair.gestures import GestureEngine, PALM_ERASER_RELEASE_FRAMES, PenEvent
from geoair.mailbox import LatestFrame, Observations
from geoair.observations import HandObservation
from geoair.pages import render_pdf_to_qimages
from geoair.recorder import BoardVideoRecorder


def _open_palm_obs(ms: int, cx: float = 0.5, cy: float = 0.5) -> HandObservation:
    pts = [(cx, cy)] * 21
    pts[0] = (cx, cy + 0.30)
    pts[9] = (cx, cy)
    pts[5] = (cx - 0.08, cy + 0.02)
    pts[17] = (cx + 0.08, cy + 0.04)
    pts[3] = (cx - 0.12, cy + 0.14)
    pts[4] = (cx - 0.22, cy + 0.02)
    pts[6], pts[8] = (cx - 0.08, cy - 0.14), (cx - 0.08, cy - 0.30)
    pts[10], pts[12] = (cx, cy - 0.16), (cx, cy - 0.32)
    pts[14], pts[16] = (cx + 0.06, cy - 0.14), (cx + 0.06, cy - 0.28)
    pts[18], pts[20] = (cx + 0.12, cy - 0.08), (cx + 0.14, cy - 0.20)
    return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))


def _pinch_obs(ms: int, x: float, y: float, gap: float = 0.01) -> HandObservation:
    pts = [(x, y + 0.08)] * 21
    pts[0] = (x, y + 0.24)
    pts[5] = (x - 0.04, y + 0.06)
    pts[9] = (x, y + 0.06)
    pts[13] = (x + 0.04, y + 0.07)
    pts[17] = (x + 0.08, y + 0.08)
    pts[4] = (x - gap * 0.5, y)
    pts[8] = (x + gap * 0.5, y)
    # Keep middle/ring/pinky flexed so index mode does not misfire either
    pts[12] = (x + 0.01, y + 0.16)
    pts[16] = (x + 0.04, y + 0.17)
    pts[20] = (x + 0.07, y + 0.18)
    return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))


class _FakeSession:
    def __init__(self, alive: bool = True):
        self.frames = LatestFrame()
        self.output = Observations()
        self.stop = Event()
        self._alive = alive
        self.actual = types.SimpleNamespace(size=BOARD_SIZE, fps=30.0, backend="MSMF")
        self.camera = types.SimpleNamespace(
            requested=types.SimpleNamespace(size=BOARD_SIZE, fps=30.0),
            device=types.SimpleNamespace(backend="MSMF"),
            actual_backend="MSMF",
        )

    @property
    def alive(self):
        return self._alive

    def status(self):
        return self.actual, None

    def set_dominant_hand(self, *_args, **_kwargs):
        pass

    def shutdown(self):
        self.stop.set()

    def join(self, _timeout=None):
        return not self._alive


class HighPriorityCoreTests(unittest.TestCase):
    def test_palm_eraser_release_into_pinch_and_dynamic_disable(self):
        engine = GestureEngine(mirror=False, palm_eraser=True)
        for i, cx in enumerate((0.50, 0.56, 0.50, 0.50)):
            engine.update(_open_palm_obs(100 + i * 30, cx=cx, cy=0.5))
        self.assertTrue(engine.palm_erasing)

        # Immediately close into tight pinch right from open palm:
        # Must end palm eraser cleanly WITHOUT starting a spurious non-eraser pinch stroke.
        transition_events = []
        for i in range(PALM_ERASER_RELEASE_FRAMES + 2):
            transition_events.extend(engine.update(_pinch_obs(300 + i * 30, 0.5, 0.5, gap=0.005)))
        self.assertFalse(engine.palm_erasing)
        self.assertTrue(any(e.kind == "end" and e.eraser for e in transition_events))
        self.assertFalse(
            any(e.kind == "begin" and not e.eraser for e in transition_events),
            f"Unexpected pinch begin emitted during palm eraser release: {transition_events}",
        )

        # Dynamic disable while palm_erasing is active must emit end(eraser=True) and clear state
        for i, cx in enumerate((0.50, 0.56, 0.50, 0.50)):
            engine.update(_open_palm_obs(600 + i * 30, cx=cx, cy=0.5))
        self.assertTrue(engine.palm_erasing)
        engine.palm_eraser = False
        disable_events = engine.update(_open_palm_obs(800, cx=0.5, cy=0.5))
        self.assertFalse(engine.palm_erasing)
        self.assertTrue(any(e.kind == "end" and e.eraser for e in disable_events))

    def test_text_tool_hit_test_erase_and_air_handle(self):
        engine = StrokeEngine()
        s = engine.add_text_stroke("Orta Nokta\nİkinci Satır", (300.0, 220.0), color="#1d4ed8", font_size=26)
        self.assertIsNotNone(s)
        sx, sy, ex, ey = s.bounds
        center = ((sx + ex) * 0.5, (sy + ey) * 0.5)

        # Tool == "text" must never draw freehand strokes on air PenEvent
        engine.tool = "text"
        engine.handle(PenEvent("begin", 10, (100.0, 100.0), 0.2), 0.30)
        engine.handle(PenEvent("point", 20, (150.0, 140.0), 0.2), 0.30)
        engine.handle(PenEvent("end", 30, (150.0, 140.0), 0.2), 0.30)
        self.assertEqual(len(engine.strokes), 1)

        # Center hit selects text stroke
        self.assertEqual(engine.select_at(center), s)

        # Erasing through the middle of the text box deletes it
        engine.tool = "eraser"
        engine.eraser_mode = "stroke"
        engine.handle(PenEvent("begin", 40, (center[0] - 5.0, center[1]), None), 0.30)
        engine.handle(PenEvent("point", 50, (center[0] + 5.0, center[1]), None), 0.30)
        engine.finish()
        self.assertEqual(engine.strokes, [])

    def test_packaging_spec_and_bat_configure_src_and_ocr(self):
        spec_text = (ROOT / "geoair.spec").read_text(encoding="utf-8")
        bat_text = (ROOT / "EXE_OLUSTUR.bat").read_text(encoding="utf-8")

        self.assertIn('set "PYTHONPATH=%CD%\\src"', bat_text)
        self.assertLess(
            spec_text.index("sys.path.insert(0, str(SRC_DIR))"),
            spec_text.index('collect_submodules("geoair")'),
        )
        self.assertNotIn("matplotlib.backends.backend_agg", spec_text)
        self.assertIn("onnxruntime", spec_text)
        self.assertIsNotNone(find_spec("geoair.math_engine.ocr"))

    def test_recorder_handles_turkish_dest_and_non_ascii_temp(self):
        class FakeVideoWriter:
            opened_paths = []

            def __init__(self, target, _fourcc, _fps, _size):
                type(self).opened_paths.append(target)
                self._target = Path(target)
                self._closed = False

            def isOpened(self):
                try:
                    str(self._target).encode("ascii")
                    self._target.write_bytes(b"fake-mp4-header")
                    return True
                except UnicodeEncodeError:
                    return False

            def write(self, _frame):
                pass

            def release(self):
                self._closed = True

        fake_cv2 = types.SimpleNamespace(
            VideoWriter=FakeVideoWriter,
            VideoWriter_fourcc=lambda *chars: 0x1234,
            resize=lambda img, size, **_kw: np.zeros((size[1], size[0], 3), dtype=np.uint8),
            INTER_AREA=1,
        )

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            non_ascii_temp = root / "Öğretmen Geçici"
            non_ascii_temp.mkdir()
            ascii_short_dir = root / "SHORTTMP"
            ascii_short_dir.mkdir()
            ascii_fallback_root = root / "ASCIIPUB"
            ascii_fallback_root.mkdir()
            dest = root / "Türkçe Klasör" / "Ders_Çıktı.mp4"

            rec = BoardVideoRecorder()
            with patch.dict(sys.modules, {"cv2": fake_cv2}), patch.object(
                tempfile, "gettempdir", return_value=str(non_ascii_temp)
            ):
                def _fake_mkstemp(prefix="", suffix="", dir=None):
                    d = Path(dir) if dir else non_ascii_temp
                    p = d / f"{prefix}1{suffix}"
                    fd = os.open(p, os.O_CREAT | os.O_RDWR)
                    return fd, str(p)

                with patch.object(tempfile, "mkstemp", side_effect=_fake_mkstemp):
                    # Case A: GetShortPathNameW unavailable -> uses ASCII fallback dir under PUBLIC
                    with patch.object(
                        BoardVideoRecorder, "_windows_short_path", staticmethod(lambda _p: None)
                    ), patch.dict(os.environ, {"PUBLIC": str(ascii_fallback_root)}):
                        out = rec.start(dest, (320, 240), 15.0)
                        self.assertEqual(out, dest)
                        self.assertTrue(
                            all(BoardVideoRecorder._is_ascii_path(Path(p)) for p in FakeVideoWriter.opened_paths)
                        )
                        rec.write_bgr(np.zeros((240, 320, 3), dtype=np.uint8))
                        final_path, frames, _ = rec.stop()
                        self.assertEqual(final_path, dest)
                        self.assertEqual(frames, 1)
                        self.assertTrue(dest.is_file())

                    # Case B: GetShortPathNameW returns ASCII short path for non-ASCII temp file
                    FakeVideoWriter.opened_paths.clear()
                    with patch.object(
                        BoardVideoRecorder,
                        "_windows_short_path",
                        staticmethod(lambda p: str(ascii_short_dir / p.name)),
                    ):
                        rec.start(dest, (320, 240), 15.0)
                        self.assertEqual(FakeVideoWriter.opened_paths[-1], str(ascii_short_dir / "geoair_rec_1.mp4"))
                        rec.stop()


@unittest.skipUnless(find_spec("PySide6") is not None, "PySide6-Essentials kurulu değil.")
class HighPriorityQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_hidden_legacy_toolbar_does_not_trap_clicks_in_ders_or_studio(self):
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            for mode in ("ders", "studio"):
                window.set_layout_mode(mode)
                self.app.processEvents()
                session = _FakeSession()
                window.session = session
                window.accept_from = 0
                # Center of hidden AirToolbar collapse rect (14..64, 330..390)
                nx, ny = 39.0 / BOARD_SIZE[0], 360.0 / BOARD_SIZE[1]
                # Air dwell > 600ms over collapse rect
                window._reset_gesture(discard_inflight=False)
                session.output.publish(_pinch_obs(100, nx, ny, gap=0.06))
                window._tick()
                session.output.publish(_pinch_obs(900, nx, ny, gap=0.06))
                window._tick()
                self.assertTrue(window.toolbar.collapsed, f"{mode} düzeninde gizli AirToolbar açılmamalı")

                # Air pinch over collapse rect must NOT trigger toolbar or uncollapse
                session.output.publish(_pinch_obs(1000, nx, ny, gap=0.005))
                window._tick()
                session.output.publish(_pinch_obs(1060, nx + 0.03, ny, gap=0.005))
                window._tick()
                self.assertFalse(window._toolbar_captured)
                self.assertTrue(window.toolbar.collapsed)
                window.session = None
        finally:
            window.close()

    def test_palm_eraser_begin_over_floating_ui_does_not_click_buttons(self):
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            self.app.processEvents()
            # Draw a stroke so header_clear_btn is armed/clickable if hit
            window.drawing.handle(PenEvent("begin", 1, (200.0, 200.0), 0.18), 0.30)
            window.drawing.handle(PenEvent("point", 2, (320.0, 200.0), 0.18), 0.30)
            window.drawing.finish()

            # Compute normalized coordinates landing directly on header_clear_btn
            btn_center = window.header_clear_btn.mapTo(window._root, window.header_clear_btn.rect().center())
            # Force _board_to_root(pt) to hit header_clear_btn via direct top edge or mocked mapping
            session = _FakeSession()
            window.session = session
            window.accept_from = 0
            window.gesture.palm_eraser = True
            window.gesture.mirror = False
            with patch.object(window, "_board_to_root", return_value=btn_center):
                for i in range(5):
                    session.output.publish(_open_palm_obs(100 + i * 30, cx=0.5, cy=0.5))
                    window._tick()
            self.assertFalse(window._clear_armed)
            self.assertEqual(len(window.drawing.strokes), 1)
            window.session = None
        finally:
            window.close()

    def test_close_lifecycle_stops_timers_and_unblocks_hung_session(self):
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        window._lesson_qtimer.start()
        window._popover_close_timer.start()
        window.equation_panel._validate_timer.start()
        window.close()
        self.assertTrue(window.closing)
        self.assertFalse(window._lesson_qtimer.isActive())
        self.assertFalse(window._popover_close_timer.isActive())
        self.assertFalse(window._autosave_timer.isActive())
        self.assertFalse(window.equation_panel._validate_timer.isActive())

        # Hung camera session must close once deadline expires instead of hanging forever
        w_hung = MainWindow(auto_scan=False, settings_path=None)
        w_hung.show()
        w_hung.session = _FakeSession(alive=True)
        self.assertFalse(w_hung.close())
        self.assertTrue(w_hung.closing)
        self.assertIsNotNone(w_hung._close_deadline_ns)
        w_hung._close_deadline_ns = 1
        w_hung._tick()
        self.assertFalse(w_hung.isVisible())
        self.assertIsNone(w_hung.session)

    def test_pdf_importers_close_all_native_handles(self):
        closed_events = []

        class FakeBitmap:
            def __init__(self, idx):
                self._idx = idx

            def to_pil(self):
                class FakePil:
                    size = (10, 10)

                    def __init__(_s, tag):
                        _s._tag = tag

                    def convert(_s, _mode):
                        return FakePil(f"pil_rgba:{self._idx}")

                    def tobytes(_s, _fmt, _mode):
                        return b"\xff" * (10 * 10 * 4)

                    def close(_s):
                        closed_events.append(_s._tag)

                return FakePil(f"pil_raw:{self._idx}")

            def close(self):
                closed_events.append(f"bitmap:{self._idx}")

        class FakePage:
            def __init__(self, idx, boom=False):
                self._idx = idx
                self._boom = boom

            def render(self, scale=1.0):
                if self._boom:
                    raise RuntimeError("render error")
                return FakeBitmap(self._idx)

            def close(self):
                closed_events.append(f"page:{self._idx}")

        class FakeDoc:
            def __init__(self, _path, boom_on_second=False):
                self._boom = boom_on_second

            def __len__(self):
                return 2

            def __getitem__(self, idx):
                return FakePage(idx, boom=(self._boom and idx == 1))

            def close(self):
                closed_events.append("doc")

        fake_pdfium = types.SimpleNamespace(PdfDocument=lambda p: FakeDoc(p, boom_on_second=False))
        with patch.dict(sys.modules, {"pypdfium2": fake_pdfium}):
            imgs, err = render_pdf_to_qimages("dummy.pdf")
        self.assertIsNone(err)
        self.assertEqual(len(imgs), 2)
        self.assertEqual(
            closed_events,
            [
                "pil_rgba:0", "pil_raw:0", "bitmap:0", "page:0",
                "pil_rgba:1", "pil_raw:1", "bitmap:1", "page:1",
                "doc",
            ],
        )

        # Failure mid-loop still closes opened handles + document
        closed_events.clear()
        fake_pdfium_err = types.SimpleNamespace(PdfDocument=lambda p: FakeDoc(p, boom_on_second=True))
        with patch.dict(sys.modules, {"pypdfium2": fake_pdfium_err}):
            imgs_err, err_msg = render_pdf_to_qimages("dummy.pdf")
        self.assertEqual(imgs_err, [])
        self.assertIn("render error", err_msg or "")
        self.assertIn("page:1", closed_events)
        self.assertIn("doc", closed_events)

        # PyMuPDF fallback closes via context manager
        fitz_ctx = []

        class FakePix:
            width = 4
            height = 4
            stride = 12
            samples = b"\xff" * (12 * 4)

        class FakeFitzDoc:
            def __enter__(self):
                fitz_ctx.append("enter")
                return self

            def __exit__(self, *_):
                fitz_ctx.append("exit")

            def __len__(self):
                return 1

            def __getitem__(self, _idx):
                return types.SimpleNamespace(get_pixmap=lambda **_kw: FakePix())

        real_import = builtins.__import__

        def _deny_pdfium(name, *args, **kwargs):
            if name == "pypdfium2":
                raise ImportError("no pypdfium2")
            return real_import(name, *args, **kwargs)

        fake_fitz = types.SimpleNamespace(open=lambda _p: FakeFitzDoc(), Matrix=lambda a, b: (a, b))
        with patch.dict(sys.modules, {"fitz": fake_fitz}), patch("builtins.__import__", side_effect=_deny_pdfium):
            imgs_f, err_f = render_pdf_to_qimages("dummy.pdf")
        self.assertIsNone(err_f)
        self.assertEqual(len(imgs_f), 1)
        self.assertEqual(fitz_ctx, ["enter", "exit"])

    def test_text_button_checked_state_resets_and_themes_stay_synced(self):
        from geoair.ui import MainWindow, _build_qss

        self.assertEqual(_build_qss("goodnotes"), _build_qss("goodnotes_light"))

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            self.app.processEvents()

            # Text button unchecks cleanly when switching back to pen
            window._select_tool("text")
            self.assertTrue(window.ders_tool_buttons["text"].isChecked())
            self.assertEqual(window.tool.text(), "Metin")
            window._select_tool("pen")
            self.assertFalse(window.ders_tool_buttons["text"].isChecked())
            self.assertTrue(window.ders_tool_buttons["pen"].isChecked())
            self.assertEqual(window.tool.text(), "Kalem")

            # Cycle theme via T handler keeps ui_theme, board.ui_theme, toolbar.theme & contrast synced
            for layout in ("ders", "studio"):
                window.set_layout_mode(layout)
                for _ in range(3):
                    window._cycle_theme()
                    self.app.processEvents()
                    self.assertEqual(window.board.ui_theme, window.ui_theme)
                    self.assertEqual(window.theme_select.currentData(), window.ui_theme)
                    is_light = window.ui_theme == "goodnotes_light"
                    self.assertEqual(window.board._is_light_theme(), is_light)
                    self.assertEqual(window.toolbar.theme, "nordic" if is_light else "obsidian")
                    bg_px = window.board.grab().toImage().pixelColor(60, 60)
                    if is_light:
                        self.assertGreater(bg_px.red(), 200)
                        self.assertNotEqual((window.drawing.color or "").lower(), "#ffffff")
                    else:
                        self.assertLess(bg_px.red(), 40)
                        self.assertNotIn((window.drawing.color or "").lower(), ("#0f172a", "#000000", "#1d1d1f"))

            # notion_dark off-camera pill icon must be dark (#191919), not white
            window.camera_select.addItem("Test Cam", types.SimpleNamespace(index=0, backend="MSMF"))
            window._set_ui_theme("notion_dark")
            img = window.camera_toggle.icon().pixmap(16, 16).toImage()
            opaque_pixels = [
                img.pixelColor(x, y)
                for x in range(img.width())
                for y in range(img.height())
                if img.pixelColor(x, y).alpha() > 180
            ]
            self.assertTrue(opaque_pixels)
            self.assertTrue(all(c.red() < 60 and c.green() < 60 and c.blue() < 60 for c in opaque_pixels))
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
