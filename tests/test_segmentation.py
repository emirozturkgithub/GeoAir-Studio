from importlib.util import find_spec
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.config import ROOT, SEGMENTER_MODEL_PATH
from geoair.segmentation import (
    BackgroundSegmenter,
    DEFAULT_REMOVE_BG_BGR,
    SEGMENTER_WORK_WIDTH,
    composite_background,
    extract_foreground_mask,
)
from geoair.settings import DEFAULT_CAMERA_BG_MODE, sanitize_camera_bg_mode


class _FakeMaskImage:
    def __init__(self, array: np.ndarray):
        self._array = array

    def numpy_view(self) -> np.ndarray:
        return self._array


class _FakeSegmenterResult:
    def __init__(self, confidence_masks):
        self.confidence_masks = confidence_masks


class _FakeImageSegmenter:
    def __init__(self, two_channel: bool = False):
        self.calls: list[tuple[tuple[int, ...], int]] = []
        self.two_channel = two_channel

    def segment_for_video(self, image, timestamp_ms: int):
        arr = image.numpy_view() if hasattr(image, "numpy_view") else np.asarray(image)
        h, w = arr.shape[:2]
        self.calls.append(((h, w), int(timestamp_ms)))
        fg = np.zeros((h, w), dtype=np.float32)
        fg[h // 4 : (3 * h) // 4, w // 4 : (3 * w) // 4] = 1.0
        if self.two_channel:
            bg = 1.0 - fg
            return _FakeSegmenterResult([_FakeMaskImage(bg), _FakeMaskImage(fg)])
        return _FakeSegmenterResult([_FakeMaskImage(fg)])


def _make_test_frame(height: int = 360, width: int = 640) -> np.ndarray:
    """Create a synthetic BGR frame with high-contrast background stripes and solid center speaker."""
    yy, xx = np.indices((height, width))
    stripes = (((xx // 4 + yy // 4) % 2) * 200 + 25).astype(np.uint8)
    frame = np.stack([stripes, 255 - stripes, stripes // 2], axis=2).astype(np.uint8)
    frame[height // 4 : (3 * height) // 4, width // 4 : (3 * width) // 4] = np.array(
        [180, 140, 100], dtype=np.uint8
    )
    return frame


class SegmentationTests(unittest.TestCase):
    def test_config_and_settings_defaults(self):
        self.assertEqual(
            SEGMENTER_MODEL_PATH,
            ROOT / "assets" / "models" / "selfie_segmenter.tflite",
        )
        self.assertEqual(DEFAULT_CAMERA_BG_MODE, "off")
        self.assertEqual(sanitize_camera_bg_mode(None), "off")
        self.assertEqual(sanitize_camera_bg_mode("invalid"), "off")
        self.assertEqual(sanitize_camera_bg_mode(" BLUR "), "blur")
        self.assertEqual(sanitize_camera_bg_mode("remove"), "remove")

    def test_missing_model_falls_back_safely(self):
        with TemporaryDirectory() as tmp:
            missing_path = Path(tmp) / "missing_selfie_segmenter.tflite"
            seg = BackgroundSegmenter(model_path=missing_path)
            self.assertFalse(seg.available)
            frame = _make_test_frame(120, 160)
            out_blur = seg.process(frame, mode="blur")
            out_remove = seg.process(frame, mode="remove")
            self.assertTrue(np.array_equal(out_blur, frame))
            self.assertTrue(np.array_equal(out_remove, frame))

    def test_off_blur_remove_modes_and_caching_with_fake_mask(self):
        frame = _make_test_frame(360, 640)
        fake = _FakeImageSegmenter(two_channel=False)
        seg = BackgroundSegmenter(
            work_width=SEGMENTER_WORK_WIDTH,
            frame_interval=2,
            segmenter=fake,
        )
        self.assertTrue(seg.available)

        # "off" returns exact frame without running inference
        out_off = seg.process(frame, mode="off")
        self.assertTrue(np.array_equal(out_off, frame))
        self.assertEqual(len(fake.calls), 0)

        # "blur" runs downscaled to width=320 and caches every 2 frames
        out_blur_1 = seg.process(frame, mode="blur", timestamp_ms=100)
        out_blur_2 = seg.process(frame, mode="blur", timestamp_ms=133)
        out_blur_3 = seg.process(frame, mode="blur", timestamp_ms=166)
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(fake.calls[0][0][1], SEGMENTER_WORK_WIDTH)
        self.assertEqual(out_blur_1.shape, frame.shape)
        self.assertEqual(out_blur_2.shape, frame.shape)
        self.assertEqual(out_blur_3.shape, frame.shape)
        # Foreground center speaker stays crisp; background corner is smoothed/changed
        self.assertTrue(np.allclose(out_blur_1[180, 320], frame[180, 320], atol=2))
        self.assertGreater(np.mean(np.abs(out_blur_1[:40, :40].astype(np.int16) - frame[:40, :40].astype(np.int16))), 10.0)

        # "remove" blends background to dark neutral studio backdrop while keeping speaker
        seg.reset()
        out_remove = seg.process(frame, mode="remove", timestamp_ms=200)
        self.assertTrue(np.allclose(out_remove[180, 320], frame[180, 320], atol=2))
        self.assertTrue(np.allclose(out_remove[10, 10], np.array(DEFAULT_REMOVE_BG_BGR), atol=2))

        # Custom board backdrop (e.g. green chalkboard) is respected in "remove" mode
        out_chalk = seg.process(frame, mode="remove", backdrop_bgr=(34, 43, 22), timestamp_ms=233)
        self.assertTrue(np.allclose(out_chalk[10, 10], np.array([34, 43, 22]), atol=2))

    def test_extract_two_channel_mask_and_composite_helper(self):
        fake = _FakeImageSegmenter(two_channel=True)
        frame = _make_test_frame(100, 120)
        res = fake.segment_for_video(frame, 10)
        fg = extract_foreground_mask(res)
        self.assertIsNotNone(fg)
        assert fg is not None
        self.assertEqual(fg.shape, (100, 120))
        self.assertAlmostEqual(float(fg[50, 60]), 1.0, places=5)
        self.assertAlmostEqual(float(fg[5, 5]), 0.0, places=5)

        out = composite_background(frame, fg, "remove", backdrop_bgr=(10, 20, 30))
        self.assertTrue(np.array_equal(out[50, 60], frame[50, 60]))
        self.assertTrue(np.array_equal(out[5, 5], np.array([10, 20, 30], dtype=np.uint8)))


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class SegmentationUiSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_env_popover_and_settings_combo_stay_in_sync_and_keep_raw_pixels(self):
        from types import SimpleNamespace
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, default_layout="ders", settings_path=None)
        try:
            self.assertEqual(window._camera_bg_mode, "off")
            self.assertEqual(window.board.camera_bg_mode, "off")
            self.assertEqual(window.camera_bg_select.currentData(), "off")
            self.assertTrue(window._pop_camera_bg_buttons["off"].isChecked())

            # Inject a fake segmenter so display image transforms without needing model file on disk
            fake = _FakeImageSegmenter(two_channel=False)
            window.board.segmenter = BackgroundSegmenter(work_width=320, segmenter=fake)
            raw = _make_test_frame(180, 320)
            window.board.set_frame(SimpleNamespace(pixels=raw.copy(), sequence=1))

            window._pop_camera_bg_buttons["remove"].click()
            self.app.processEvents()
            self.assertEqual(window.camera_bg_select.currentData(), "remove")
            self.assertEqual(window.board.camera_bg_mode, "remove")
            # Raw pixels preserved for tracking / environment checks; display pixels transformed
            self.assertTrue(np.array_equal(window.board._raw_pixels[10, 10], raw[10, 10]))
            self.assertTrue(np.allclose(window.board._pixels[10, 10], np.array(DEFAULT_REMOVE_BG_BGR), atol=2))

            idx_blur = window.camera_bg_select.findData("blur")
            window.camera_bg_select.setCurrentIndex(idx_blur)
            self.app.processEvents()
            self.assertTrue(window._pop_camera_bg_buttons["blur"].isChecked())
            self.assertEqual(window.board.camera_bg_mode, "blur")
        finally:
            window.close()
