"""Camera, video and deterministic gesture runner for GeoAir Studio."""

import argparse
from contextlib import ExitStack, closing
import csv
from dataclasses import asdict, replace
import json
from math import cos, hypot, isfinite, pi, sin
import os
from pathlib import Path
from statistics import fmean
import sys
from threading import Event, Thread
from time import perf_counter_ns, sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from geoair.camera import Camera, CameraEngine, CameraFormat, backends
from geoair.config import MODEL_PATH
from geoair.drawing import StrokeEngine
from geoair.gestures import GestureEngine
from geoair.mailbox import LatestFrame
from geoair.observations import HandObservation
from geoair.profiles import PROFILES
from geoair.telemetry import ProcessMeter, latency
from geoair.tracking import HandTrackingEngine


def synthetic(frame_index, time_ns, frame_size, fps):
    phase = frame_index / fps
    position = (phase % 1.2) / 1.2
    gap = 0.009 if 0.20 <= position < 0.78 else 0.065
    x = 0.5 + 0.23 * cos(2 * pi * phase)
    y = 0.5 + 0.21 * sin(2 * pi * phase)
    points = [(x, y)] * 21
    points[0] = (x, y + 0.22)
    points[9] = (x, y + 0.09)
    points[4] = (x - gap, y)
    return HandObservation(time_ns, frame_size, tuple(points))


def video_frames(args, fps_info):
    import cv2

    capture = cv2.VideoCapture(str(args.video))
    try:
        if not capture.isOpened():
            raise OSError(f"Video açılamadı: {args.video}")
        fps = args.fps or capture.get(cv2.CAP_PROP_FPS)
        if not isfinite(fps) or fps <= 0:
            raise ValueError("Video temposu okunamadı. --fps ile belirt.")
        fps_info["source_fps"] = fps
        for index in range(max(1, int(args.seconds * fps + 0.5))):
            ok, frame = capture.read()
            if not ok:
                break
            yield round(index * 1e9 / fps), frame
    finally:
        capture.release()


def source_frames(args, profile, stop, source_format):
    fps = args.fps or profile.camera_fps
    if args.source == "synthetic":
        source_format["source_fps"] = fps
        for index in range(max(1, int(args.seconds * fps + 0.5))):
            time_ns = round(index * 1e9 / fps)
            yield time_ns, synthetic(index, time_ns, profile.camera_size, fps)
    elif args.source == "video":
        yield from video_frames(args, source_format)
    else:
        camera = CameraEngine(Camera(args.camera_index, args.backend or backends()[0]),
                              CameraFormat(profile.camera_size, fps))

        def set_format(actual):
            source_format.update(actual_camera_size=actual.size, driver_fps=actual.fps)

        with closing(camera.capture(stop, set_format)) as frames:
            origin = None
            for time_ns, pixels in frames:
                if origin is None:
                    origin = time_ns
                if time_ns >= origin + args.seconds * 1e9:
                    break
                yield time_ns, pixels


def paced_frames(source, args, stop):
    start = perf_counter_ns()
    for time_ns, payload in source:
        if stop.is_set():
            break
        if args.source != "camera":
            remaining = (start + time_ns - perf_counter_ns()) * 1e-9
            while remaining > 0:
                sleep(min(remaining, 0.05))
                if stop.is_set():
                    return
                remaining = (start + time_ns - perf_counter_ns()) * 1e-9
            observed_ns = start + time_ns
            if isinstance(payload, HandObservation):
                payload = replace(payload, time_ns=observed_ns)
        else:
            observed_ns = time_ns
        yield observed_ns, payload


