import sys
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

    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_write_bgr_preserves_aspect_ratio_without_squashing_wide_board_frame(self):
        rec = BoardVideoRecorder()
        with tempfile.TemporaryDirectory() as td:
            out = rec.start(Path(td) / "aspect_safe.mp4", size=(1280, 720), fps=15.0)
            # Wide board frame (1280x620, ratio 2.065 vs 1.778 -> >2% difference) with a centered 200x200 square
            frame = np.zeros((620, 1280, 3), dtype=np.uint8)
            frame[210:410, 540:740] = (255, 255, 255)
            fitted = rec._fit_frame_bgr(frame)
            self.assertEqual(fitted.shape, (720, 1280, 3))
            # White square must retain its 1:1 aspect ratio (never stretched vertically into 200x232)
            ys, xs = np.where(fitted[:, :, 0] > 200)
            sq_w = int(xs.max() - xs.min() + 1)
            sq_h = int(ys.max() - ys.min() + 1)
            self.assertAlmostEqual(sq_w / max(sq_h, 1), 1.0, delta=0.02)
            # Top & bottom letterbox padding bars exist (~50 px each)
            self.assertEqual(int(ys.min()), 260)
            self.assertEqual(int(ys.max()), 459)
            self.assertTrue(rec.write_bgr(frame))
            path, frames, _ = rec.stop()
            self.assertEqual(path, out)
            self.assertEqual(frames, 1)
            self.assertTrue(out.is_file())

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

        def _fake_mux(ffmpeg_exe, video_target, audio_target, muxed_target, clean_audio=False):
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

    def test_recording_quality_presets_resolution_and_fps(self):
        from geoair.recorder import RECORDING_QUALITY_PRESETS

        self.assertEqual(list(RECORDING_QUALITY_PRESETS), ["lite", "standard", "high"])
        self.assertEqual(RECORDING_QUALITY_PRESETS["lite"], ("Hafif (720p · 15 FPS)", (1280, 720), 15.0))
        self.assertEqual(
            RECORDING_QUALITY_PRESETS["standard"],
            ("Standart (720p · 30 FPS — Önerilen)", (1280, 720), 30.0),
        )
        self.assertEqual(RECORDING_QUALITY_PRESETS["high"], ("Yüksek (1080p · 30 FPS)", (1920, 1080), 30.0))

    def test_clean_audio_ffmpeg_args_and_fallback_to_unfiltered(self):
        from unittest.mock import patch

        cmd = BoardVideoRecorder._build_mux_command("ff", "v.mp4", "a.wav", "o.mp4", True)
        self.assertIn("-af", cmd)
        af_val = cmd[cmd.index("-af") + 1]
        self.assertEqual(af_val, "highpass=f=80,afftdn=nr=10:nf=-50")
        self.assertNotIn("loudnorm", af_val)
        self.assertNotIn("lowpass", af_val)
        self.assertIn("afftdn", af_val)
        self.assertNotIn("-af", BoardVideoRecorder._build_mux_command("ff", "v.mp4", "a.wav", "o.mp4", False))

        # Filtered run succeeds -> single ffmpeg call
        with patch.object(BoardVideoRecorder, "_run_ffmpeg", return_value=True) as run:
            self.assertTrue(BoardVideoRecorder._mux_video_and_audio("ff", "v", "a", "o", clean_audio=True))
            self.assertEqual(run.call_count, 1)
            self.assertIn("-af", run.call_args_list[0].args[0])

        # Filtered run fails -> automatic unfiltered retry keeps the recording
        with patch.object(BoardVideoRecorder, "_run_ffmpeg", side_effect=[False, True]) as run:
            self.assertTrue(BoardVideoRecorder._mux_video_and_audio("ff", "v", "a", "o", clean_audio=True))
            self.assertEqual(run.call_count, 2)
            self.assertIn("-af", run.call_args_list[0].args[0])
            self.assertNotIn("-af", run.call_args_list[1].args[0])

        # clean_audio=False never filters; both failing returns False
        with patch.object(BoardVideoRecorder, "_run_ffmpeg", return_value=False) as run:
            self.assertFalse(BoardVideoRecorder._mux_video_and_audio("ff", "v", "a", "o", clean_audio=False))
            self.assertEqual(run.call_count, 1)

    def test_sounddevice_uses_high_latency_and_falls_back_when_unsupported(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from geoair.recorder import _MicrophoneRecorder

        seen_kwargs = []

        class _OkStream:
            samplerate = 48000

            def __init__(self, **kw):
                seen_kwargs.append(dict(kw))

            def start(self):
                pass

            def stop(self):
                pass

            def close(self):
                pass

        fake_sd = SimpleNamespace(
            query_devices=lambda *a, **k: [{"name": "Mic", "max_input_channels": 1, "default_samplerate": 48000.0}],
            InputStream=_OkStream,
        )
        with tempfile.TemporaryDirectory() as td, patch.dict(sys.modules, {"sounddevice": fake_sd}):
            mic = _MicrophoneRecorder()
            wav_p = Path(td) / "hi.wav"
            self.assertTrue(mic.start(str(wav_p), wav_p))
            mic.stop()
        self.assertEqual(len(seen_kwargs), 1)
        self.assertEqual(seen_kwargs[0].get("latency"), "high")

        # Fallback when InputStream rejects latency parameter
        fallback_calls = []

        class _NoLatencyStream:
            samplerate = 48000

            def __init__(self, **kw):
                fallback_calls.append("latency" in kw)
                if "latency" in kw:
                    raise TypeError("unexpected keyword argument 'latency'")

            def start(self):
                pass

            def stop(self):
                pass

            def close(self):
                pass

        fake_sd_fb = SimpleNamespace(
            query_devices=lambda *a, **k: [{"name": "Mic", "max_input_channels": 1, "default_samplerate": 48000.0}],
            InputStream=_NoLatencyStream,
        )
        with tempfile.TemporaryDirectory() as td, patch.dict(sys.modules, {"sounddevice": fake_sd_fb}):
            mic = _MicrophoneRecorder()
            wav_p = Path(td) / "fb.wav"
            self.assertTrue(mic.start(str(wav_p), wav_p))
            mic.stop()
        self.assertEqual(fallback_calls, [True, False])

    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_clean_audio_denoises_wav_even_without_ffmpeg(self):
        import wave

        sr = 44100
        t = np.arange(sr * 2, dtype=np.float32) / sr
        rng = np.random.default_rng(11)
        noise = 0.05 * rng.standard_normal(t.size).astype(np.float32) + 0.03 * np.sin(2 * np.pi * 50 * t)
        speech = np.zeros_like(t)
        speech_mask = (t >= 0.7) & (t <= 1.4)
        speech[speech_mask] = 0.30 * np.sin(2 * np.pi * 440 * t[speech_mask])
        raw_pcm = np.round(np.clip(noise + speech, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()

        class _NoisyMic:
            error = ""

            def start(self, wav_target, wav_path):
                self.wav_path = wav_path
                with wave.open(str(wav_path), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(sr)
                    wf.writeframes(raw_pcm)
                return True

            def stop(self):
                return self.wav_path

        quiet_mask = (t >= 0.1) & (t <= 0.55)
        with tempfile.TemporaryDirectory() as td:
            # clean_audio=True without ffmpeg -> sidecar WAV must be visibly denoised
            rec_clean = BoardVideoRecorder(mic_factory=_NoisyMic, ffmpeg_finder=lambda: None)
            dest_clean = Path(td) / "cleaned.mp4"
            rec_clean.start(dest_clean, size=(320, 180), fps=15.0, record_audio=True, clean_audio=True)
            rec_clean.write_bgr(np.full((180, 320, 3), 40, dtype=np.uint8))
            rec_clean.stop()
            self.assertTrue(rec_clean.audio_cleaned)
            self.assertIn("Temiz ses", rec_clean.last_stop_note)
            with wave.open(str(dest_clean.with_suffix(".wav")), "rb") as rf:
                cleaned = np.frombuffer(rf.readframes(rf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0

            # clean_audio=False without ffmpeg -> sidecar WAV stays identical to raw input
            rec_raw = BoardVideoRecorder(mic_factory=_NoisyMic, ffmpeg_finder=lambda: None)
            dest_raw = Path(td) / "raw.mp4"
            rec_raw.start(dest_raw, size=(320, 180), fps=15.0, record_audio=True, clean_audio=False)
            rec_raw.write_bgr(np.full((180, 320, 3), 40, dtype=np.uint8))
            rec_raw.stop()
            self.assertFalse(rec_raw.audio_cleaned)
            with wave.open(str(dest_raw.with_suffix(".wav")), "rb") as rf:
                untouched = np.frombuffer(rf.readframes(rf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0

        rms_raw_noise = float(np.sqrt(np.mean(untouched[quiet_mask] ** 2)))
        rms_clean_noise = float(np.sqrt(np.mean(cleaned[quiet_mask] ** 2)))
        rms_clean_speech = float(np.sqrt(np.mean(cleaned[speech_mask] ** 2)))
        self.assertLess(rms_clean_noise, rms_raw_noise * 0.25)  # > 12 dB noise reduction
        self.assertGreater(rms_clean_speech, 0.15)  # speech preserved clearly

    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_stop_passes_clean_audio_flag_to_mux(self):
        import shutil
        import wave
        from unittest.mock import patch

        class _FakeMic:
            error = ""

            def start(self, wav_target, wav_path):
                self.wav_path = wav_path
                with wave.open(str(wav_path), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(44100)
                    wf.writeframes(b"\x01\x02" * 1024)
                return True

            def stop(self):
                return self.wav_path

        for flag in (True, False):
            with self.subTest(clean_audio=flag):
                seen = []

                def _fake(ff, v, a, m, clean_audio=False):
                    seen.append(clean_audio)
                    shutil.copyfile(v, m)
                    return True

                rec = BoardVideoRecorder(mic_factory=_FakeMic, ffmpeg_finder=lambda: "ff")
                with tempfile.TemporaryDirectory() as td:
                    rec.start(Path(td) / "c.mp4", size=(320, 180), fps=30.0, record_audio=True, clean_audio=flag)
                    rec.write_bgr(np.full((180, 320, 3), 50, dtype=np.uint8))
                    with patch.object(BoardVideoRecorder, "_mux_video_and_audio", side_effect=_fake):
                        rec.stop()
                self.assertEqual(seen, [flag])

    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_background_writer_queue_is_bounded_drops_old_frames_and_stops_cleanly(self):
        import threading
        import time

        rec = BoardVideoRecorder()
        with tempfile.TemporaryDirectory() as td:
            out = rec.start(Path(td) / "q.mp4", size=(320, 180), fps=30.0)
            thread = rec._writer_thread
            self.assertIsNotNone(thread)
            self.assertEqual(rec._frame_queue.maxsize, 4)
            # Stall the writer thread so the bounded queue must start dropping the oldest frames
            gate = threading.Event()
            real_write = rec._writer.write

            class _SlowWriter:
                def write(self_inner, frame):
                    gate.wait(2.0)
                    real_write(frame)

                def release(self_inner):
                    rec_writer_release()

            rec_writer = rec._writer
            rec_writer_release = rec_writer.release
            slow = _SlowWriter()
            # swap the writer used by the already running thread via a fresh thread
            rec._frame_queue.put(None)
            thread.join(2.0)
            rec._frame_queue = __import__("queue").Queue(maxsize=4)
            rec._writer_thread = threading.Thread(
                target=rec._writer_loop, args=(slow, rec._frame_queue), daemon=True
            )
            rec._writer_thread.start()
            frame = np.full((180, 320, 3), 120, dtype=np.uint8)
            t0 = time.monotonic()
            for _ in range(20):
                self.assertTrue(rec.write_bgr(frame))
            self.assertLess(time.monotonic() - t0, 1.0)  # caller never blocks
            self.assertLessEqual(rec._frame_queue.qsize(), 4)
            self.assertGreater(rec.dropped_frames, 0)
            gate.set()
            path, frames, _ = rec.stop()
            self.assertEqual(path, out)
            self.assertEqual(frames, 20)
            self.assertFalse(rec._writer_thread is not None and rec._writer_thread.is_alive())
            self.assertTrue(out.is_file())

    def test_record_quality_settings_sanitizers(self):
        from geoair.settings import sanitize_record_clean_audio, sanitize_record_quality

        for good in ("lite", "standard", "high"):
            self.assertEqual(sanitize_record_quality(good), good)
        for bad in (None, "ultra", 3, [], True):
            self.assertEqual(sanitize_record_quality(bad), "standard")
        self.assertTrue(sanitize_record_clean_audio(None))
        self.assertTrue(sanitize_record_clean_audio("no"))
        self.assertFalse(sanitize_record_clean_audio(False))

    def test_ui_single_record_button_popover_and_quality_persistence(self):
        from importlib.util import find_spec
        import json
        import os

        if find_spec("PySide6") is None:
            self.skipTest("PySide6-Essentials kurulu değil.")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication, QPushButton
        from geoair.ui import MainWindow, UI_THEME_ORDER

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "geoair_settings.json"
            win = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                win.resize(1280, 760)
                win.show()
                app.processEvents()
                # Single compact record button in header; mic button lives only inside the popover
                header_buttons = [
                    win.header_bar.layout().itemAt(i).widget()
                    for i in range(win.header_bar.layout().count())
                    if win.header_bar.layout().itemAt(i).widget() is not None
                ]
                self.assertIn(win.record_btn, header_buttons)
                self.assertNotIn(win.record_mic_btn, header_buttons)
                self.assertEqual(win.record_btn.text().strip(), "Kayıt")
                self.assertFalse(win.record_btn.icon().isNull())
                self.assertIs(win.record_mic_btn.parent(), win._record_popover)
                self.assertEqual(win._record_quality, "standard")
                self.assertTrue(win._record_clean_audio)

                # Clicking the record button opens the popover instead of starting recording
                win.record_btn.click()
                app.processEvents()
                self.assertTrue(win._record_popover.isVisible())
                self.assertFalse(win._recorder.active)
                self.assertEqual(set(win._record_popover.quality_buttons), {"lite", "standard", "high"})
                self.assertTrue(win._record_popover.quality_buttons["standard"].isChecked())
                self.assertIn("720p · 30 FPS", win._record_popover.quality_buttons["standard"].text())
                self.assertIn("1080p", win._record_popover.quality_buttons["high"].text())

                # Pick quality, toggle mic + clean audio
                win._record_popover.quality_buttons["high"].click()
                self.assertEqual(win._record_quality, "high")
                win.record_mic_btn.click()
                app.processEvents()
                self.assertTrue(win._record_mic_enabled)
                self.assertFalse(hasattr(win, "_mic_toast"))
                self.assertEqual(win._record_popover.mic_state_label.text(), "Açık")
                win.record_clean_check.click()
                self.assertFalse(win._record_clean_audio)

                for theme_id in UI_THEME_ORDER:
                    win._set_ui_theme(theme_id)
                    self.assertFalse(win._record_popover.grab().isNull())
                win._record_popover.hide()
                win.close()

                saved = json.loads(cfg.read_text(encoding="utf-8"))
                self.assertEqual(saved.get("record_quality"), "high")
                self.assertFalse(saved.get("record_clean_audio"))
                self.assertTrue(saved.get("record_mic"))

                win2 = MainWindow(auto_scan=False, settings_path=cfg)
                try:
                    self.assertEqual(win2._record_quality, "high")
                    self.assertTrue(win2._record_popover.quality_buttons["high"].isChecked())
                    self.assertFalse(win2.record_clean_check.isChecked())
                    self.assertTrue(win2.record_mic_btn.isChecked())
                finally:
                    win2.close()
            finally:
                win.close()

    def test_ui_start_from_popover_uses_quality_fps_and_live_capsule(self):
        from importlib.util import find_spec
        import os
        from unittest.mock import patch

        if find_spec("PySide6") is None:
            self.skipTest("PySide6-Essentials kurulu değil.")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from geoair.ui import MainWindow

        app = QApplication.instance() or QApplication([])
        win = MainWindow(auto_scan=False, settings_path=None)
        try:
            win.show()
            app.processEvents()
            win._record_popover.quality_buttons["lite"].click()
            calls = []

            def _fake_start(
                path,
                size,
                fps=15.0,
                *,
                record_audio=False,
                clean_audio=True,
                audio_device="",
                keep_separate_mp3=False,
                wall_clock_sync=False,
            ):
                calls.append((size, fps, record_audio, clean_audio, audio_device, keep_separate_mp3))
                win._recorder._writer = object()
                win._recorder.audio_active = record_audio
                from pathlib import Path as _P
                return _P(path)

            win.record_btn.click()
            with patch("geoair.ui.QFileDialog.getSaveFileName", return_value=("x.mp4", "")), \
                    patch.object(win._recorder, "start", side_effect=_fake_start):
                win._record_popover.start_btn.click()
                app.processEvents()
            self.assertFalse(win._record_popover.isVisible())
            self.assertEqual(len(calls), 1)
            rec_size, fps, rec_audio, clean_audio, audio_dev, keep_mp3 = calls[0]
            self.assertEqual(rec_size[1], 720)
            self.assertEqual(rec_size[0] % 2, 0)
            bw, bh = win.board.width(), win.board.height()
            if bw > 0 and bh > 0:
                self.assertAlmostEqual(rec_size[0] / rec_size[1], bw / bh, delta=0.02)
            self.assertEqual((fps, rec_audio, clean_audio, audio_dev, keep_mp3), (15.0, False, True, "", False))
            self.assertEqual(win._record_timer.interval(), 67)
            self.assertEqual(win.record_btn.text(), "00:00")
            self.assertIn("#dc2626", win.record_btn.styleSheet())
            self.assertFalse(win.record_btn.icon().isNull())
            win._recorder._writer = None  # leave as inactive for clean close
            win._record_timer.stop()
        finally:
            win.close()

    def test_list_audio_input_devices_default_first_and_filters_inputs(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch
        from geoair.recorder import list_audio_input_devices

        fake_sd = SimpleNamespace(
            query_devices=lambda: [
                {"name": "Speakers", "max_input_channels": 0, "max_output_channels": 2},
                {"name": "USB Studio Mic", "max_input_channels": 1},
                {"name": "USB Studio Mic", "max_input_channels": 2},  # duplicate across host APIs
                {"name": "Headset Mic", "max_input_channels": 1},
            ]
        )
        with patch.dict(sys.modules, {"sounddevice": fake_sd}):
            devs = list_audio_input_devices()
        self.assertEqual(
            devs,
            [
                ("", "Varsayılan Mikrofon"),
                ("USB Studio Mic", "USB Studio Mic"),
                ("Headset Mic", "Headset Mic"),
            ],
        )

        # Error while querying falls back cleanly to default-only list
        broken_sd = SimpleNamespace(query_devices=lambda: (_ for _ in ()).throw(RuntimeError("boom")))
        with patch.dict(sys.modules, {"sounddevice": broken_sd}):
            self.assertEqual(list_audio_input_devices(), [("", "Varsayılan Mikrofon")])

    def test_windows_wasapi_filters_out_disabled_and_virtual_devices(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch
        from geoair.recorder import _MicrophoneRecorder, list_audio_input_devices

        hostapis = [
            {"name": "MME", "default_input_device": 0},
            {"name": "Windows DirectSound", "default_input_device": 2},
            {"name": "Windows WASAPI", "default_input_device": 4},
            {"name": "Windows WDM-KS", "default_input_device": 5},
        ]
        devices = [
            {"name": "Microsoft Sound Mapper - Input", "hostapi": 0, "max_input_channels": 2},
            {"name": "Stereo Mix (Realtek)", "hostapi": 0, "max_input_channels": 2},
            {"name": "Primary Sound Capture Driver", "hostapi": 1, "max_input_channels": 2},
            {"name": "Steam Streaming Microphone", "hostapi": 3, "max_input_channels": 1},
            {"name": "Microphone Array (Realtek(R) Audio)", "hostapi": 2, "max_input_channels": 2, "default_samplerate": 48000.0},
            {"name": "Mic in at front panel (black)", "hostapi": 3, "max_input_channels": 2},
        ]
        fake_sd = SimpleNamespace(
            query_hostapis=lambda: hostapis,
            query_devices=lambda idx=None, kind=None: devices[idx] if isinstance(idx, int) else devices,
        )
        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"sounddevice": fake_sd}):
            listed = list_audio_input_devices()
            default_idx = _MicrophoneRecorder._resolve_sounddevice(fake_sd, "")
            named_idx = _MicrophoneRecorder._resolve_sounddevice(fake_sd, "Microphone Array (Realtek(R) Audio)")

        self.assertEqual(
            listed,
            [
                ("", "Varsayılan Mikrofon"),
                ("Microphone Array (Realtek(R) Audio)", "Microphone Array (Realtek(R) Audio)"),
            ],
        )
        self.assertEqual(default_idx, 4)
        self.assertEqual(named_idx, 4)

    def test_native_48000hz_samplerate_and_stereo_downmix_to_wav_header(self):
        import sys
        import wave
        from types import SimpleNamespace
        from unittest.mock import patch
        from geoair.recorder import _MicrophoneRecorder

        hostapis = [{"name": "Windows WASAPI", "default_input_device": 0}]
        devices = [
            {
                "name": "Microphone Array (Realtek(R) Audio)",
                "hostapi": 0,
                "max_input_channels": 2,
                "default_samplerate": 48000.0,
            }
        ]
        stream_calls = []

        class _NativeStream:
            def __init__(self, **kw):
                stream_calls.append((kw.get("device"), kw.get("samplerate"), kw.get("channels")))
                if kw.get("channels") == 1:
                    raise RuntimeError("WASAPI stereo-only mic")
                self.samplerate = kw["samplerate"]
                self._cb = kw["callback"]

            def start(self):
                # Feed stereo int16 frame (left=2000, right=4000 -> mono average 3000)
                stereo = np.tile(np.array([[2000, 4000]], dtype=np.int16), (512, 1))
                self._cb(stereo, 512, None, None)

            def stop(self):
                pass

            def close(self):
                pass

        fake_sd = SimpleNamespace(
            query_hostapis=lambda: hostapis,
            query_devices=lambda idx=None, kind=None: devices[idx] if isinstance(idx, int) else devices[0],
            InputStream=_NativeStream,
        )
        with tempfile.TemporaryDirectory() as td, \
                patch.object(sys, "platform", "win32"), \
                patch.dict(sys.modules, {"sounddevice": fake_sd}):
            mic = _MicrophoneRecorder()
            wav_p = Path(td) / "native48k.wav"
            self.assertTrue(mic.start(str(wav_p), wav_p))
            saved = mic.stop()
            self.assertEqual(saved, wav_p)
            with wave.open(str(wav_p), "rb") as rf:
                self.assertEqual(rf.getframerate(), 48000)
                self.assertEqual(rf.getnchannels(), 1)
                pcm = np.frombuffer(rf.readframes(rf.getnframes()), dtype="<i2")
            self.assertEqual(pcm.size, 512)
            self.assertEqual(int(pcm[0]), 3000)
        self.assertEqual(stream_calls, [(0, 48000, 1), (0, 48000, 2)])

    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_no_double_filtering_when_ffmpeg_handles_clean_audio(self):
        import shutil
        import wave
        from unittest.mock import patch

        class _FakeMic:
            error = ""
            audio_device = ""

            def start(self, wav_target, wav_path):
                self.wav_path = wav_path
                with wave.open(str(wav_path), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(48000)
                    wf.writeframes(b"\x01\x02" * 4096)
                return True

            def stop(self):
                return self.wav_path

        def _fake_mux(ff, v, a, m, clean_audio=False):
            shutil.copyfile(v, m)
            return True

        rec = BoardVideoRecorder(mic_factory=_FakeMic, ffmpeg_finder=lambda: "C:/fake/ffmpeg.exe")
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "no_double.mp4"
            rec.start(dest, size=(320, 180), fps=15.0, record_audio=True, clean_audio=True)
            rec.write_bgr(np.full((180, 320, 3), 60, dtype=np.uint8))
            with patch.object(BoardVideoRecorder, "_denoise_wav_file") as denoise_mock, \
                    patch.object(BoardVideoRecorder, "_mux_video_and_audio", side_effect=_fake_mux) as mux_mock:
                rec.stop()
            denoise_mock.assert_not_called()
            mux_mock.assert_called_once()
            self.assertTrue(mux_mock.call_args.kwargs["clean_audio"])
            self.assertTrue(rec.audio_merged)
            self.assertTrue(rec.audio_cleaned)

    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_audio_device_forwarding_and_sounddevice_fallback(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch
        from geoair.recorder import _MicrophoneRecorder

        captured_devices = []

        class _CaptureMic:
            error = ""
            audio_device = ""

            def start(self, wav_target, wav_path):
                captured_devices.append(self.audio_device)
                return False

            def stop(self):
                return None

        rec = BoardVideoRecorder(mic_factory=_CaptureMic, ffmpeg_finder=lambda: None)
        with tempfile.TemporaryDirectory() as td:
            rec.start(Path(td) / "dev.mp4", size=(320, 180), fps=15.0, record_audio=True, audio_device="USB Mic")
            rec.stop()
        self.assertEqual(captured_devices, ["USB Mic"])

        # _MicrophoneRecorder tries selected device first, then falls back to default (None)
        opened = []

        class _FakeStream:
            def __init__(self, **kw):
                dev = kw.get("device")
                opened.append(dev)
                if dev is not None:
                    raise RuntimeError("device busy")

            def start(self):
                pass

            def stop(self):
                pass

            def close(self):
                pass

        fake_sd = SimpleNamespace(
            query_devices=lambda: [{"name": "USB Mic", "max_input_channels": 1}],
            InputStream=_FakeStream,
        )
        with tempfile.TemporaryDirectory() as td, patch.dict(sys.modules, {"sounddevice": fake_sd}):
            mic = _MicrophoneRecorder(audio_device="USB Mic")
            wav_p = Path(td) / "m.wav"
            self.assertTrue(mic.start(str(wav_p), wav_p))
            mic.stop()
        self.assertEqual(opened, [0, None])

    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_keep_separate_mp3_false_and_true_with_real_ffmpeg(self):
        import wave
        from geoair.recorder import find_ffmpeg_executable

        ffmpeg_exe = find_ffmpeg_executable()
        self.assertIsNotNone(ffmpeg_exe)
        self.assertTrue(Path(ffmpeg_exe).is_file())

        sr = 44100
        t = np.arange(sr // 2, dtype=np.float32) / sr
        tone = np.round(0.25 * np.sin(2 * np.pi * 440 * t) * 32767.0).astype("<i2").tobytes()

        class _ToneMic:
            error = ""
            audio_device = ""

            def start(self, wav_target, wav_path):
                self.wav_path = wav_path
                with wave.open(str(wav_path), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(sr)
                    wf.writeframes(tone)
                return True

            def stop(self):
                return self.wav_path

        frame = np.full((180, 320, 3), 100, dtype=np.uint8)
        with tempfile.TemporaryDirectory() as td:
            # 1) keep_separate_mp3=False -> single muxed .mp4, no .mp3, no .wav left behind
            rec1 = BoardVideoRecorder(mic_factory=_ToneMic)
            out1 = Path(td) / "tek_video.mp4"
            rec1.start(out1, size=(320, 180), fps=15.0, record_audio=True, clean_audio=True, keep_separate_mp3=False)
            for _ in range(8):
                rec1.write_bgr(frame)
            p1, _, _ = rec1.stop()
            self.assertEqual(p1, out1)
            self.assertTrue(rec1.audio_merged)
            self.assertIsNone(rec1.separate_mp3_path)
            self.assertIsNone(rec1.sidecar_audio_path)
            self.assertTrue(out1.is_file() and out1.stat().st_size > 0)
            self.assertFalse(out1.with_suffix(".mp3").exists())
            self.assertFalse(out1.with_suffix(".wav").exists())

            # 2) keep_separate_mp3=True -> muxed .mp4 + .mp3, temp .wav deleted
            rec2 = BoardVideoRecorder(mic_factory=_ToneMic)
            out2 = Path(td) / "video_ve_mp3.mp4"
            rec2.start(out2, size=(320, 180), fps=15.0, record_audio=True, clean_audio=True, keep_separate_mp3=True)
            for _ in range(8):
                rec2.write_bgr(frame)
            p2, _, _ = rec2.stop()
            self.assertEqual(p2, out2)
            self.assertTrue(rec2.audio_merged)
            self.assertEqual(rec2.separate_mp3_path, out2.with_suffix(".mp3"))
            self.assertTrue(out2.is_file() and out2.stat().st_size > 0)
            self.assertTrue(out2.with_suffix(".mp3").is_file() and out2.with_suffix(".mp3").stat().st_size > 0)
            self.assertFalse(out2.with_suffix(".wav").exists())

    def test_ui_popover_mic_device_and_keep_mp3_persistence(self):
        from importlib.util import find_spec
        import json
        import os
        from unittest.mock import patch

        if find_spec("PySide6") is None:
            self.skipTest("PySide6-Essentials kurulu değil.")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from geoair.ui import MainWindow

        app = QApplication.instance() or QApplication([])
        fake_devs = [("", "Varsayılan Mikrofon"), ("USB Podcast Mic", "USB Podcast Mic")]
        with tempfile.TemporaryDirectory() as td, patch("geoair.ui.list_audio_input_devices", return_value=fake_devs):
            cfg = Path(td) / "geoair_settings.json"
            win = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                win.show()
                app.processEvents()
                win.record_btn.click()
                app.processEvents()
                # Mic off -> mic device selector hidden, keep_mp3 unchecked by default
                self.assertFalse(win._record_popover.mic_device_combo.isVisible())
                self.assertFalse(win.record_keep_mp3_check.isChecked())

                # Mic on -> mic device selector becomes visible & lists available devices
                win.record_mic_btn.click()
                app.processEvents()
                self.assertTrue(win._record_popover.mic_device_combo.isVisible())
                idx = win.record_mic_device_combo.findData("USB Podcast Mic")
                self.assertGreaterEqual(idx, 0)
                win.record_mic_device_combo.setCurrentIndex(idx)
                win.record_keep_mp3_check.click()
                app.processEvents()
                self.assertEqual(win._record_mic_device, "USB Podcast Mic")
                self.assertTrue(win._record_keep_mp3)
                win._record_popover.hide()
            finally:
                win.close()

            saved = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertEqual(saved.get("record_mic_device"), "USB Podcast Mic")
            self.assertTrue(saved.get("record_keep_mp3"))

            win2 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                self.assertEqual(win2._record_mic_device, "USB Podcast Mic")
                self.assertTrue(win2._record_keep_mp3)
                self.assertTrue(win2.record_keep_mp3_check.isChecked())
            finally:
                win2.close()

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
                self.assertFalse(hasattr(win1, "_mic_toast"))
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
                self.assertFalse(hasattr(win2, "_mic_toast"))
            finally:
                win2.close()

    def test_mic_vector_icon_themes_and_no_toast_over_status_pill(self):
        from importlib.util import find_spec
        import os

        if find_spec("PySide6") is None:
            self.skipTest("PySide6-Essentials kurulu değil.")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QApplication
        from geoair.ui import MainWindow, UI_THEME_ORDER

        app = QApplication.instance() or QApplication([])
        win = MainWindow(auto_scan=False, settings_path=None)
        try:
            win.resize(1280, 760)
            win.show()
            app.processEvents()

            # No floating mic toast exists anymore; popover shows the state. Zero emojis on the mic button.
            self.assertFalse(hasattr(win, "_mic_toast"))
            self.assertNotIn("🎤", win.record_mic_btn.text())
            self.assertNotIn("🔇", win.record_mic_btn.text())
            self.assertFalse(win.record_mic_btn.icon().isNull())
            off_pm = win.record_mic_btn.icon().pixmap(QSize(16, 16), 2.0)
            self.assertEqual(off_pm.devicePixelRatio(), 2.0)
            self.assertEqual(off_pm.size(), QSize(32, 32))

            # Toggle ON -> only the popover state label changes; no toast overlays the status pill
            win.board.live_status_text = "Elini kameraya göster"
            win.record_mic_btn.click()
            app.processEvents()
            self.assertFalse(hasattr(win, "_mic_toast"))
            self.assertEqual(win._record_popover.mic_state_label.text(), "Açık")
            on_pm = win.record_mic_btn.icon().pixmap(QSize(16, 16), 2.0)
            self.assertEqual(on_pm.devicePixelRatio(), 2.0)
            self.assertEqual(on_pm.size(), QSize(32, 32))
            self.assertNotEqual(off_pm.toImage(), on_pm.toImage())

            # Toggle OFF -> popover state follows, still no toast
            win.record_mic_btn.click()
            app.processEvents()
            self.assertFalse(hasattr(win, "_mic_toast"))
            self.assertEqual(win._record_popover.mic_state_label.text(), "Kapalı")

            # Works and renders cleanly across all 3 themes
            for theme_id in UI_THEME_ORDER:
                win._set_ui_theme(theme_id)
                app.processEvents()
                self.assertFalse(win._record_popover.grab().isNull())
                self.assertFalse(win.record_mic_btn.icon().isNull())
        finally:
            win.close()

    @unittest.skipUnless(HAS_CV2, "OpenCV not installed in sandbox")
    def test_wall_clock_sync_fills_missing_frames_and_matches_duration(self):
        from unittest.mock import patch
        import cv2

        clock = {"now": 100.0}

        def fake_monotonic() -> float:
            return clock["now"]

        rec = BoardVideoRecorder()
        frame = np.full((180, 320, 3), 90, dtype=np.uint8)
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "sync.mp4"
            with patch("geoair.recorder.monotonic", side_effect=fake_monotonic):
                rec.start(dest, size=(320, 180), fps=10.0, wall_clock_sync=True)

                # t = 0.0 s -> target_frames = 1
                self.assertTrue(rec.write_bgr(frame))
                self.assertEqual(rec.frame_count, 1)

                # t = 0.02 s -> still within first 100 ms slot, skip extra frame
                clock["now"] = 100.02
                self.assertFalse(rec.write_bgr(frame))
                self.assertEqual(rec.frame_count, 1)

                # t = 0.3 s -> target_frames = int(0.3 * 10) + 1 = 4 (fills 3 frames)
                clock["now"] = 100.3
                self.assertTrue(rec.write_bgr(frame))
                self.assertEqual(rec.frame_count, 4)

                # t = 0.5 s -> target_frames = int(0.5 * 10) + 1 = 6 (fills 2 frames)
                clock["now"] = 100.5
                self.assertTrue(rec.write_bgr(frame))
                self.assertEqual(rec.frame_count, 6)

                out_path, frames, elapsed = rec.stop()

            self.assertEqual(out_path, dest)
            self.assertEqual(frames, 6)
            self.assertAlmostEqual(elapsed, 0.5, places=3)
            self.assertEqual(rec.dropped_frames, 0)
            cap = cv2.VideoCapture(str(dest))
            try:
                self.assertTrue(cap.isOpened())
                written = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                self.assertEqual(written, 6)
            finally:
                cap.release()

    def test_record_frame_tick_composites_visible_page_drawer(self):
        from importlib.util import find_spec
        import os

        if find_spec("PySide6") is None:
            self.skipTest("PySide6-Essentials kurulu değil.")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QApplication
        from geoair.ui import MainWindow

        app = QApplication.instance() or QApplication([])
        win = MainWindow(auto_scan=False, settings_path=None)
        try:
            win.resize(1280, 760)
            win.show()
            win._dismiss_onboarding_card()
            app.processEvents()

            captured = []

            class _StubRecorder:
                active = True
                elapsed_seconds = 1.0

                def write_qimage(self, qimg):
                    captured.append(qimg.copy())
                    return True

            win._recorder = _StubRecorder()

            # 1) Drawer hidden -> frame matches bare board grab
            win.page_drawer.hide()
            app.processEvents()
            win._record_frame_tick()
            self.assertEqual(len(captured), 1)
            without_drawer = captured[-1]

            # 2) Drawer visible -> page_drawer is composited onto recorded frame
            win._toggle_page_drawer()
            app.processEvents()
            self.assertTrue(win.page_drawer.isVisible())
            win._record_frame_tick()
            self.assertEqual(len(captured), 2)
            with_drawer = captured[-1]

            offset = win.page_drawer.mapTo(win.board, QPoint(0, 0))
            sx = max(0, min(with_drawer.width() - 1, offset.x() + 20))
            sy = max(0, min(with_drawer.height() - 1, offset.y() + 20))
            self.assertNotEqual(without_drawer.pixelColor(sx, sy), with_drawer.pixelColor(sx, sy))
        finally:
            win._recorder = BoardVideoRecorder()
            win.close()

    def test_record_include_ui_setting_and_frame_capture_source(self):
        from importlib.util import find_spec
        import json
        import os
        from unittest.mock import patch
        from geoair.settings import DEFAULT_RECORD_INCLUDE_UI, sanitize_record_include_ui

        self.assertFalse(DEFAULT_RECORD_INCLUDE_UI)
        self.assertFalse(sanitize_record_include_ui(None))
        self.assertFalse(sanitize_record_include_ui("true"))
        self.assertFalse(sanitize_record_include_ui(1))
        self.assertFalse(sanitize_record_include_ui(False))
        self.assertTrue(sanitize_record_include_ui(True))

        if find_spec("PySide6") is None:
            self.skipTest("PySide6-Essentials kurulu değil.")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from geoair.ui import MainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "geoair_settings.json"
            win = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                win.resize(1280, 760)
                win.show()
                win._dismiss_onboarding_card()
                app.processEvents()

                self.assertFalse(win._record_include_ui)
                self.assertFalse(win.record_include_ui_check.isChecked())

                captured = []

                class _StubRecorder:
                    active = True
                    elapsed_seconds = 1.0

                    def write_qimage(self, qimg):
                        captured.append(qimg.copy())
                        return True

                win._recorder = _StubRecorder()

                # 1) include_ui=False -> uses board.grab(), NOT _root.grab()
                with (
                    patch.object(win.board, "grab", wraps=win.board.grab) as board_grab,
                    patch.object(win._root, "grab", wraps=win._root.grab) as root_grab,
                ):
                    win._record_frame_tick()
                    self.assertEqual(board_grab.call_count, 1)
                    self.assertEqual(root_grab.call_count, 0)

                # 2) Toggle include_ui=True -> persists & uses _root.grab(), NOT board.grab()
                win.record_include_ui_check.setChecked(True)
                app.processEvents()
                self.assertTrue(win._record_include_ui)
                with (
                    patch.object(win.board, "grab", wraps=win.board.grab) as board_grab,
                    patch.object(win._root, "grab", wraps=win._root.grab) as root_grab,
                ):
                    win._record_frame_tick()
                    self.assertEqual(root_grab.call_count, 1)
                    self.assertEqual(board_grab.call_count, 0)
            finally:
                win._recorder = BoardVideoRecorder()
                win.close()

            saved = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertTrue(saved.get("record_include_ui"))

            win2 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                self.assertTrue(win2._record_include_ui)
                self.assertTrue(win2.record_include_ui_check.isChecked())
            finally:
                win2.close()


if __name__ == "__main__":
    unittest.main()
