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

    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_mic_enabled_muxes_with_ffmpeg_and_cleans_temp_files(self):
        import shutil
        import wave
        from unittest.mock import patch

        class _FakeMic:
            def __init__(self):
                self.error = ""
                self.wav_path = None

            def start(self, wav_target: str, wav_path: Path) -> bool:
                self.wav_path = wav_path
                with wave.open(str(wav_path), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(44100)
                    wf.writeframes(b"\x01\x02" * 2048)
                return True

            def stop(self) -> Path | None:
                return self.wav_path

        mux_calls = []

        def _fake_mux(ffmpeg_exe, video_target, audio_target, muxed_target):
            mux_calls.append((ffmpeg_exe, video_target, audio_target, muxed_target))
            shutil.copyfile(video_target, muxed_target)
            return True

        rec = BoardVideoRecorder(
            mic_factory=_FakeMic,
            ffmpeg_finder=lambda: "C:/fake/ffmpeg.exe",
        )
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "Sesli_Çözüm_Öğrenci" / "ders_kaydı.mp4"
            out = rec.start(dest, size=(320, 180), fps=15.0, record_audio=True)
            self.assertTrue(rec.active)
            self.assertTrue(rec.audio_active)
            frame = np.full((180, 320, 3), 90, dtype=np.uint8)
            for _ in range(5):
                rec.write_bgr(frame)
            with patch.object(BoardVideoRecorder, "_mux_video_and_audio", side_effect=_fake_mux):
                path, frames, _ = rec.stop()
            self.assertEqual(path, out)
            self.assertEqual(frames, 5)
            self.assertTrue(rec.audio_merged)
            self.assertIsNone(rec.sidecar_audio_path)
            self.assertEqual(len(mux_calls), 1)
            self.assertTrue(dest.is_file())
            self.assertFalse(dest.with_suffix(".wav").exists())
            # Temp video & wav files must be cleaned up
            self.assertFalse(Path(mux_calls[0][1]).exists())
            self.assertFalse(Path(mux_calls[0][2]).exists())

    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_mic_enabled_without_ffmpeg_saves_mp4_and_sidecar_wav_safely(self):
        import wave

        class _FakeMic:
            def __init__(self):
                self.error = ""
                self.wav_path = None

            def start(self, wav_target: str, wav_path: Path) -> bool:
                self.wav_path = wav_path
                with wave.open(str(wav_path), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(44100)
                    wf.writeframes(b"\x03\x04" * 1024)
                return True

            def stop(self) -> Path | None:
                return self.wav_path

        rec = BoardVideoRecorder(mic_factory=_FakeMic, ffmpeg_finder=lambda: None)
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "sessiz_fallback_çözüm.mp4"
            rec.start(dest, size=(320, 180), fps=15.0, record_audio=True)
            self.assertTrue(rec.audio_active)
            rec.write_bgr(np.full((180, 320, 3), 40, dtype=np.uint8))
            path, frames, _ = rec.stop()
            self.assertEqual(path, dest)
            self.assertEqual(frames, 1)
            self.assertFalse(rec.audio_merged)
            self.assertEqual(rec.sidecar_audio_path, dest.with_suffix(".wav"))
            self.assertTrue(dest.is_file())
            self.assertTrue(dest.with_suffix(".wav").is_file())
            self.assertIn("ffmpeg", rec.last_stop_note.lower())

    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_mic_failure_continues_silent_video_without_crashing(self):
        class _BrokenMic:
            def __init__(self):
                self.error = "Mikrofon bulunamadı"

            def start(self, wav_target: str, wav_path: Path) -> bool:
                return False

            def stop(self) -> Path | None:
                return None

        rec = BoardVideoRecorder(mic_factory=_BrokenMic, ffmpeg_finder=lambda: None)
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "no_mic.mp4"
            rec.start(dest, size=(320, 180), fps=15.0, record_audio=True)
            self.assertTrue(rec.active)
            self.assertFalse(rec.audio_active)
            self.assertIn("Mikrofon", rec.audio_warning)
            rec.write_bgr(np.full((180, 320, 3), 70, dtype=np.uint8))
            path, frames, _ = rec.stop()
            self.assertEqual(path, dest)
            self.assertEqual(frames, 1)
            self.assertTrue(dest.is_file())
            self.assertFalse(dest.with_suffix(".wav").exists())

    def test_ui_record_mic_toggle_persists_in_settings(self):
        from importlib.util import find_spec
        import json
        import os

        if find_spec("PySide6") is None:
            self.skipTest("PySide6-Essentials kurulu değil.")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from geoair.ui import MainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "geoair_settings.json"
            win1 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                self.assertFalse(win1.record_mic_btn.isChecked())
                self.assertFalse(win1._mic_toast.isVisible())
                self.assertNotIn("🎤", win1.record_mic_btn.text())
                self.assertNotIn("🔇", win1.record_mic_btn.text())
                self.assertFalse(win1.record_mic_btn.icon().isNull())
                win1.record_mic_btn.click()
                app.processEvents()
                self.assertTrue(win1.record_mic_btn.isChecked())
                self.assertEqual(win1.record_mic_btn.text(), "Mikrofon")
                self.assertFalse(win1.record_mic_btn.icon().isNull())
            finally:
                win1.close()

            saved = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertTrue(saved.get("record_mic"))

            win2 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                self.assertTrue(win2.record_mic_btn.isChecked())
                self.assertTrue(win2._record_mic_enabled)
                self.assertFalse(win2._mic_toast.isVisible())
            finally:
                win2.close()

    def test_mic_vector_icon_themes_and_top_right_toast(self):
        from importlib.util import find_spec
        import os

        if find_spec("PySide6") is None:
            self.skipTest("PySide6-Essentials kurulu değil.")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QSize, Qt
        from PySide6.QtWidgets import QApplication
        from geoair.ui import MainWindow, UI_THEME_ORDER

        app = QApplication.instance() or QApplication([])
        win = MainWindow(auto_scan=False, settings_path=None)
        try:
            win.resize(1280, 760)
            win.show()
            app.processEvents()

            # Initial startup must NOT show microphone toast unnecessarily and must have zero emojis
            self.assertFalse(win._mic_toast.isVisible())
            self.assertNotIn("🎤", win.record_mic_btn.text())
            self.assertNotIn("🔇", win.record_mic_btn.text())
            self.assertFalse(win.record_mic_btn.icon().isNull())
            off_pm = win.record_mic_btn.icon().pixmap(QSize(16, 16), 2.0)
            self.assertEqual(off_pm.devicePixelRatio(), 2.0)
            self.assertEqual(off_pm.size(), QSize(32, 32))

            # Toggle ON -> shows "Mikrofon açık" at top-right below header bar, transparent to mouse
            win.record_mic_btn.click()
            app.processEvents()
            self.assertTrue(win._mic_toast.isVisible())
            self.assertEqual(win._mic_toast._text_label.text(), "Mikrofon açık")
            self.assertTrue(win._mic_toast.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
            self.assertEqual(win._mic_toast.focusPolicy(), Qt.FocusPolicy.NoFocus)
            on_pm = win.record_mic_btn.icon().pixmap(QSize(16, 16), 2.0)
            self.assertEqual(on_pm.devicePixelRatio(), 2.0)
            self.assertEqual(on_pm.size(), QSize(32, 32))
            self.assertNotEqual(off_pm.toImage(), on_pm.toImage())

            geo = win._mic_toast.geometry()
            self.assertGreaterEqual(geo.top(), win.header_bar.height())
            self.assertGreaterEqual(win._root.width() - geo.right() - 1, 14)
            self.assertLessEqual(win._root.width() - geo.right() - 1, 24)

            # Toggle OFF on the same toast instance -> updates text cleanly & keeps top-right alignment on resize
            toast_obj = win._mic_toast
            win.record_mic_btn.click()
            app.processEvents()
            self.assertIs(win._mic_toast, toast_obj)
            self.assertTrue(win._mic_toast.isVisible())
            self.assertEqual(win._mic_toast._text_label.text(), "Mikrofon kapalı")

            win.resize(1440, 900)
            app.processEvents()
            geo2 = win._mic_toast.geometry()
            self.assertGreaterEqual(win._root.width() - geo2.right() - 1, 14)
            self.assertLessEqual(win._root.width() - geo2.right() - 1, 24)

            # Works and renders cleanly across all 3 themes
            for theme_id in UI_THEME_ORDER:
                win._set_ui_theme(theme_id)
                win._show_mic_toast(True)
                app.processEvents()
                snap = win._mic_toast.grab()
                self.assertFalse(snap.isNull())
                self.assertFalse(win.record_mic_btn.icon().isNull())
        finally:
            win.close()

if __name__ == "__main__":
    unittest.main()