def read_labels(path):
    if path is None:
        return {}
    labels = {}
    with path.open(newline="", encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            raw_frame = (row.get("frame") or "").strip()
            detected = (row.get("detected") or "").strip()
            if not raw_frame or detected not in ("0", "1"):
                raise ValueError("Etiketler için benzersiz 1 tabanlı frame ve 0/1 detected gerekli.")
            sequence = int(raw_frame)
            if sequence < 1 or sequence in labels:
                raise ValueError("Etiketler için benzersiz 1 tabanlı frame ve 0/1 detected gerekli.")
            if detected == "1":
                raw_x = (row.get("x") or "").strip()
                raw_y = (row.get("y") or "").strip()
                if not raw_x or not raw_y:
                    raise ValueError("detected=1 satırlarında x ve y koordinatları boş olamaz.")
                point = (float(raw_x), float(raw_y))
                if not all(0 <= value <= 1 for value in point):
                    raise ValueError("Etiket koordinatları 0–1 aralığında olmalıdır.")
            else:
                point = None
            labels[sequence] = point
    return labels


def compare_label(sequence, labels, observation, quality, errors):
    if sequence not in labels:
        return
    expected = labels[sequence]
    detected = observation.detected
    if detected and expected is not None:
        quality["tp"] += 1
        x, y = observation.landmarks[8]
        width, height = observation.frame_size
        error = hypot((x - expected[0]) * width, (y - expected[1]) * height)
        errors.append(100 * error / hypot(width, height))
    elif detected:
        quality["fp"] += 1
    elif expected is not None:
        quality["fn"] += 1
    else:
        quality["tn"] += 1


def run(args, profile, labels):
    profile = replace(profile, camera_size=args.camera_size or profile.camera_size,
                      tracking_width=args.tracking_width or profile.tracking_width)
    stop = Event()
    latest = LatestFrame()
    captured = 0
    processed = 0
    detected_frames = 0
    inference = []
    processing = []
    errors = []
    worker_errors = []
    quality = dict(tp=0, fp=0, tn=0, fn=0)
    source_format = {}
    gesture, drawing = GestureEngine(), StrokeEngine()
    with ExitStack() as stack:
        tracker = None if args.source == "synthetic" else stack.enter_context(
            HandTrackingEngine(args.model)
        )
        raster = None
        qt_app = None
        if args.raster:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            from PySide6.QtGui import QGuiApplication
            from geoair.raster import RasterCache

            qt_app = QGuiApplication.instance() or QGuiApplication([])
            raster = RasterCache()

        def consume(sequence, time_ns, pixels):
            nonlocal processed, detected_frames
            begin = perf_counter_ns()
            if tracker:
                observation, model_ms = tracker.detect(pixels, time_ns, profile.tracking_width)
                inference.append(model_ms)
            else:
                observation = pixels
            for event in gesture.update(observation):
                drawing.handle(event, gesture.thresholds[0])
            if raster:
                raster.update(drawing)
            source_format.setdefault("input_frame_size", observation.frame_size)
            processing.append((perf_counter_ns() - begin) / 1e6)
            processed += 1
            detected_frames += observation.detected
            compare_label(sequence, labels, observation, quality, errors)

        def produce():
            nonlocal captured
            try:
                with closing(source_frames(args, profile, stop, source_format)) as source:
                    for time_ns, frame in paced_frames(source, args, stop):
                        if latest.publish(time_ns, frame) is None:
                            break
                        captured += 1
            except Exception as error:
                worker_errors.append(error)
            finally:
                latest.close()

        meter = ProcessMeter()
        started = perf_counter_ns()
        if args.mode == "max":
            with closing(source_frames(args, profile, stop, source_format)) as source:
                for captured, (time_ns, frame) in enumerate(source, 1):
                    consume(captured, time_ns, frame)
        else:
            producer = Thread(target=produce, name="GeoAir-BenchmarkCapture", daemon=True)
            producer.start()
            try:
                sequence = 0
                while (frame := latest.claim(sequence)) is not None:
                    sequence = frame.sequence
                    consume(sequence, frame.time_ns, frame.pixels)
            finally:
                stop.set()
                latest.close()
                producer.join()
        if worker_errors:
            raise worker_errors[0]
        if not processed:
            raise ValueError("Benchmark için işlenebilir kare gelmedi.")
        drawing.finish()
        elapsed = max(1e-9, (perf_counter_ns() - started) * 1e-9)
        cpu, ram = meter.sample()
    report = {
        "profile": profile.name,
        "source": args.source,
        "mode": args.mode,
        "requested_camera_size": profile.camera_size if args.source == "camera" else None,
        "requested_camera_fps": (args.fps or profile.camera_fps) if args.source == "camera" else None,
        "tracking_width_limit": profile.tracking_width if tracker else None,
        "raster_enabled": bool(raster),
        "wall_seconds": round(elapsed, 6),
        "processed_fps": round(processed / elapsed, 2),
        "captured_frames": captured,
        "processed_frames": processed,
        "skipped_frames": captured - processed,
        "overwritten_frames": latest.overwritten,
        "detected_frames": detected_frames,
        "completed_strokes": len(drawing.strokes),
        "board_limit_reached": drawing.limit_reached,
        "process_cpu_one_core_percent": round(cpu, 2),
        "working_set_mib_at_end": round(ram / (1024 ** 2), 2) if ram is not None else None,
        "model_ms": asdict(latency(inference)) if tracker else None,
        "processing_ms": asdict(latency(processing)),
        **source_format,
    }
    if labels:
        tp, fp, fn = quality["tp"], quality["fp"], quality["fn"]
        report["quality"] = {
            **quality, "labeled_frames": len(labels), "processed_labeled_frames": sum(quality.values()),
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "mean_index_error_percent_of_diagonal": fmean(errors) if errors else None,
        }
    if tracker is None:
        report["note"] = "Sentetik koordinatlar model doğruluğunu ve çıkarım süresini ölçmez."
    return report


def camera_size(value):
    try:
        width, height = map(int, value.lower().split("x"))
        if width < 1 or height < 1:
            raise ValueError
        return width, height
    except ValueError as error:
        raise argparse.ArgumentTypeError("Boyutu 640x480 biçiminde yaz.") from error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("synthetic", "video", "camera"), default="synthetic")
    parser.add_argument("--mode", choices=("max", "realtime"), default="max")
    parser.add_argument("--profile", choices=(*PROFILES, "all"), default="Lite")
    parser.add_argument("--seconds", type=float, default=5)
    parser.add_argument("--fps", type=float)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--labels", type=Path, help="Video için frame,detected,x,y başlıklı CSV")
    parser.add_argument("--camera-index", type=int, default=0)
    parser.add_argument("--backend", choices=backends())
    parser.add_argument("--camera-size", type=camera_size)
    parser.add_argument("--tracking-width", type=int)
    parser.add_argument("--model", type=Path, default=MODEL_PATH)
    parser.add_argument("--raster", action="store_true")
    args = parser.parse_args(argv)
    if not 0 < args.seconds <= 1800 or (args.fps is not None and not 0 < args.fps <= 240):
        parser.error("--seconds 0–1800, --fps 0–240 aralığında olmalı.")
    if args.camera_index < 0 or (args.tracking_width is not None and args.tracking_width < 1):
        parser.error("Kamera indeksi negatif olamaz ve takip genişliği pozitif olmalı.")
    if args.source == "video" and args.video is None:
        parser.error("Video kaynağı için --video dosyayı belirtmeli.")
    if args.labels and args.source != "video":
        parser.error("--labels yalnızca video kaynağıyla kullanılır.")
    try:
        labels = read_labels(args.labels)
        profiles = PROFILES.values() if args.profile == "all" else (PROFILES[args.profile],)
        reports = [run(args, profile, labels) for profile in profiles]
    except (OSError, ImportError, RuntimeError, ValueError, KeyError) as error:
        parser.exit(1, f"Benchmark hatası: {error}\n")
    print(json.dumps(reports, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
