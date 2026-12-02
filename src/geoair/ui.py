from queue import Empty, Queue
from threading import Event, Thread
from time import perf_counter_ns

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QGridLayout,
    QGroupBox, QLabel, QMainWindow, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from .board import BOARD_MODES, BOARD_MODE_LABELS, Board
from .camera import CameraEngine, CameraFormat, list_cameras
from .config import BOARD_SIZE, MODEL_PATH, TRACKING_GAP_NS
from .drawing import StrokeEngine
from .geometry import Fit
from .gestures import GESTURE_MODES, GESTURE_MODE_LABELS, GestureEngine
from .pipeline import CameraPipeline
from .profiles import CAMERA_SIZES, PROFILES
from .raster import GUIDE_LABELS, GUIDE_ORDER
from .telemetry import ProcessMeter, Telemetry, resident_bytes
from .toolbar import AirToolbar, THEME_ORDER, THEMES
from .tracking import require_model

_RECOGNIZED_TR = {
    "line": "Doğru Parçası",
    "triangle": "Üçgen",
    "square": "Kare",
    "rect": "Dikdörtgen",
    "circle": "Çember",
    "ellipse": "Elips",
}


class MainWindow(QMainWindow):
    def __init__(self, camera_lookup=list_cameras, pipeline_factory=CameraPipeline,
                 model_path=MODEL_PATH, auto_scan=True):
        super().__init__()
        self.setWindowTitle("GeoAir Studio 0.3")
        self.resize(1120, 780)
        self.camera_lookup = camera_lookup
        self.pipeline_factory = pipeline_factory
        self.model_path = model_path
        self.gesture = GestureEngine()
        self.drawing = StrokeEngine()
        self.toolbar = AirToolbar()
        self.metrics = Telemetry()
        self.meter = ProcessMeter()
        self.session = None
        self.pending_restart = False
        self.paused = False
        self.closing = False
        self._toolbar_captured = False
        self._dialog_open = False
        self._was_maximized = False
        self.scan = None
        self.scan_cancel = Event()
        self.scan_results = Queue(maxsize=1)
        self.format_seen = None
        self.accept_from = 0
        self.last_observation_wall_ns = None

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        self.controls = QWidget()
        grid = QGridLayout(self.controls)
        grid.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.controls)

        self.camera_select = QComboBox()
        self.refresh = QPushButton("Kameraları tara")
        self.refresh.clicked.connect(self._scan_cameras)
        self.camera_toggle = QPushButton("Kamerayı aç")
        self.camera_toggle.clicked.connect(self._toggle_camera)
        self.camera_toggle.setEnabled(False)
        self.profile_select = QComboBox()
        self.profile_select.addItems(PROFILES)
        self.size_select = QComboBox()
        for width, height in CAMERA_SIZES:
            self.size_select.addItem(f"{width} × {height}")
        self.mirror = QCheckBox("Aynala")
        self.mirror.setChecked(True)

        grid.addWidget(QLabel("Kamera"), 0, 0)
        grid.addWidget(self.camera_select, 0, 1, 1, 2)
        grid.addWidget(self.refresh, 0, 3)
        grid.addWidget(self.camera_toggle, 0, 4)
        grid.addWidget(QLabel("Profil"), 0, 5)
        grid.addWidget(self.profile_select, 0, 6)
        grid.addWidget(self.size_select, 0, 7)
        grid.addWidget(self.mirror, 0, 8)

        self.tool = QPushButton("Kalem")
        self.tool.setCheckable(True)
        self.tool.toggled.connect(self._tool_changed)
        self.color = QPushButton("Renk")
        self.color.clicked.connect(self._choose_color)
        self._update_color()
        self.width_spin = QSpinBox()
        self.width_spin.setRange(1, 30)
        self.width_spin.setValue(self.drawing.width)
        self.width_spin.setSuffix(" px")
        self.width_spin.valueChanged.connect(self._set_width)
        undo = QPushButton("Geri al")
        undo.clicked.connect(self._undo)
        clear = QPushButton("Temizle")
        clear.clicked.connect(self._clear)
        full = QPushButton("Tam ekran")
        full.clicked.connect(self._fullscreen)
        developer = QPushButton("Geliştirici")
        developer.setCheckable(True)
        developer.toggled.connect(self._developer_toggled)
        self.developer_toggle = developer
        for col, widget in enumerate((self.tool, self.color, QLabel("Kalınlık"), self.width_spin,
                                      undo, clear, full, developer)):
            grid.addWidget(widget, 1, col)

        self.board_mode_select = QComboBox()
        for mode in BOARD_MODES:
            self.board_mode_select.addItem(BOARD_MODE_LABELS[mode], mode)
        self.board_mode_select.currentIndexChanged.connect(self._board_mode_changed)

        self.guide_select = QComboBox()
        for guide in GUIDE_ORDER:
            self.guide_select.addItem(GUIDE_LABELS[guide], guide)
        self.guide_select.currentIndexChanged.connect(self._guide_changed)

        self.theme_select = QComboBox()
        for theme_id in THEME_ORDER:
            self.theme_select.addItem(THEMES[theme_id].name, theme_id)
        self.theme_select.currentIndexChanged.connect(self._theme_changed)

        self.smart_shape_toggle = QPushButton("Akıllı Şekil (S)")
        self.smart_shape_toggle.setCheckable(True)
        self.smart_shape_toggle.toggled.connect(self._smart_shape_toggled)

        convert_shape = QPushButton("Şekle Dönüştür (G)")
        convert_shape.clicked.connect(self._convert_last_shape)

        grid.addWidget(QLabel("Ortam (B)"), 2, 0)
        grid.addWidget(self.board_mode_select, 2, 1, 1, 2)
        grid.addWidget(QLabel("Kılavuz (K)"), 2, 3)
        grid.addWidget(self.guide_select, 2, 4)
        grid.addWidget(QLabel("Tema (T)"), 2, 5)
        grid.addWidget(self.theme_select, 2, 6)
        grid.addWidget(self.smart_shape_toggle, 2, 7)
        grid.addWidget(convert_shape, 2, 8)

        self.gesture_mode_select = QComboBox()
        for mode in GESTURE_MODES:
            self.gesture_mode_select.addItem(GESTURE_MODE_LABELS[mode], mode)
        self.gesture_mode_select.currentIndexChanged.connect(self._gesture_mode_changed)
        grid.addWidget(QLabel("Çizim Jesti"), 3, 0)
        grid.addWidget(self.gesture_mode_select, 3, 1, 1, 2)

        self.board = Board(self.drawing, self.metrics, self.toolbar, self._handle_toolbar_click)
        layout.addWidget(self.board, 1)

        self.developer = QGroupBox("El takibi ve performans")
        dev = QGridLayout(self.developer)
        self.sensitivity = self._decimal(0.60, 1.50, 1.00, 0.05)
        self.cutoff = self._decimal(0.30, 8.00, 1.70, 0.10)
        self.beta = self._decimal(0.00, 0.25, 0.045, 0.005, 3)
        self.landmarks = QCheckBox("21 referans noktasını göster")
        self.landmarks.toggled.connect(self._landmarks_toggled)
        self.readout = QLabel()
        self.readout.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        for col, (label, widget) in enumerate((
            ("Pinch hassasiyeti", self.sensitivity),
            ("Filtre kesim frekansı (Hz)", self.cutoff),
            ("Hıza duyarlılık (β)", self.beta),
        )):
            dev.addWidget(QLabel(label), 0, col * 2)
            dev.addWidget(widget, 0, col * 2 + 1)
            widget.valueChanged.connect(self._gesture_settings)
        dev.addWidget(self.landmarks, 1, 0, 1, 6)
        dev.addWidget(self.readout, 2, 0, 1, 6)
        layout.addWidget(self.developer)
        self.developer.hide()

        self.camera_select.currentIndexChanged.connect(self._configuration_changed)
        self.profile_select.currentTextChanged.connect(self._profile_changed)
        self.size_select.currentIndexChanged.connect(self._configuration_changed)
        self.mirror.toggled.connect(self._gesture_settings)

        for key, function in (
            ("Ctrl+Z", self._undo),
            ("Ctrl+Y", self._redo),
            ("Ctrl+Shift+Z", self._redo),
            ("Ctrl+Shift+Delete", self._clear),
            ("E", self.tool.toggle),
            ("T", self._cycle_theme),
            ("B", self._cycle_board_mode),
            ("K", self._cycle_guide),
            ("S", self._toggle_smart_shapes),
            ("G", self._convert_last_shape),
            ("F11", self._fullscreen),
            ("Esc", self._exit_fullscreen),
            ("F8", developer.toggle),
        ):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(function)

        self.display_timer = QTimer(self)
        self.display_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.display_timer.timeout.connect(self._tick)
        self.display_timer.setInterval(round(1000 / self.profile.display_fps))
        self.metrics_timer = QTimer(self)
        self.metrics_timer.timeout.connect(self._metrics_tick)
        self.statusBar().showMessage("Kamera kapalı")
        if auto_scan:
            QTimer.singleShot(0, self._scan_cameras)

    @property
    def profile(self):
        return PROFILES[self.profile_select.currentText()]

    @staticmethod
    def _decimal(low, high, value, step, decimals=2):
        widget = QDoubleSpinBox()
        widget.setRange(low, high)
        widget.setDecimals(decimals)
        widget.setSingleStep(step)
        widget.setValue(value)
        return widget

    def _scan_cameras(self):
        if self.session is not None or self.scan is not None or self.closing:
            return
        self.refresh.setEnabled(False)
        self.camera_toggle.setEnabled(False)
        self.scan_cancel.clear()
        self.statusBar().showMessage("Kameralar taranıyor…")
        self.scan = Thread(target=self._probe, name="GeoAir-CameraScan", daemon=True)
        self.scan.start()
        self.display_timer.start()

    def _probe(self):
        try:
            self.scan_results.put((self.camera_lookup(self.scan_cancel), None))
        except Exception as error:
            self.scan_results.put(([], f"Kamera taraması başarısız: {error}"))

    def _finish_scan(self):
        try:
            devices, error = self.scan_results.get_nowait()
        except Empty:
            return
        previously_selected = self.camera_select.currentData()
        self.camera_select.blockSignals(True)
        self.camera_select.clear()
        for device in devices:
            self.camera_select.addItem(device.label, device)
            if device == previously_selected:
                self.camera_select.setCurrentIndex(self.camera_select.count() - 1)
        self.camera_select.blockSignals(False)
        self.scan = None
        self.refresh.setEnabled(True)
        self.camera_toggle.setEnabled(bool(devices))
        self.statusBar().showMessage(error or (
            "Kamera hazır. Açmak için düğmeye bas." if devices else
            "Kamera bulunamadı. Bağlantıyı ve Windows kamera iznini kontrol et."
        ))

    def _toggle_camera(self):
        if self.session is None:
            self._start_camera()
        else:
            self._stop_camera()

    def _start_camera(self):
        device = self.camera_select.currentData()
        if not device or self.closing:
            return
        try:
            require_model(self.model_path)
        except FileNotFoundError as error:
            self.statusBar().showMessage(str(error))
            return
        self.metrics.reset()
        self._reset_gesture()
        self.paused = False
        self.format_seen = None
        requested = CameraFormat(CAMERA_SIZES[self.size_select.currentIndex()], self.profile.camera_fps)
        self.session = self.pipeline_factory(CameraEngine(device, requested), self.profile.tracking_width,
                                             self.model_path, self.metrics)
        self.session.start()
        self.display_timer.start()
        self.refresh.setEnabled(False)
        self.camera_toggle.setText("Kamerayı kapat")
        self.camera_toggle.setEnabled(True)
        self.statusBar().showMessage("Kamera ve el takip modeli açılıyor…")

    def _stop_camera(self, restart=False):
        self.pending_restart = restart
        self._reset_gesture()
        self.paused = True
        self.session.shutdown()
        self.camera_toggle.setEnabled(False)
        self.board.set_frame(None)
        self.board.update()
        self.statusBar().showMessage("Kamera kapatılıyor…")

    def _profile_changed(self, *_):
        self.size_select.blockSignals(True)
        self.size_select.setCurrentIndex(CAMERA_SIZES.index(self.profile.camera_size))
        self.size_select.blockSignals(False)
        self.display_timer.setInterval(round(1000 / self.profile.display_fps))
        self._configuration_changed()

    def _configuration_changed(self, *_):
        if self.session is not None and not self.closing and (not self.paused or self.pending_restart):
            self._stop_camera(restart=True)
        else:
            self._reset_gesture()

    def _reset_gesture(self, discard_inflight: bool = True):
        self.gesture.reset()
        self.drawing.finish()
        self._toolbar_captured = False
        self.toolbar.clear_hover()
        if discard_inflight:
            self.accept_from = perf_counter_ns()
        self.last_observation_wall_ns = None
        self.board.drawing_active = False
        self.board.cursor = self.board.observation = None
        self.board.update()

    def _gesture_mode_changed(self, *_):
        mode = self.gesture_mode_select.currentData()
        if not mode:
            return
        self._reset_gesture()
        if self.session is not None:
            self.session.output.drain()
        self.gesture.mode = mode
        if mode == "index":
            self.statusBar().showMessage(
                "Çizim Jesti: Tek Parmak — yalnızca işaret parmağını açık tutarak çiz."
            )
        else:
            self.statusBar().showMessage(
                "Çizim Jesti: Çimdik (Pinch) — başparmakla işaret parmağını birleştirerek çiz."
            )

    def _gesture_settings(self, *_):
        self._reset_gesture()
        if self.session is not None:
            self.session.output.drain()
        self.gesture.mirror = self.board.mirror = self.mirror.isChecked()
        self.gesture.sensitivity = self.sensitivity.value()
        self.gesture.filter.min_cutoff = self.cutoff.value()
        self.gesture.filter.beta = self.beta.value()

    def _sync_controls_from_drawing(self):
        self.tool.blockSignals(True)
        self.tool.setChecked(self.drawing.tool == "eraser")
        self.tool.setText("Silgi" if self.drawing.tool == "eraser" else "Kalem")
        self.tool.blockSignals(False)
        self.width_spin.blockSignals(True)
        self.width_spin.setValue(self.drawing.width)
        self.width_spin.blockSignals(False)
        self.smart_shape_toggle.blockSignals(True)
        self.smart_shape_toggle.setChecked(self.drawing.smart_shapes)
        self.smart_shape_toggle.blockSignals(False)
        self._update_color()

    def _activate_toolbar_button(self, button_id: str):
        if button_id == "action:custom_color":
            self._choose_color()
            return
        status = self.toolbar.apply(button_id, self.drawing)
        self._sync_controls_from_drawing()
        if status:
            self.statusBar().showMessage(status)
        self.board.update()

    def _handle_toolbar_click(self, board_point) -> bool:
        hit = self.toolbar.hit_test(board_point)
        if hit is not None:
            self._activate_toolbar_button(hit.id)
            return True
        if self.toolbar.contains_panel(board_point):
            return True
        if self.toolbar.open_panel is not None:
            self.toolbar.close_popover()
            self.board.update()
            return True
        return False

    def _theme_changed(self, *_):
        theme_id = self.theme_select.currentData()
        if theme_id:
            self.toolbar.set_theme(theme_id)
            self.statusBar().showMessage(f"Tema: {THEMES[theme_id].name}")
            self.board.update()

    def _cycle_theme(self):
        theme_id = self.toolbar.cycle_theme()
        self.theme_select.blockSignals(True)
        self.theme_select.setCurrentIndex(THEME_ORDER.index(theme_id))
        self.theme_select.blockSignals(False)
        self.statusBar().showMessage(f"Tema: {THEMES[theme_id].name}")
        self.board.update()

    def _board_mode_changed(self, *_):
        mode = self.board_mode_select.currentData()
        if mode:
            self.board.set_board_mode(mode)
            self.statusBar().showMessage(f"Tahta ortamı: {BOARD_MODE_LABELS[mode]}")

    def _cycle_board_mode(self):
        idx = (BOARD_MODES.index(self.board.board_mode) + 1) % len(BOARD_MODES)
        mode = BOARD_MODES[idx]
        self.board_mode_select.blockSignals(True)
        self.board_mode_select.setCurrentIndex(idx)
        self.board_mode_select.blockSignals(False)
        self.board.set_board_mode(mode)
        self.statusBar().showMessage(f"Tahta ortamı: {BOARD_MODE_LABELS[mode]}")

    def _guide_changed(self, *_):
        guide = self.guide_select.currentData()
        if guide:
            self.board.set_guide(guide)
            self.statusBar().showMessage(f"Tahta kılavuzu: {GUIDE_LABELS[guide]}")

    def _cycle_guide(self):
        idx = (GUIDE_ORDER.index(self.board.guide) + 1) % len(GUIDE_ORDER)
        guide = GUIDE_ORDER[idx]
        self.guide_select.blockSignals(True)
        self.guide_select.setCurrentIndex(idx)
        self.guide_select.blockSignals(False)
        self.board.set_guide(guide)
        self.statusBar().showMessage(f"Tahta kılavuzu: {GUIDE_LABELS[guide]}")

    def _smart_shape_toggled(self, checked):
        self.drawing.smart_shapes = checked
        self.statusBar().showMessage(
            "Akıllı şekil düzeltme açık." if checked else "Akıllı şekil düzeltme kapalı."
        )
        self.board.update()

    def _toggle_smart_shapes(self):
        self.smart_shape_toggle.toggle()

    def _convert_last_shape(self):
        recognized = self.drawing.convert_last_stroke_to_shape(aspect_ratio=1.0)
        if recognized is not None:
            label = _RECOGNIZED_TR.get(recognized.kind, recognized.kind)
            self.statusBar().showMessage(f"Son çizim şekle dönüştürüldü: {label}")
            self.board.update()
        else:
            self.statusBar().showMessage("Dönüştürülebilecek uygun bir son çizim bulunamadı.")

    def _tick(self):
        if self.scan is not None:
            self._finish_scan()
        session = self.session
        if session is None:
            if self.scan is None:
                self.display_timer.stop()
                if self.closing:
                    self.close()
            return
        actual, error = session.status()
        if not session.alive:
            session.join(0)
            self.session = None
            self._reset_gesture()
            self.board.set_frame(None)
            self.camera_toggle.setText("Kamerayı aç")
            self.camera_toggle.setEnabled(bool(self.camera_select.count()))
            self.refresh.setEnabled(True)
            self.statusBar().showMessage(error or "Kamera kapalı")
            if self.pending_restart and not self.closing:
                self.pending_restart = False
                self._start_camera()
            elif self.closing and self.scan is None:
                self.close()
            return
        if self.paused or error:
            if error and not self.paused:
                self._stop_camera()
                self.statusBar().showMessage(error)
            return

        if self._dialog_open:
            session.output.drain()
            frame = session.frames.peek()
            if frame is not None and frame is not self.board.frame:
                self.board.set_frame(frame)
                self.board.update()
            return

        if actual and actual != self.format_seen:
            if self.format_seen is not None:
                self._reset_gesture()
            self.format_seen = actual
            self.toolbar.set_bounds(Fit.inside(actual.size, BOARD_SIZE))
            width, height = actual.size
            requested = session.camera.requested
            fps = f"{actual.fps:g} FPS" if actual.fps > 0 else "sürücü FPS bildirmedi"
            self.statusBar().showMessage(
                f"İstenen {requested.size[0]}×{requested.size[1]} @ {requested.fps:g} | "
                f"Kare {width}×{height} · {fps} | Yazmak için başparmakla işaret parmağını birleştir."
            )
        render = False
        frame = session.frames.peek()
        if frame is not None and frame is not self.board.frame:
            self.board.set_frame(frame)
            render = True

        observations, dropped = session.output.drain()
        if dropped:
            self.metrics.delivery_dropped(dropped)
            self._reset_gesture(discard_inflight=False)
        now = perf_counter_ns()
        for observation in observations:
            if observation.time_ns < self.accept_from:
                continue
            if actual and observation.frame_size != actual.size:
                continue
            self.toolbar.set_bounds(Fit.inside(observation.frame_size, BOARD_SIZE))
            self.last_observation_wall_ns = now
            for event in self.gesture.update(observation):
                if event.kind == "begin":
                    hit = self.toolbar.hit_test(event.point)
                    if hit is not None:
                        self._activate_toolbar_button(hit.id)
                        self._toolbar_captured = True
                        continue
                    if self.toolbar.contains_panel(event.point):
                        self._toolbar_captured = True
                        continue
                    if self.toolbar.open_panel is not None:
                        self.toolbar.close_popover()
                    if not self.drawing.eraser and self.drawing.tool in ("pen", "shape") and self.drawing.limit_reached:
                        self.statusBar().showMessage("Tahta dolu. Yeni çizim için silgiyi kullan veya tahtayı temizle.")
                    self.drawing.handle(event, self.gesture.thresholds[0])
                elif event.kind == "point":
                    if not self._toolbar_captured:
                        self.drawing.handle(event, self.gesture.thresholds[0])
                elif event.kind == "end":
                    if self._toolbar_captured:
                        self._toolbar_captured = False
                    else:
                        self.drawing.handle(event, self.gesture.thresholds[0])
            dwell_hit = self.toolbar.hover(
                self.gesture.cursor,
                now,
                self.drawing.has_active or self._toolbar_captured,
            )
            if dwell_hit is not None:
                self._activate_toolbar_button(dwell_hit)
            self.board.cursor = self.gesture.cursor
            self.board.observation = observation
            self.board.drawing_active = bool(
                self.drawing.has_active
                or (
                    self.gesture.active
                    and not self._toolbar_captured
                    and self.drawing.tool != "pointer"
                )
            )
            render = True
        if not observations and self.gesture.cursor is not None:
            dwell_hit = self.toolbar.hover(
                self.gesture.cursor,
                now,
                self.drawing.has_active or self._toolbar_captured,
            )
            if dwell_hit is not None:
                self._activate_toolbar_button(dwell_hit)
            if self.toolbar.dwell_progress > 0:
                render = True
        if (
            self.gesture.last_time is not None
            and self.last_observation_wall_ns is not None
            and now - self.last_observation_wall_ns > max(TRACKING_GAP_NS, 500_000_000)
        ):
            self._reset_gesture(discard_inflight=False)
        if render:
            self.board.update()

    def _set_width(self, width):
        self.drawing.width = width
        self.board.update()

    def _tool_changed(self, erase):
        self._reset_gesture()
        self.drawing.tool = "eraser" if erase else "pen"
        self.tool.setText("Silgi" if erase else "Kalem")
        self.toolbar.close_popover()
        self.board.update()

    def _update_color(self):
        if self.drawing.color == "rainbow":
            border = (
                "qlineargradient(x1:0, y1:0, x2:1, y2:0, "
                "stop:0 #e53935, stop:0.33 #fb8c00, stop:0.66 #43a047, stop:1 #1e88e5)"
            )
        else:
            border = self.drawing.color
        self.color.setStyleSheet(f"QPushButton {{ border-bottom: 3px solid {border}; padding: 4px; }}")

    def _choose_color(self):
        self._reset_gesture()
        self._dialog_open = True
        try:
            initial = QColor("#38bdf8" if self.drawing.color == "rainbow" else self.drawing.color)
            color = QColorDialog.getColor(initial, self, "Kalem rengi")
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()
        if color.isValid():
            self.drawing.color = color.name()
            if self.drawing.tool not in ("pen", "shape"):
                self.drawing.tool = "pen"
            self._sync_controls_from_drawing()
            self.board.update()

    def _undo(self):
        self._reset_gesture()
        if self.drawing.undo():
            self.statusBar().showMessage("Son işlem geri alındı.")
        self.board.update()

    def _redo(self):
        self._reset_gesture()
        if self.drawing.redo():
            self.statusBar().showMessage("İşlem ileri alındı.")
        self.board.update()

    def _clear(self):
        self._reset_gesture()
        self.drawing.clear()
        self.toolbar.close_popover()
        self.board.update()

    def _fullscreen(self):
        if self.isFullScreen():
            self._exit_fullscreen()
        else:
            self._was_maximized = self.isMaximized()
            self.controls.hide()
            self.statusBar().hide()
            self.showFullScreen()

    def _exit_fullscreen(self):
        if self.isFullScreen():
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
            self.controls.show()
            self.statusBar().show()

    def _landmarks_toggled(self, checked):
        self.board.show_landmarks = checked
        self.board.update()

    def _developer_toggled(self, checked):
        self.developer.setVisible(checked)
        if checked:
            self.meter = ProcessMeter()
            self.metrics_timer.start(1000)
            self._metrics_tick(initial=True)
        else:
            self.metrics_timer.stop()

    def _metrics_tick(self, initial=False):
        data = self.metrics.snapshot()
        cpu, ram = (None, resident_bytes()) if initial else self.meter.sample()
        processing, model = data["processing"], data["model"]
        cpu_label = f"{cpu:.1f}%" if cpu is not None else "—"
        ram_label = f"{ram / (1024 ** 2):.1f} MiB" if ram is not None else "—"
        duration = lambda n: f"{n:.2f}" if n is not None else "—"
        overwritten = self.session.frames.overwritten if self.session is not None else 0
        hand = self.board.observation is not None and self.board.observation.detected
        self.readout.setText(
            f"Kamera {data['capture_fps']:.1f} FPS · Takip {data['tracking_fps']:.1f} FPS · "
            f"Render {data['render_fps']:.1f} FPS · El {'algılandı' if hand else 'algılanmadı'}\n"
            f"Model ort. {duration(model.mean)} ms · Kare işleme (ort./P50/P95/P99) "
            f"{duration(processing.mean)} / {duration(processing.p50)} / "
            f"{duration(processing.p95)} / {duration(processing.p99)} ms\n"
            f"Süreç CPU {cpu_label} (bir mantıksal çekirdek = %100) · RAM {ram_label} · "
            f"Takipte atlanan {data['skipped']} · Üstüne yazılan {overwritten} · "
            f"Arayüzde atlanan {data['delivery_drops']}"
        )

    def closeEvent(self, event):
        if self.session is None and self.scan is None:
            self.display_timer.stop()
            self.metrics_timer.stop()
            event.accept()
            return
        if not self.closing:
            self.closing = True
            self.controls.setEnabled(False)
            self.scan_cancel.set()
            if self.session is not None:
                self._stop_camera()
            self.statusBar().showMessage("Kamera ve el takip kaynaklarının kapanması bekleniyor…")
        event.ignore()


def run():
    application = QApplication([])
    application.setApplicationName("GeoAir Studio")
    window = MainWindow()
    window.show()
    return application.exec()
