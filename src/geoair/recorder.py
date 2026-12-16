from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import queue
import threading
import wave
from pathlib import Path
from time import monotonic
from typing import Any, Callable

import numpy as np


# key -> (label, (width, height), fps)
RECORDING_QUALITY_PRESETS: dict[str, tuple[str, tuple[int, int], float]] = {
    "lite": ("Hafif (720p · 15 FPS)", (1280, 720), 15.0),
    "standard": ("Standart (720p · 30 FPS — Önerilen)", (1280, 720), 30.0),
    "high": ("Yüksek (1080p · 30 FPS)", (1920, 1080), 30.0),
}
DEFAULT_RECORDING_QUALITY = "standard"
CLEAN_AUDIO_FILTER = "highpass=f=80,afftdn=nr=10:nf=-50"
WRITER_QUEUE_SIZE = 4
_VIRTUAL_AUDIO_ROUTERS: tuple[str, ...] = (
    "microsoft sound mapper",
    "primary sound capture",
)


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


def _is_virtual_audio_device(name: str) -> bool:
    low = name.strip().lower()
    return any(marker in low for marker in _VIRTUAL_AUDIO_ROUTERS)


def _get_preferred_hostapi_index(sd: Any) -> int | None:
    """Return Windows WASAPI host API index when available (None on non-Windows or if absent)."""
    if sys.platform != "win32":
        return None
    try:
        hostapis = sd.query_hostapis()
    except Exception:
        return None
    for idx, api in enumerate(hostapis):
        if isinstance(api, dict) and "wasapi" in str(api.get("name", "")).lower():
            return idx
    return None


def list_audio_input_devices() -> list[tuple[str, str]]:
    """Return available audio input devices as (device_key, label) pairs.

    The first entry is always ("", "Varsayılan Mikrofon").
    On Windows, restricts listing to the WASAPI host API when available so disabled,
    disconnected, or virtual MME/DirectSound/WDM-KS devices are hidden automatically.
    """
    devices: list[tuple[str, str]] = [("", "Varsayılan Mikrofon")]
    try:
        import sounddevice as sd  # type: ignore[import-not-found]

        queried = sd.query_devices()
    except Exception:
        return devices

    wasapi_idx = _get_preferred_hostapi_index(sd)
    seen: set[str] = set()
    try:
        for dev in queried:
            if not isinstance(dev, dict):
                continue
            max_in = int(dev.get("max_input_channels", 0) or 0)
            if max_in <= 0:
                continue
            if wasapi_idx is not None and dev.get("hostapi") != wasapi_idx:
                continue
            name = str(dev.get("name", "")).strip()
            if not name or _is_virtual_audio_device(name) or name in seen:
                continue
            seen.add(name)
            devices.append((name, name))
    except Exception:
        return [("", "Varsayılan Mikrofon")]
    return devices


