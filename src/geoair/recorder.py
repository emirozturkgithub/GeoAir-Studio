from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path
from time import monotonic
from typing import Any, Callable

import numpy as np


def find_ffmpeg_executable() -> str | None:
    """Locate ffmpeg on PATH or via optional imageio_ffmpeg package."""
    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path
    try:
        import imageio_ffmpeg  # type: ignore[import-not-found]

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return str(exe)
    except Exception:
        return None
    return None


class _MicrophoneRecorder:
    """Non-blocking WAV microphone recorder using sounddevice with WinMM MCI fallback."""

    def __init__(self, sample_rate: int = 44100, channels: int = 1):
        self.sample_rate = int(sample_rate)
        self.channels = int(channels)
        self._lock = threading.Lock()
        self._stream: Any = None
        self._wav: wave.Wave_write | None = None
        self._mci_alias: str | None = None
        self._wav_path: Path | None = None
        self._wav_write_target: str | None = None
        self._backend: str | None = None
        self.error: str = ""
        self.active: bool = False

    def start(self, wav_write_target: str, wav_path: Path) -> bool:
        self.error = ""
        self.active = False
        self._wav_path = wav_path
        self._wav_write_target = wav_write_target

        # 1) Preferred backend: sounddevice non-blocking InputStream
        if self._start_sounddevice(wav_path):
            self._backend = "sounddevice"
            self.active = True
            return True

        sd_err = self.error
        # 2) Zero-dependency Windows fallback: winmm mciSendStringW
        if sys.platform == "win32" and self._start_winmm(wav_write_target):
            self.error = ""
            self._backend = "winmm"
            self.active = True
            return True

        if not self.error:
            self.error = sd_err or "Mikrofon başlatılamadı."
        self._wav_path = None
        self._wav_write_target = None
        return False

    def _start_sounddevice(self, wav_path: Path) -> bool:
        try:
            import sounddevice as sd  # type: ignore[import-not-found]
        except Exception:
            return False

        wav_file: wave.Wave_write | None = None
        stream: Any = None
        try:
            wav_file = wave.open(str(wav_path), "wb")
            wav_file.setnchannels(self.channels)
            wav_file.setsampwidth(2)  # 16-bit PCM
            wav_file.setframerate(self.sample_rate)

            def _callback(indata, _frames, _time_info, _status):
                with self._lock:
                    if self._wav is not None:
                        try:
                            self._wav.writeframes(bytes(indata))
                        except Exception:
                            pass

            stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="int16",
                callback=_callback,
            )
            with self._lock:
                self._wav = wav_file
                self._stream = stream
            stream.start()
            return True
        except Exception as exc:
            self.error = f"Mikrofon açılamadı: {exc}"
            with self._lock:
                self._stream = None
                self._wav = None
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
            if wav_file is not None:
                try:
                    wav_file.close()
                except Exception:
                    pass
            return False

    @staticmethod
    def _mci_send(cmd: str) -> int:
        winmm = ctypes.windll.winmm
        return int(winmm.mciSendStringW(cmd, None, 0, None))

    def _start_winmm(self, wav_write_target: str) -> bool:
        alias = f"geoair_mic_{os.getpid()}_{id(self) & 0xFFFF}"
        try:
            rc = self._mci_send(f"open new Type waveaudio Alias {alias}")
            if rc != 0:
                self.error = "Mikrofon cihazı bulunamadı veya erişim reddedildi."
                return False
            self._mci_send(
                f"set {alias} time format ms bitspersample 16 "
                f"channels {self.channels} samplespersec {self.sample_rate}"
            )
            rc_rec = self._mci_send(f"record {alias}")
            if rc_rec != 0:
                self._mci_send(f"close {alias}")
                self.error = "Mikrofon kaydı başlatılamadı."
                return False
            self._mci_alias = alias
            return True
        except Exception as exc:
            self.error = f"Mikrofon başlatılamadı: {exc}"
            try:
                self._mci_send(f"close {alias}")
            except Exception:
                pass
            return False

    def stop(self) -> Path | None:
        if not self.active:
            return None
        backend = self._backend
        wav_path = self._wav_path
        wav_target = self._wav_write_target
        self.active = False
        self._backend = None
        self._wav_path = None
        self._wav_write_target = None

        if backend == "sounddevice":
            stream = None
            with self._lock:
                stream = self._stream
                self._stream = None
            if stream is not None:
                try:
                    stream.stop()
                except Exception:
                    pass
                try:
                    stream.close()
                except Exception:
                    pass
            with self._lock:
                wav_file = self._wav
                self._wav = None
            if wav_file is not None:
                try:
                    wav_file.close()
                except Exception:
                    pass
        elif backend == "winmm" and self._mci_alias:
            alias = self._mci_alias
            self._mci_alias = None
            try:
                self._mci_send(f"stop {alias}")
                if wav_target:
                    self._mci_send(f'save {alias} "{wav_target}"')
            except Exception:
                pass
            finally:
                try:
                    self._mci_send(f"close {alias}")
                except Exception:
                    pass

        if wav_path is not None and wav_path.is_file() and wav_path.stat().st_size > 44:
            return wav_path
        if wav_path is not None:
            wav_path.unlink(missing_ok=True)
        return None


