import tempfile
import unittest
from pathlib import Path

import numpy as np

from geoair.recorder import BoardVideoRecorder

try:
    import cv2  # noqa: F401
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False


class RecorderTests(unittest.TestCase):
    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_record_mp4_frames_and_stop(self):
        rec = BoardVideoRecorder()
        with tempfile.TemporaryDirectory() as td:
            out = rec.start(Path(td) / "demo_video", size=(320, 180), fps=15.0)
            self.assertTrue(rec.active)
            self.assertEqual(out.suffix, ".mp4")
            frame = np.zeros((180, 320, 3), dtype=np.uint8)
            frame[:, :, 0] = 200
            for _ in range(10):
                self.assertTrue(rec.write_bgr(frame))
            path, frames, elapsed = rec.stop()
            self.assertFalse(rec.active)
            self.assertEqual(path, out)
            self.assertEqual(frames, 10)
            self.assertGreaterEqual(elapsed, 0.0)
            self.assertTrue(out.is_file())
            self.assertGreater(out.stat().st_size, 0)

    def test_inactive_write_and_stop_are_safe(self):
        rec = BoardVideoRecorder()
        self.assertFalse(rec.active)
        self.assertFalse(rec.write_bgr(np.zeros((16, 16, 3), dtype=np.uint8)))
        self.assertEqual(rec.stop(), (None, 0, 0.0))



    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_unicode_turkish_path_recording(self):
        rec = BoardVideoRecorder()
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "Ders_Çözümleri_Öğrenci" / "ışık_deneyi.mp4"
            out = rec.start(dest, size=(320, 180), fps=15.0)
            frame = np.full((180, 320, 3), 80, dtype=np.uint8)
            for _ in range(6):
                self.assertTrue(rec.write_bgr(frame))
            path, frames, _ = rec.stop()
            self.assertEqual(path, out)
            self.assertEqual(frames, 6)
            self.assertTrue(dest.is_file())
            self.assertGreater(dest.stat().st_size, 0)

if __name__ == "__main__":
    unittest.main()