class _MicrophoneRecorder:
    """Non-blocking WAV microphone recorder using sounddevice with WinMM MCI fallback."""

    def __init__(self, sample_rate: int = 44100, channels: int = 1, audio_device: str = ""):
        self.sample_rate = int(sample_rate)
        self.channels = int(channels)
        self.audio_device: str = str(audio_device or "").strip()
        self._lock = threading.Lock()
        self._stream: Any = None
        self._wav: wave.Wave_write | None = None
        self._mci_alias: str | None = None
        self._wav_path: Path | None = None
        self._wav_write_target: str | None = None
        self._backend: str | None = None
        self.error: str = ""
        self.active: bool = False

    def start(self, wav_write_target: str, wav_path: Path, audio_device: str | None = None) -> bool:
        if audio_device is not None:
            self.audio_device = str(audio_device or "").strip()
        self.error = ""
        self.active = False
        self._wav_path = wav_path
        self._wav_write_target = wav_write_target

        # 1) Preferred backend: sounddevice non-blocking InputStream
        sd_available = False
        try:
            import sounddevice  # noqa: F401  # type: ignore[import-not-found]

            sd_available = True
        except Exception:
            sd_available = False

        if sd_available:
            if self._start_sounddevice(wav_path):
                self._backend = "sounddevice"
                self.active = True
                return True
            if not self.error:
                self.error = "Mikrofon başlatılamadı."
            self._wav_path = None
            self._wav_write_target = None
            return False

        # 2) Zero-dependency Windows fallback only when sounddevice is not installed
        if sys.platform == "win32" and self._start_winmm(wav_write_target):
            self.error = ""
            self._backend = "winmm"
            self.active = True
            return True

        if not self.error:
            self.error = "Mikrofon başlatılamadı."
        self._wav_path = None
        self._wav_write_target = None
        return False

    @staticmethod
    def _resolve_sounddevice(sd: Any, requested: str) -> int | str | None:
        key = str(requested or "").strip()
        wasapi_idx = _get_preferred_hostapi_index(sd)
        if not key:
            if wasapi_idx is not None:
                try:
                    api_info = sd.query_hostapis()[wasapi_idx]
                    default_in = int(api_info.get("default_input_device", -1))
                    if default_in >= 0:
                        return default_in
                except Exception:
                    pass
            return None
        if key.isdigit():
            return int(key)
        try:
            queried = sd.query_devices()
            key_low = key.lower()
            # Prefer matching devices on Windows WASAPI first, then fall back to all host APIs
            host_passes: tuple[int | None, ...] = (wasapi_idx, None) if wasapi_idx is not None else (None,)
            for target_host in host_passes:
                partial_idx: int | None = None
                for idx, dev in enumerate(queried):
                    if not isinstance(dev, dict):
                        continue
                    if int(dev.get("max_input_channels", 0) or 0) <= 0:
                        continue
                    if target_host is not None and dev.get("hostapi") != target_host:
                        continue
                    name = str(dev.get("name", "")).strip()
                    if not name or _is_virtual_audio_device(name):
                        continue
                    if name == key or name.lower() == key_low:
                        return idx
                    if partial_idx is None and key_low in name.lower():
                        partial_idx = idx
                if partial_idx is not None:
                    return partial_idx
            return None
        except Exception:
            return None

    @staticmethod
    def _device_audio_params(sd: Any, dev: int | str | None, fallback_sr: int) -> tuple[int, int]:
        """Return (native_samplerate, max_input_channels) for the selected sounddevice input."""
        sr = int(fallback_sr)
        max_in = 1
        info: Any = None
        try:
            if dev is not None:
                info = sd.query_devices(dev)
            else:
                info = sd.query_devices(kind="input")
        except Exception:
            try:
                all_devs = sd.query_devices()
                if isinstance(dev, int) and 0 <= dev < len(all_devs):
                    info = all_devs[dev]
            except Exception:
                info = None
        if isinstance(info, dict):
            raw_sr = info.get("default_samplerate")
            try:
                cand_sr = int(round(float(raw_sr)))
                if 8000 <= cand_sr <= 192000:
                    sr = cand_sr
            except (TypeError, ValueError):
                pass
            try:
                cand_ch = int(info.get("max_input_channels", 1) or 1)
                if cand_ch >= 1:
                    max_in = cand_ch
            except (TypeError, ValueError):
                pass
        return sr, max_in

    def _start_sounddevice(self, wav_path: Path) -> bool:
        try:
            import sounddevice as sd  # type: ignore[import-not-found]
        except Exception:
            return False

        wav_file: wave.Wave_write | None = None
        stream: Any = None
        try:
            selected = self._resolve_sounddevice(sd, self.audio_device)
            candidates: list[int | str | None] = [selected] if selected is not None else [None]
            if selected is not None:
                candidates.append(None)  # automatic fallback to default device if selected fails

            last_exc: Exception | None = None
            for dev in candidates:
                native_sr, max_in = self._device_audio_params(sd, dev, self.sample_rate)
                ch_candidates = [1]
                if max_in >= 2:
                    ch_candidates.append(min(2, max_in))
                for open_ch in ch_candidates:
                    cand_stream = None
                    cand_wav: wave.Wave_write | None = None
                    try:
                        def _make_callback(stream_ch: int):
                            def _callback(indata, _frames, _time_info, _status):
                                with self._lock:
                                    if self._wav is None:
                                        return
                                    try:
                                        if isinstance(indata, np.ndarray):
                                            if indata.ndim == 2 and indata.shape[1] > 1:
                                                mono = np.round(indata.mean(axis=1)).astype("<i2")
                                                self._wav.writeframes(mono.tobytes())
                                            else:
                                                self._wav.writeframes(np.ascontiguousarray(indata, dtype="<i2").tobytes())
                                        elif stream_ch > 1:
                                            arr = np.frombuffer(bytes(indata), dtype="<i2")
                                            n = (arr.size // stream_ch) * stream_ch
                                            mono = np.round(arr[:n].reshape(-1, stream_ch).mean(axis=1)).astype("<i2")
                                            self._wav.writeframes(mono.tobytes())
                                        else:
                                            self._wav.writeframes(bytes(indata))
                                    except Exception:
                                        pass
                            return _callback

                        stream_kwargs: dict[str, Any] = {
                            "samplerate": native_sr,
                            "channels": open_ch,
                            "dtype": "int16",
                            "latency": "high",
                            "callback": _make_callback(open_ch),
                        }
                        if dev is not None:
                            stream_kwargs["device"] = dev
                        try:
                            cand_stream = sd.InputStream(**stream_kwargs)
                        except TypeError:
                            stream_kwargs.pop("latency", None)
                            cand_stream = sd.InputStream(**stream_kwargs)
                        except Exception as lat_exc:
                            if "latency" in str(lat_exc).lower():
                                stream_kwargs.pop("latency", None)
                                cand_stream = sd.InputStream(**stream_kwargs)
                            else:
                                raise
                        actual_sr = int(round(float(getattr(cand_stream, "samplerate", native_sr) or native_sr)))
                        if not (8000 <= actual_sr <= 192000):
                            actual_sr = native_sr
                        cand_wav = wave.open(str(wav_path), "wb")
                        cand_wav.setnchannels(1)  # stereo inputs are downmixed cleanly to mono int16
                        cand_wav.setsampwidth(2)  # 16-bit PCM
                        cand_wav.setframerate(actual_sr)
                        with self._lock:
                            self._wav = cand_wav
                            self._stream = cand_stream
                        cand_stream.start()
                        self.sample_rate = actual_sr
                        self.channels = 1
                        wav_file = cand_wav
                        stream = cand_stream
                        return True
                    except Exception as exc:
                        last_exc = exc
                        with self._lock:
                            self._stream = None
                            self._wav = None
                        if cand_stream is not None:
                            try:
                                cand_stream.close()
                            except Exception:
                                pass
                        if cand_wav is not None:
                            try:
                                cand_wav.close()
                            except Exception:
                                pass
            if last_exc is not None:
                raise last_exc
            return False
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
        self.audio_cleaned: bool = False
        self.audio_device: str = ""
        self.keep_separate_mp3: bool = False
        self.separate_mp3_path: Path | None = None
        self.sidecar_audio_path: Path | None = None
        self.last_stop_note: str = ""
        self.clean_audio: bool = True
        self.dropped_frames: int = 0
        self._wall_clock_sync: bool = False
        self._last_fitted_frame: np.ndarray | None = None
        self._frame_queue: queue.Queue | None = None
        self._writer_thread: threading.Thread | None = None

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
        clean_audio: bool = True,
        audio_device: str = "",
        keep_separate_mp3: bool = False,
        wall_clock_sync: bool = False,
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
        self.clean_audio = bool(clean_audio)
        self.audio_device = str(audio_device or "").strip()
        self.keep_separate_mp3 = bool(keep_separate_mp3)
        self.dropped_frames = 0
        self.audio_active = False
        self.audio_warning = ""
        self.audio_merged = False
        self.audio_cleaned = False
        self.separate_mp3_path = None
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
        self._wall_clock_sync = bool(wall_clock_sync)
        self._last_fitted_frame = None
        self._started_at = monotonic()
        self.frame_count = 0
        # Bounded queue + background thread keep the UI / hand-tracking loop unblocked at 30 FPS.
        self._frame_queue = queue.Queue(maxsize=WRITER_QUEUE_SIZE)
        self._writer_thread = threading.Thread(
            target=self._writer_loop,
            args=(writer, self._frame_queue),
            name="GeoAirVideoWriter",
            daemon=True,
        )
        self._writer_thread.start()

        if self.audio_enabled:
            try:
                wav_target, wav_path = self._create_ascii_temp_file(".wav")
                mic = self._mic_factory()
                if hasattr(mic, "audio_device"):
                    mic.audio_device = self.audio_device
                if mic.start(wav_target, wav_path):
                    self._started_at = monotonic()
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

    @staticmethod
    def _writer_loop(writer: Any, frames: "queue.Queue") -> None:
        while True:
            frame = frames.get()
            if frame is None:
                return
            try:
                writer.write(frame)
            except Exception:
                pass

    def _submit_frame(self, frame: np.ndarray, *, block_briefly: bool = False) -> None:
        frames = self._frame_queue
        if frames is None:
            return
        if block_briefly:
            try:
                frames.put(frame, timeout=0.2)
                return
            except queue.Full:
                pass
        while True:
            try:
                frames.put_nowait(frame)
                return
            except queue.Full:
                # Queue full: skip the oldest frame instead of blocking the caller.
                try:
                    frames.get_nowait()
                    self.dropped_frames += 1
                except queue.Empty:
                    pass

    def _fit_frame_bgr(self, bgr: np.ndarray) -> np.ndarray:
        """Fit incoming BGR frame to target (tw, th) without squashing when aspect ratio differs > 2%."""
        import cv2

        h, w = bgr.shape[:2]
        tw, th = self._size
        if (w, h) == (tw, th):
            if bgr.dtype != np.uint8 or not bgr.flags["C_CONTIGUOUS"]:
                return np.ascontiguousarray(bgr, dtype=np.uint8)
            return bgr.copy()  # caller may reuse its buffer while the writer thread is still busy

        src_aspect = w / max(h, 1)
        dst_aspect = tw / max(th, 1)
        if abs(src_aspect - dst_aspect) / max(dst_aspect, 1e-6) > 0.02:
            scale = min(tw / w, th / h)
            nw = max(1, min(tw, int(round(w * scale))))
            nh = max(1, min(th, int(round(h * scale))))
            interp = cv2.INTER_AREA if (w * h) > (nw * nh) else cv2.INTER_LINEAR
            resized = cv2.resize(bgr, (nw, nh), interpolation=interp)
            canvas = np.full((th, tw, 3), (22, 20, 20), dtype=np.uint8)
            x0 = (tw - nw) // 2
            y0 = (th - nh) // 2
            canvas[y0 : y0 + nh, x0 : x0 + nw] = resized
            return canvas

        interp = cv2.INTER_AREA if (w * h) > (tw * th) else cv2.INTER_LINEAR
        return cv2.resize(bgr, (tw, th), interpolation=interp)

    def write_bgr(self, bgr: np.ndarray) -> bool:
        if not self.active or bgr is None or getattr(bgr, "size", 0) == 0:
            return False
        if self._wall_clock_sync and self._fps > 0:
            elapsed = max(0.0, monotonic() - self._started_at)
            target_frames = int(elapsed * self._fps + 1e-6) + 1
            if self.frame_count >= target_frames:
                return False
            max_fill = max(1, int(self._fps * 2.0))
            needed = min(max_fill, target_frames - self.frame_count)
        else:
            needed = 1
        fitted = self._fit_frame_bgr(bgr)
        self._last_fitted_frame = fitted
        block_sync = bool(self._wall_clock_sync and needed > 1)
        for _ in range(needed):
            self._submit_frame(fitted, block_briefly=block_sync)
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
    def _denoise_wav_file(wav_path: Path) -> bool:
        """Pure-NumPy spectral noise reduction + high-pass + soft noise gate on 16-bit PCM WAV.

        Runs directly on the recorded WAV so noise cancellation works both with and without ffmpeg.
        """
        try:
            with wave.open(str(wav_path), "rb") as rf:
                n_channels = rf.getnchannels()
                sampwidth = rf.getsampwidth()
                sample_rate = rf.getframerate()
                n_frames_wav = rf.getnframes()
                raw = rf.readframes(n_frames_wav)
        except Exception:
            return False

        if sampwidth != 2 or n_channels < 1 or sample_rate <= 0 or n_frames_wav < 2048:
            return False

        try:
            pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
            if pcm.size < n_channels * 2048:
                return False
            pcm = pcm[: (pcm.size // n_channels) * n_channels].reshape(-1, n_channels)
            n_samples = pcm.shape[0]

            n_fft = 1024 if sample_rate >= 24000 else 512
            hop = n_fft // 2
            window = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n_fft, dtype=np.float32) / n_fft))
            freqs = np.fft.rfftfreq(n_fft, d=1.0 / float(sample_rate))
            hp_mask = np.clip((freqs - 65.0) / 45.0, 0.0, 1.0).astype(np.float32)

            pad = n_fft
            cleaned = np.empty_like(pcm)
            for ch in range(n_channels):
                sig = pcm[:, ch]
                sig = sig - float(np.mean(sig))
                padded = np.pad(sig, (pad, pad), mode="reflect")
                n_win = 1 + (padded.shape[0] - n_fft) // hop
                if n_win < 6:
                    cleaned[:, ch] = sig
                    continue

                # Strided framing (zero-copy view) -> windowed STFT
                idx = np.arange(n_fft)[None, :] + (np.arange(n_win) * hop)[:, None]
                frames = padded[idx]
                frame_rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)

                spec = np.fft.rfft(frames * window[None, :], axis=1)
                mag = np.abs(spec)

                # Estimate stationary noise floor from the quietest 18% of frames
                quiet_k = max(4, min(80, int(round(n_win * 0.18))))
                quiet_idx = np.argpartition(frame_rms, min(quiet_k, n_win - 1))[:quiet_k]
                noise_mag = np.percentile(mag[quiet_idx], 75, axis=0).astype(np.float32)
                noise_pow = np.maximum(noise_mag * noise_mag, 1e-12)

                # Smooth Wiener-style spectral subtraction (eliminates fan/hiss without musical artifacts)
                sig_pow = mag * mag
                snr_post = sig_pow / noise_pow[None, :]
                gain = np.maximum(0.06, 1.0 - 2.0 / np.maximum(snr_post, 1e-12)).astype(np.float32)

                # 3-tap temporal & frequency smoothing
                if gain.shape[0] >= 3:
                    g_t = gain.copy()
                    g_t[1:-1] = 0.25 * gain[:-2] + 0.50 * gain[1:-1] + 0.25 * gain[2:]
                    gain = g_t
                if gain.shape[1] >= 3:
                    g_f = gain.copy()
                    g_f[:, 1:-1] = 0.20 * gain[:, :-2] + 0.60 * gain[:, 1:-1] + 0.20 * gain[:, 2:]
                    gain = g_f

                # High-pass rumble/hum removal + soft noise gate on quiet pauses
                gain *= hp_mask[None, :]
                noise_rms = float(np.median(frame_rms[quiet_idx]))
                if noise_rms > 1e-6:
                    gate = np.clip((frame_rms - noise_rms * 1.15) / max(noise_rms, 1e-6), 0.0, 1.0)
                    frame_gate = (0.20 + 0.80 * gate).astype(np.float32)
                    if frame_gate.shape[0] >= 3:
                        fg_s = frame_gate.copy()
                        fg_s[1:-1] = 0.25 * frame_gate[:-2] + 0.50 * frame_gate[1:-1] + 0.25 * frame_gate[2:]
                        frame_gate = fg_s
                    gain *= frame_gate[:, None]

                y_frames = np.fft.irfft(spec * gain, n=n_fft, axis=1).astype(np.float32) * window[None, :]
                out_len = (n_win - 1) * hop + n_fft
                out_buf = np.zeros(out_len, dtype=np.float32)
                win_sum = np.zeros(out_len, dtype=np.float32)
                w2 = window * window
                for i in range(n_win):
                    s0 = i * hop
                    out_buf[s0 : s0 + n_fft] += y_frames[i]
                    win_sum[s0 : s0 + n_fft] += w2
                y_full = out_buf / np.maximum(win_sum, 1e-6)
                y_ch = y_full[pad : pad + n_samples]

                # Gentle peak normalization for speech clarity (never amplifies pure silence)
                peak = float(np.max(np.abs(y_ch)))
                if 0.02 < peak < 0.82:
                    y_ch = y_ch * min(1.25, 0.82 / peak)
                cleaned[:, ch] = np.clip(y_ch, -1.0, 1.0)

            out_pcm = np.round(cleaned.reshape(-1) * 32767.0).astype("<i2").tobytes()
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(n_channels)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(out_pcm)
            return True
        except Exception:
            return False

    @staticmethod
    def _build_mux_command(
        ffmpeg_exe: str,
        video_target: str,
        audio_target: str,
        muxed_target: str,
        clean_audio: bool = False,
    ) -> list[str]:
        cmd = [ffmpeg_exe, "-y", "-i", video_target, "-i", audio_target, "-c:v", "copy"]
        if clean_audio:
            cmd += ["-af", CLEAN_AUDIO_FILTER]
        cmd += ["-c:a", "aac", "-b:a", "128k", "-shortest", muxed_target]
        return cmd

    @staticmethod
    def _run_ffmpeg(cmd: list[str]) -> bool:
        kwargs: dict[str, Any] = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "timeout": 120,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        try:
            res = subprocess.run(cmd, **kwargs)
            return res.returncode == 0
        except Exception:
            return False

    @staticmethod
    def _build_mp3_command(
        ffmpeg_exe: str,
        audio_target: str,
        mp3_target: str,
        clean_audio: bool = False,
    ) -> list[str]:
        cmd = [ffmpeg_exe, "-y", "-i", audio_target]
        if clean_audio:
            cmd += ["-af", CLEAN_AUDIO_FILTER]
        cmd += ["-c:a", "libmp3lame", "-b:a", "192k", mp3_target]
        return cmd

    @staticmethod
    def _export_mp3(
        ffmpeg_exe: str,
        audio_target: str,
        mp3_target: str,
        clean_audio: bool = False,
    ) -> bool:
        build = BoardVideoRecorder._build_mp3_command
        run = BoardVideoRecorder._run_ffmpeg
        if clean_audio:
            if run(build(ffmpeg_exe, audio_target, mp3_target, True)):
                return True
        return run(build(ffmpeg_exe, audio_target, mp3_target, False))

    @staticmethod
    def _mux_video_and_audio(
        ffmpeg_exe: str,
        video_target: str,
        audio_target: str,
        muxed_target: str,
        clean_audio: bool = False,
    ) -> bool:
        build = BoardVideoRecorder._build_mux_command
        run = BoardVideoRecorder._run_ffmpeg
        if clean_audio:
            if run(build(ffmpeg_exe, video_target, audio_target, muxed_target, True)):
                return True
            # Filtered mux failed (e.g. ffmpeg build without afftdn): denoise WAV once via NumPy
            # before retrying unfiltered ffmpeg so audio is cleaned without ever double-filtering.
            BoardVideoRecorder._denoise_wav_file(Path(audio_target))
        return run(build(ffmpeg_exe, video_target, audio_target, muxed_target, False))

    @staticmethod
    def _shutdown_writer_thread(frames: "queue.Queue | None", thread: threading.Thread | None) -> None:
        """Flush queued frames then join the writer thread (never blocks forever)."""
        if frames is None or thread is None:
            return
        sentinel_sent = False
        for _ in range(50):
            try:
                frames.put(None, timeout=0.1)
                sentinel_sent = True
                break
            except queue.Full:
                continue
        thread.join(timeout=10.0 if sentinel_sent else 0.5)

    def stop(self) -> tuple[Path | None, int, float]:
        if not self.active:
            return None, 0, 0.0
        elapsed = self.elapsed_seconds
        if self._wall_clock_sync and self._last_fitted_frame is not None and self._fps > 0:
            target_frames = int(elapsed * self._fps + 1e-6) + 1
            max_fill = max(1, int(self._fps * 2.0))
            needed = min(max_fill, max(0, target_frames - self.frame_count))
            for _ in range(needed):
                self._submit_frame(self._last_fitted_frame, block_briefly=True)
                self.frame_count += 1
        frames = self.frame_count
        out_path = self._path
        temp_path = self._temp_path
        temp_target = self._temp_write_target
        mic = self._mic
        audio_temp_path = self._audio_temp_path
        audio_temp_target = self._audio_temp_target
        clean_audio = self.clean_audio
        keep_separate_mp3 = self.keep_separate_mp3
        frames_q = self._frame_queue
        writer_thread = self._writer_thread
        self._frame_queue = None
        self._writer_thread = None
        try:
            self._shutdown_writer_thread(frames_q, writer_thread)
            self._writer.release()
        finally:
            self._writer = None
            self._path = None
            self._temp_path = None
            self._temp_write_target = None
            self._mic = None
            self._audio_temp_path = None
            self._audio_temp_target = None
            self._last_fitted_frame = None
            self._wall_clock_sync = False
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
                    # Single-pass clean audio via ffmpeg only (never double-filter with _denoise_wav_file)
                    if self._mux_video_and_audio(
                        ffmpeg_exe, video_src, audio_src, muxed_target, clean_audio=clean_audio
                    ):
                        if muxed_path.is_file() and muxed_path.stat().st_size > 0:
                            shutil.move(str(muxed_path), str(out_path))
                            muxed_ok = True
                            self.audio_merged = True
                            self.audio_cleaned = bool(clean_audio)
                            self.last_stop_note = (
                                "Sesli MP4 birleştirildi (Temiz ses)"
                                if clean_audio
                                else "Sesli MP4 birleştirildi"
                            )
                except Exception:
                    muxed_ok = False
                finally:
                    if not muxed_ok and muxed_path is not None:
                        muxed_path.unlink(missing_ok=True)

            if muxed_ok:
                if keep_separate_mp3 and ffmpeg_exe:
                    mp3_path: Path | None = None
                    mp3_ok = False
                    try:
                        mp3_target, mp3_path = self._create_ascii_temp_file(".mp3")
                        if self._export_mp3(ffmpeg_exe, audio_src, mp3_target, clean_audio=clean_audio):
                            if mp3_path.is_file() and mp3_path.stat().st_size > 0:
                                mp3_dest = out_path.with_suffix(".mp3")
                                shutil.move(str(mp3_path), str(mp3_dest))
                                self.separate_mp3_path = mp3_dest
                                mp3_ok = True
                                self.last_stop_note = (
                                    f"Sesli MP4 birleştirildi + MP3 kaydedildi: {mp3_dest.name}"
                                )
                    except Exception:
                        mp3_ok = False
                    finally:
                        if not mp3_ok and mp3_path is not None:
                            mp3_path.unlink(missing_ok=True)
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)
                recorded_wav.unlink(missing_ok=True)
                return out_path, frames, elapsed

            # Safe fallback (no ffmpeg or mux failed): apply pure-NumPy denoiser only here
            if clean_audio:
                self.audio_cleaned = self._denoise_wav_file(recorded_wav)
            if temp_path is not None and temp_path.is_file():
                shutil.move(str(temp_path), str(out_path))
            sidecar = out_path.with_suffix(".wav")
            shutil.move(str(recorded_wav), str(sidecar))
            self.sidecar_audio_path = sidecar
            clean_tag = " · Temiz ses uygulandı" if self.audio_cleaned else ""
            if not ffmpeg_exe:
                self.last_stop_note = f"Video sessiz kaldı (ffmpeg bulunamadı); ses ayrı kaydedildi: {sidecar.name}{clean_tag}"
            else:
                self.last_stop_note = f"Video sessiz kaldı (ses birleştirilemedi); ses ayrı kaydedildi: {sidecar.name}{clean_tag}"
            return out_path, frames, elapsed

        if temp_path is not None and temp_path.is_file():
            shutil.move(str(temp_path), str(out_path))
        return out_path, frames, elapsed