class BoardVideoRecorder:
    """Lightweight OpenCV MP4 video recorder with optional microphone audio & Unicode-safe paths."""

    def __init__(
        self,
        *,
        mic_factory: Callable[[], Any] | None = None,
        ffmpeg_finder: Callable[[], str | None] | None = None,
    ):
        self._writer: Any = None
        self._path: Path | None = None
        self._temp_path: Path | None = None
        self._temp_write_target: str | None = None
        self._size: tuple[int, int] = (1280, 720)
        self._fps: float = 15.0
        self._started_at: float = 0.0
        self.frame_count: int = 0
        self._mic_factory = mic_factory or _MicrophoneRecorder
        self._ffmpeg_finder = ffmpeg_finder or find_ffmpeg_executable
        self._mic: Any = None
        self._audio_temp_path: Path | None = None
        self._audio_temp_target: str | None = None
        self.audio_enabled: bool = False
        self.audio_active: bool = False
        self.audio_warning: str = ""
        self.audio_merged: bool = False
        self.sidecar_audio_path: Path | None = None
        self.last_stop_note: str = ""

    @property
    def active(self) -> bool:
        return self._writer is not None

    @property
    def elapsed_seconds(self) -> float:
        if not self.active:
            return 0.0
        return max(0.0, monotonic() - self._started_at)

    @staticmethod
    def _is_ascii_path(path: Path) -> bool:
        try:
            str(path).encode("ascii")
            return True
        except UnicodeEncodeError:
            return False

    @staticmethod
    def _windows_short_path(path: Path) -> str | None:
        if sys.platform != "win32":
            return None
        try:
            raw = str(path)
            get_short = ctypes.windll.kernel32.GetShortPathNameW
            buf_len = get_short(raw, None, 0)
            if buf_len <= 0:
                return None
            buf = ctypes.create_unicode_buffer(buf_len)
            copied = get_short(raw, buf, buf_len)
            if copied <= 0:
                return None
            short = buf.value
            if short and BoardVideoRecorder._is_ascii_path(Path(short)):
                return short
        except Exception:
            return None
        return None

    @staticmethod
    def _create_ascii_temp_file(suffix: str = ".mp4") -> tuple[str, Path]:
        fd, tmp_name = tempfile.mkstemp(prefix="geoair_rec_", suffix=suffix)
        os.close(fd)
        temp_path = Path(tmp_name)
        if BoardVideoRecorder._is_ascii_path(temp_path):
            return str(temp_path), temp_path
        short = BoardVideoRecorder._windows_short_path(temp_path)
        if short is not None:
            return short, temp_path
        temp_path.unlink(missing_ok=True)
        fallback_roots = [
            os.environ.get("PUBLIC", ""),
            os.environ.get("ProgramData", ""),
            os.environ.get("SystemDrive", "C:") + "\\",
            "C:\\Temp",
        ]
        for root_str in fallback_roots:
            if not root_str:
                continue
            cand_dir = Path(root_str) / "GeoAirTemp"
            if not BoardVideoRecorder._is_ascii_path(cand_dir):
                continue
            try:
                cand_dir.mkdir(parents=True, exist_ok=True)
                fd2, tmp_name2 = tempfile.mkstemp(prefix="geoair_rec_", suffix=suffix, dir=str(cand_dir))
                os.close(fd2)
                p2 = Path(tmp_name2)
                if BoardVideoRecorder._is_ascii_path(p2):
                    return str(p2), p2
                p2.unlink(missing_ok=True)
            except OSError:
                continue
        raise RuntimeError(f"ASCII geçici kayıt yolu oluşturulamadı ({suffix}).")

    @staticmethod
    def _create_ascii_temp_mp4() -> tuple[str, Path]:
        return BoardVideoRecorder._create_ascii_temp_file(".mp4")

    def start(
        self,
        path: str | Path,
        size: tuple[int, int] = (1280, 720),
        fps: float = 15.0,
        *,
        record_audio: bool = False,
    ) -> Path:
        if self.active:
            self.stop()
        import cv2

        dest = Path(path)
        if dest.suffix.lower() != ".mp4":
            dest = dest.with_suffix(".mp4")
        dest.parent.mkdir(parents=True, exist_ok=True)

        w, h = max(16, int(size[0])), max(16, int(size[1]))
        # Ensure even dimensions for MP4 codecs
        w -= w % 2
        h -= h % 2

        self.audio_enabled = bool(record_audio)
        self.audio_active = False
        self.audio_warning = ""
        self.audio_merged = False
        self.sidecar_audio_path = None
        self.last_stop_note = ""
        self._mic = None
        self._audio_temp_path = None
        self._audio_temp_target = None

        # Always stage video to an ASCII temp file when path is non-ASCII or audio muxing is enabled
        use_temp = bool(record_audio) or not self._is_ascii_path(dest)
        write_target: str | Path = dest
        temp_path: Path | None = None
        if use_temp:
            write_target, temp_path = self._create_ascii_temp_file(".mp4")

        writer = None
        for fourcc_code in ("mp4v", "avc1", "MJPG"):
            fourcc = cv2.VideoWriter_fourcc(*fourcc_code)
            cand = cv2.VideoWriter(str(write_target), fourcc, float(fps), (w, h))
            if cand.isOpened():
                writer = cand
                break
            cand.release()
        if writer is None:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise RuntimeError("MP4 video yazıcısı başlatılamadı (OpenCV codec desteklenmiyor).")

        self._writer = writer
        self._path = dest
        self._temp_path = temp_path
        self._temp_write_target = str(write_target)
        self._size = (w, h)
        self._fps = float(fps)
        self._started_at = monotonic()
        self.frame_count = 0

        if self.audio_enabled:
            try:
                wav_target, wav_path = self._create_ascii_temp_file(".wav")
                mic = self._mic_factory()
                if mic.start(wav_target, wav_path):
                    self._mic = mic
                    self._audio_temp_path = wav_path
                    self._audio_temp_target = wav_target
                    self.audio_active = True
                else:
                    wav_path.unlink(missing_ok=True)
                    self.audio_warning = getattr(mic, "error", "") or "Mikrofon erişilemedi; sessiz kaydediliyor."
            except Exception as exc:
                self.audio_warning = f"Mikrofon başlatılamadı ({exc}); sessiz kaydediliyor."
                if self._audio_temp_path is not None:
                    self._audio_temp_path.unlink(missing_ok=True)
                    self._audio_temp_path = None
                    self._audio_temp_target = None

        return dest

    def write_bgr(self, bgr: np.ndarray) -> bool:
        if not self.active or bgr is None or getattr(bgr, "size", 0) == 0:
            return False
        import cv2

        h, w = bgr.shape[:2]
        tw, th = self._size
        if (w, h) != (tw, th):
            bgr = cv2.resize(bgr, (tw, th), interpolation=cv2.INTER_AREA)
        if bgr.dtype != np.uint8 or not bgr.flags["C_CONTIGUOUS"]:
            bgr = np.ascontiguousarray(bgr, dtype=np.uint8)
        self._writer.write(bgr)
        self.frame_count += 1
        return True

    def write_qimage(self, qimg: Any) -> bool:
        if not self.active or qimg is None or qimg.isNull():
            return False
        import cv2
        from PySide6.QtGui import QImage

        rgb_img = qimg.convertToFormat(QImage.Format.Format_RGB888)
        w = rgb_img.width()
        h = rgb_img.height()
        bpl = rgb_img.bytesPerLine()
        raw = bytes(rgb_img.constBits())
        arr = np.frombuffer(raw, dtype=np.uint8).reshape((h, bpl))
        rgb = arr[:, : w * 3].reshape((h, w, 3))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        return self.write_bgr(bgr)

    @staticmethod
    def _mux_video_and_audio(
        ffmpeg_exe: str,
        video_target: str,
        audio_target: str,
        muxed_target: str,
    ) -> bool:
        cmd = [
            ffmpeg_exe,
            "-y",
            "-i",
            video_target,
            "-i",
            audio_target,
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            muxed_target,
        ]
        kwargs: dict[str, Any] = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "timeout": 60,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        try:
            res = subprocess.run(cmd, **kwargs)
            return res.returncode == 0
        except Exception:
            return False

    def stop(self) -> tuple[Path | None, int, float]:
        if not self.active:
            return None, 0, 0.0
        elapsed = self.elapsed_seconds
        frames = self.frame_count
        out_path = self._path
        temp_path = self._temp_path
        temp_target = self._temp_write_target
        mic = self._mic
        audio_temp_path = self._audio_temp_path
        audio_temp_target = self._audio_temp_target
        try:
            self._writer.release()
        finally:
            self._writer = None
            self._path = None
            self._temp_path = None
            self._temp_write_target = None
            self._mic = None
            self._audio_temp_path = None
            self._audio_temp_target = None
            self.audio_active = False
            self.frame_count = 0

        recorded_wav: Path | None = None
        if mic is not None:
            try:
                recorded_wav = mic.stop()
            except Exception:
                recorded_wav = None
        elif audio_temp_path is not None:
            audio_temp_path.unlink(missing_ok=True)

        if out_path is None:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            if recorded_wav is not None:
                recorded_wav.unlink(missing_ok=True)
            return None, frames, elapsed

        out_path.parent.mkdir(parents=True, exist_ok=True)

        # Merge audio + video when microphone captured valid WAV samples
        if recorded_wav is not None and recorded_wav.is_file():
            video_src = temp_target if (temp_path is not None and temp_target) else str(out_path)
            audio_src = audio_temp_target if audio_temp_target else str(recorded_wav)
            ffmpeg_exe = self._ffmpeg_finder()
            muxed_ok = False
            muxed_path: Path | None = None
            if ffmpeg_exe and Path(temp_path if temp_path is not None else out_path).is_file():
                try:
                    muxed_target, muxed_path = self._create_ascii_temp_file(".mp4")
                    if self._mux_video_and_audio(ffmpeg_exe, video_src, audio_src, muxed_target):
                        if muxed_path.is_file() and muxed_path.stat().st_size > 0:
                            shutil.move(str(muxed_path), str(out_path))
                            muxed_ok = True
                            self.audio_merged = True
                            self.last_stop_note = "Sesli MP4 birleştirildi"
                except Exception:
                    muxed_ok = False
                finally:
                    if not muxed_ok and muxed_path is not None:
                        muxed_path.unlink(missing_ok=True)

            if muxed_ok:
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)
                recorded_wav.unlink(missing_ok=True)
                return out_path, frames, elapsed

            # Safe fallback: keep MP4 video and save sidecar WAV right alongside it
            if temp_path is not None and temp_path.is_file():
                shutil.move(str(temp_path), str(out_path))
            sidecar = out_path.with_suffix(".wav")
            shutil.move(str(recorded_wav), str(sidecar))
            self.sidecar_audio_path = sidecar
            if not ffmpeg_exe:
                self.last_stop_note = f"ffmpeg bulunamadı; ses ayrı kaydedildi: {sidecar.name}"
            else:
                self.last_stop_note = f"Ses birleştirilemedi; ses ayrı kaydedildi: {sidecar.name}"
            return out_path, frames, elapsed

        if temp_path is not None and temp_path.is_file():
            shutil.move(str(temp_path), str(out_path))
        return out_path, frames, elapsed
