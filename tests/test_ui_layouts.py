from importlib.util import find_spec
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.config import BOARD_SIZE
from geoair.drawing import StrokeEngine
from geoair.geometry import Fit
from geoair.toolbar import AirToolbar, ODAK_COLORS


class BottomCapsuleTests(unittest.TestCase):
    def test_bottom_capsule_fits_16_9_and_4_3_and_popovers_open_above(self):
        drawing = StrokeEngine()
        for size in ((1280, 720), (640, 480)):
            area = Fit.inside(size, BOARD_SIZE)
            toolbar = AirToolbar(area=area, dock_position="bottom")
            self.assertGreaterEqual(toolbar.dock_rect.x, area.x)
            self.assertLessEqual(toolbar.dock_rect.right, area.x + area.width)
            self.assertGreater(toolbar.dock_rect.y, area.y + area.height * 0.6)

            pen_btn = next(b for b in toolbar.dock_buttons if b.id == "dock:pen")
            self.assertIsNotNone(toolbar.hit_test(pen_btn.rect.center))
            toolbar.apply("dock:pen", drawing)
            self.assertIsNotNone(toolbar.popover_rect)
            self.assertLess(toolbar.popover_rect.bottom, toolbar.dock_rect.y)

            swatch = next(b for b in toolbar.dock_buttons if b.id == f"color:{ODAK_COLORS[0]}")
            toolbar.apply(swatch.id, drawing)
            self.assertEqual(drawing.color, ODAK_COLORS[0])


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class ModernLayoutQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_studio_ders_odak_layouts_render_and_sync_controls(self):
        from geoair.ui import MainWindow, STUDIO_COLORS

        window = MainWindow(auto_scan=False, default_layout="studio", settings_path=None)
        window.show()
        self.app.processEvents()
        try:
            # Default Studio layout
            self.assertEqual(window.layout_mode, "studio")
            self.assertFalse(window.studio_rail.isHidden())
            self.assertFalse(window.studio_inspector.isHidden())
            self.assertTrue(window.ders_bar.isHidden())
            self.assertEqual(window.toolbar.dock_position, "left")
            window.grab()

            # Slider <-> spinbox sync & Studio swatch color selection
            window.width_slider.setValue(14)
            self.assertEqual((window.drawing.width, window.width_spin.value()), (14, 14))
            window.studio_color_buttons[STUDIO_COLORS[2]].click()
            self.assertEqual(window.drawing.color, STUDIO_COLORS[2])

            # Ders layout
            window.set_layout_mode("ders")
            self.app.processEvents()
            self.assertTrue(window.studio_rail.isHidden())
            self.assertTrue(window.studio_inspector.isHidden())
            self.assertFalse(window.ders_bar.isHidden())
            self.assertIn(window.toolbar.theme, ("obsidian", "nordic"))
            window.grab()

            # Odak layout
            window.set_layout_mode("odak")
            self.app.processEvents()
            self.assertTrue(window.studio_rail.isHidden())
            self.assertTrue(window.studio_inspector.isHidden())
            self.assertTrue(window.ders_bar.isHidden())
            self.assertEqual(window.toolbar.dock_position, "bottom")
            self.assertFalse(window.toolbar.collapsed)
            self.assertEqual(window.board.camera_status_pill, "Kamera kapalı")
            window.grab()

            # Settings drawer toggle works across layouts
            window.settings_toggle.setChecked(True)
            self.assertFalse(window.settings_drawer.isHidden())
            window.settings_toggle.setChecked(False)
            self.assertTrue(window.settings_drawer.isHidden())
        finally:
            window.close()

    def test_dock_thickness_capsule_presets_fine_tune_popover_and_all_dock_buttons(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication
        from geoair.ui import MainWindow, UI_THEME_ORDER

        with TemporaryDirectory() as td:
            cfg = Path(td) / "geoair_settings.json"
            window = MainWindow(auto_scan=False, default_layout="ders", settings_path=cfg)
            window.resize(1280, 760)
            window.show()
            self.app.processEvents()
            try:
                # 1:1 cursor alignment in UI (bottom_margin == 0.0)
                self.assertEqual(window.gesture.bottom_margin, 0.0)

                # Top Board Tools Island houses Ortam, Kılavuz, f(x), Belge, Kaydet below header without overlap
                self.assertTrue(window.top_tools_bar.isVisible())
                self.assertGreaterEqual(window.top_tools_bar.geometry().top(), window.header_bar.geometry().bottom())
                for top_btn in (
                    window.ders_env_btn, window.ders_guide_btn, window.ders_fx_btn,
                    window.ders_image_btn, window.ders_save_btn,
                ):
                    self.assertTrue(window.top_tools_bar.isAncestorOf(top_btn))
                self.assertEqual(window.ders_fx_btn.text().strip(), "Grafik")

                # Onboarding card sits directly below top_tools_bar (+12..+28 px) without overlapping dock
                self.assertTrue(window.onboarding_card.isVisible())
                onb_geo = window.onboarding_card.geometry()
                tb_geo = window.top_tools_bar.geometry()
                dock_geo = window.ders_bar.geometry()
                self.assertFalse(onb_geo.intersects(tb_geo))
                self.assertFalse(onb_geo.intersects(dock_geo))
                gap_below_top = onb_geo.top() - (window.top_tools_bar.y() + window.top_tools_bar.height())
                self.assertGreaterEqual(gap_below_top, 12)
                self.assertLessEqual(gap_below_top, 28)

                # Dual-island bottom dock houses draw + thickness + colors (left) and actions (right)
                self.assertFalse(window.ders_bar.isHidden())
                self.assertLessEqual(window.ders_bar.width(), 1260)
                for bid in ("pen", "eraser", "shape", "text", "select", "laser"):
                    self.assertTrue(window._dock_left_island.isAncestorOf(window.ders_tool_buttons[bid]))
                self.assertTrue(window._dock_left_island.isAncestorOf(window.dock_thickness_btn))
                self.assertGreaterEqual(len(window.ders_color_buttons), 4)
                for sw in window.ders_color_buttons.values():
                    self.assertTrue(window._dock_left_island.isAncestorOf(sw))
                for right_btn in (
                    window.ders_air_btn, window.ders_tool_buttons["undo"],
                    window.ders_clear_btn, window.dock_collapse_btn, window.ders_symmetry_btn,
                ):
                    self.assertTrue(window._dock_right_island.isAncestorOf(right_btn))
                self.assertIn("pen", window._popovers)
                self.assertIn("eraser", window._popovers)
                self.assertIn("thickness", window._popovers)

                # Appearance popover opens from ui_theme_toggle, switches all 3 themes & toggles dock_show_labels
                self.assertEqual(window.ui_theme_toggle.text(), "Temalar")
                self.assertFalse(window.ui_theme_toggle.icon().isNull())
                window.ui_theme_toggle.click()
                self.app.processEvents()
                self.assertTrue(window._appearance_popover.isVisible())
                for tk in UI_THEME_ORDER:
                    window._appearance_popover.theme_buttons[tk].click()
                    self.app.processEvents()
                    self.assertEqual(window.ui_theme, tk)
                    self.assertEqual(window.ui_theme_toggle.text(), "Temalar")
                    self.assertFalse(window.ui_theme_toggle.icon().isNull())
                    self.assertTrue(window.theme_choice_btns[tk].isChecked())
                    self.assertEqual(window.theme_select.currentData(), tk)
                # Switch to Pure Icon mode (dock_show_labels=False)
                self.assertTrue(window._dock_show_labels)
                window._appearance_popover.labels_check.click()
                self.app.processEvents()
                self.assertFalse(window._dock_show_labels)
                self.assertEqual(
                    window.ders_tool_buttons["pen"].toolButtonStyle(),
                    Qt.ToolButtonStyle.ToolButtonIconOnly,
                )
                self.assertEqual(
                    window.ders_env_btn.toolButtonStyle(),
                    Qt.ToolButtonStyle.ToolButtonIconOnly,
                )
                self.assertEqual(window.dock_thickness_btn.text(), "▾")
                self.assertNotIn("px", window.dock_thickness_btn.text().lower())
                # Switch back to Labeled mode (dock_show_labels=True)
                window._appearance_popover.labels_check.click()
                self.app.processEvents()
                self.assertTrue(window._dock_show_labels)
                self.assertEqual(
                    window.ders_tool_buttons["pen"].toolButtonStyle(),
                    Qt.ToolButtonStyle.ToolButtonTextUnderIcon,
                )
                self.assertEqual(
                    window.ders_env_btn.toolButtonStyle(),
                    Qt.ToolButtonStyle.ToolButtonTextBesideIcon,
                )
                window._appearance_popover.hide()

                # px-free thickness button + visual popover in Pen mode
                window._select_tool("pen")
                self.app.processEvents()
                self.assertTrue(window.dock_thickness_btn.isVisible())
                self.assertEqual(window.dock_thickness_btn.text(), "Kalınlık")
                self.assertNotIn("px", window.dock_thickness_btn.text().lower())
                window.dock_thickness_btn.click()
                self.app.processEvents()
                tpop = window._popovers["thickness"]
                self.assertTrue(tpop.isVisible())
                self.assertLess(tpop.geometry().bottom(), window.ders_bar.geometry().top() + 2)
                self.assertNotIn("px", window._dock_thick_pop_title.text().lower())
                self.assertNotIn("px", window._dock_thick_pop_level.text().lower())
                self.assertEqual(len(window.dock_thickness_preset_buttons), 3)
                for idx, (expected_w, expected_lvl) in enumerate(((3, "İnce"), (6, "Orta"), (12, "Kalın"))):
                    pb = window.dock_thickness_preset_buttons[idx]
                    self.assertNotIn("px", pb.text().lower())
                    pb.click()
                    self.app.processEvents()
                    self.assertEqual(window.drawing.width, expected_w)
                    self.assertEqual(window.width_slider.value(), expected_w)
                    self.assertEqual(window.dock_width_slider.value(), expected_w)
                    self.assertEqual(window._dock_thick_pop_level.text(), expected_lvl)
                    self.assertTrue(pb.isChecked())
                self.assertEqual((window.dock_thickness_slider.minimum(), window.dock_thickness_slider.maximum()), (2, 24))
                window.dock_thickness_slider.setValue(18)
                self.app.processEvents()
                self.assertEqual(window.drawing.width, 18)
                self.assertEqual(window._dock_thick_pop_level.text(), "Çok Kalın")

                # Outside click closes thickness popover cleanly
                click_ev = QMouseEvent(
                    QEvent.Type.MouseButtonPress,
                    QPointF(20.0, 20.0),
                    QPointF(window.board.mapToGlobal(QPointF(20.0, 20.0).toPoint())),
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                QApplication.sendEvent(window.board, click_ev)
                self.app.processEvents()
                self.assertFalse(tpop.isVisible())

                # Drawing begin on board also closes thickness popover
                window.dock_thickness_btn.click()
                self.app.processEvents()
                self.assertTrue(tpop.isVisible())
                window._handle_pointer_event("begin", (400.0, 300.0), False, 1_000_000)
                window._handle_pointer_event("end", (410.0, 300.0), False, 20_000_000)
                self.app.processEvents()
                self.assertFalse(tpop.isVisible())

                # Eraser mode: button label becomes "Boyut", 3 presets set 14 / 26 / 44, slider range 10..56
                window._select_tool("eraser")
                self.app.processEvents()
                self.assertEqual(window.dock_thickness_btn.text(), "Boyut")
                window.dock_thickness_btn.click()
                self.app.processEvents()
                self.assertEqual((window.dock_thickness_slider.minimum(), window.dock_thickness_slider.maximum()), (10, 56))
                for idx, (expected_r, expected_lvl) in enumerate(((14, "Küçük"), (26, "Orta"), (44, "Büyük"))):
                    window.dock_thickness_preset_buttons[idx].click()
                    self.app.processEvents()
                    self.assertEqual(window.drawing.eraser_radius, expected_r)
                    self.assertEqual(window.eraser_size_slider.value(), expected_r)
                    self.assertEqual(window._dock_thick_pop_level.text(), expected_lvl)
                window._close_all_popovers()

                # Vertical dock orientation works cleanly without overflow
                window._on_dock_orientation_changed("vertical")
                self.app.processEvents()
                self.assertLessEqual(window._dock_thickness_box.sizeHint().width(), window.ders_bar.width())

                # Persist dock_show_labels=False across restart
                window._set_dock_show_labels(False)
            finally:
                window.close()

            saved = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertFalse(saved.get("dock_show_labels"))
            win2 = MainWindow(auto_scan=False, default_layout="ders", settings_path=cfg)
            try:
                self.assertFalse(win2._dock_show_labels)
                self.assertFalse(win2._appearance_popover.labels_check.isChecked())
            finally:
                win2.close()

    def test_dock_three_primary_colors_and_fourth_color_wheel_popover(self):
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication
        from geoair.ui import DERS_COLORS, MainWindow

        window = MainWindow(auto_scan=False, default_layout="ders", settings_path=None)
        window.resize(1280, 760)
        window.show()
        self.app.processEvents()
        try:
            # Default Ders mode: exactly 3 primary quick colors + 4th color wheel button visible
            self.assertEqual(DERS_COLORS, ("#0f172a", "#e53935", "#1d4ed8"))
            color_lay = window._dock_color_box.layout()
            visible_swatches = [
                color_lay.itemAt(i).widget()
                for i in range(color_lay.count())
                if color_lay.itemAt(i).widget() is not None
                and not color_lay.itemAt(i).widget().isHidden()
            ]
            self.assertEqual(len(visible_swatches), 4)
            self.assertIs(visible_swatches[0], window.ders_color_buttons["#0f172a"])
            self.assertIs(visible_swatches[1], window.ders_color_buttons["#e53935"])
            self.assertIs(visible_swatches[2], window.ders_color_buttons["#1d4ed8"])
            self.assertIs(visible_swatches[3], window.dock_color_picker_btn)
            self.assertTrue(window.dock_color_picker_btn._is_wheel)
            self.assertTrue(window.dock_color_picker_btn.isVisible())

            # Clicking 4th color wheel opens color popover above dock with 10 presets + custom button
            self.assertIn("color", window._popovers)
            cpop = window._popovers["color"]
            self.assertFalse(cpop.isVisible())
            window.dock_color_picker_btn.click()
            self.app.processEvents()
            self.assertTrue(cpop.isVisible())
            self.assertLess(cpop.geometry().bottom(), window.ders_bar.geometry().top() + 2)
            self.assertEqual(len(window._color_pop_buttons), 10)
            self.assertIn("#16a34a", window._color_pop_buttons)
            self.assertEqual(window._color_popover_custom_btn.text(), "Özel Renk Seç…")

            # Selecting Green (#16a34a) updates drawing.color, closes popover, and activates wheel center dot
            window._color_pop_buttons["#16a34a"].click()
            self.app.processEvents()
            self.assertEqual(window.drawing.color, "#16a34a")
            self.assertFalse(cpop.isVisible())
            self.assertTrue(window.dock_color_picker_btn._selected)
            self.assertEqual(window.dock_color_picker_btn._center_color, "#16a34a")

            # Switching back to a primary color clears wheel active state
            window.ders_color_buttons["#e53935"].click()
            self.app.processEvents()
            self.assertEqual(window.drawing.color, "#e53935")
            self.assertFalse(window.dock_color_picker_btn._selected)
            self.assertIsNone(window.dock_color_picker_btn._center_color)

            # Outside click closes color popover
            window.dock_color_picker_btn.click()
            self.app.processEvents()
            self.assertTrue(cpop.isVisible())
            click_ev = QMouseEvent(
                QEvent.Type.MouseButtonPress,
                QPointF(24.0, 24.0),
                QPointF(window.board.mapToGlobal(QPointF(24.0, 24.0).toPoint())),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(window.board, click_ev)
            self.app.processEvents()
            self.assertFalse(cpop.isVisible())

            # Drawing begin also closes color popover
            window.dock_color_picker_btn.click()
            self.app.processEvents()
            self.assertTrue(cpop.isVisible())
            window._handle_pointer_event("begin", (400.0, 300.0), False, 1_000_000)
            window._handle_pointer_event("end", (410.0, 300.0), False, 20_000_000)
            self.app.processEvents()
            self.assertFalse(cpop.isVisible())
        finally:
            window.close()

    def test_advanced_settings_toggle_no_horizontal_jump_and_outside_click_closes_drawer(self):
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication, QWidget
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window.settings_toggle.setChecked(True)
            self.app.processEvents()

            self.assertTrue(window.settings_drawer.isVisible())
            self.assertEqual(
                window._settings_scroll.verticalScrollBarPolicy(),
                Qt.ScrollBarPolicy.ScrollBarAlwaysOn,
            )
            self.assertEqual(window.advanced_toggle.text(), "Gelişmiş Ayarlar ▾")
            self.assertFalse(window.controls.isVisible())
            vp_w_before = window._settings_scroll.viewport().width()

            # Expand Advanced Settings: arrow flips to ▴, controls become visible, viewport width stays stable
            window.advanced_toggle.click()
            self.app.processEvents()
            self.assertTrue(window.controls.isVisible())
            self.assertEqual(window.advanced_toggle.text(), "Gelişmiş Ayarlar ▴")
            self.assertEqual(window._settings_scroll.viewport().width(), vp_w_before)

            # Expand Gelişmiş / Geliştirici (F8): telemetry group becomes visible, scrolled into view,
            # and viewport width stays unchanged
            self.assertFalse(window.developer.isVisible())
            window.developer_toggle.click()
            self.app.processEvents()
            self.assertTrue(window.developer.isVisible())
            self.assertTrue(window.board.show_debug_cursors)
            self.assertEqual(window._settings_scroll.viewport().width(), vp_w_before)
            dev_rect_in_vp = window._settings_scroll.viewport().rect().intersected(
                window.developer.geometry().translated(
                    window._settings_drawer_content.pos()
                )
            )
            self.assertFalse(dev_rect_in_vp.isEmpty())

            # Collapse Gelişmiş / Geliştirici (F8): hides cleanly with zero viewport width shift
            window.developer_toggle.click()
            self.app.processEvents()
            self.assertFalse(window.developer.isVisible())
            self.assertFalse(window.board.show_debug_cursors)
            self.assertEqual(window._settings_scroll.viewport().width(), vp_w_before)

            # Collapse Advanced Settings: arrow returns to ▾, viewport width unchanged
            window.advanced_toggle.click()
            self.app.processEvents()
            self.assertFalse(window.controls.isVisible())
            self.assertEqual(window.advanced_toggle.text(), "Gelişmiş Ayarlar ▾")
            self.assertEqual(window._settings_scroll.viewport().width(), vp_w_before)

            # Clicking a popup widget (like a QComboBox dropdown) MUST NOT close settings_drawer
            popup = QWidget(window.settings_drawer, Qt.WindowType.Popup)
            popup.resize(120, 80)
            popup.show()
            self.app.processEvents()
            popup_pos = QPointF(20.0, 20.0)
            popup_gpos = QPointF(popup.mapToGlobal(popup_pos.toPoint()))
            popup_press = QMouseEvent(
                QEvent.Type.MouseButtonPress,
                popup_pos,
                popup_gpos,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(popup, popup_press)
            self.app.processEvents()
            popup.close()
            self.assertTrue(window.settings_drawer.isVisible())

            # Clicking outside on the board MUST close settings_drawer AND leave zero strokes
            window.drawing.tool = "pen"
            window._dismiss_onboarding_card()
            self.app.processEvents()
            board_pos = QPointF(180.0, 220.0)
            board_gpos = QPointF(window.board.mapToGlobal(board_pos.toPoint()))
            press = QMouseEvent(
                QEvent.Type.MouseButtonPress,
                board_pos,
                board_gpos,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            release = QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                board_pos,
                board_gpos,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(window.board, press)
            QApplication.sendEvent(window.board, release)
            self.app.processEvents()

            self.assertFalse(window.settings_toggle.isChecked())
            self.assertFalse(window.settings_drawer.isVisible())
            self.assertEqual(len(window.drawing.strokes), 0)
            self.assertIsNone(window.drawing.active)
        finally:
            window.close()

    def test_simple_sliders_and_advanced_spinboxes_sync_bidirectionally(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from geoair.filtering import SMOOTHING_PRESETS
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            slider_signals = {"smooth": 0, "pinch": 0}
            window.smooth_slider.valueChanged.connect(
                lambda _v: slider_signals.__setitem__("smooth", slider_signals["smooth"] + 1)
            )
            window.pinch_slider.valueChanged.connect(
                lambda _v: slider_signals.__setitem__("pinch", slider_signals["pinch"] + 1)
            )

            # 1) Simple smooth_slider -> advanced cutoff & beta spinboxes
            window.smooth_slider.setValue(5)
            self.assertAlmostEqual(window.cutoff.value(), 0.45, places=2)
            self.assertAlmostEqual(window.beta.value(), 0.015, places=3)
            self.assertEqual(window.smooth_slider_label.text(), "Çok Düzgün")
            self.assertAlmostEqual(window.gesture.filter.min_cutoff, 0.45, places=2)
            self.assertAlmostEqual(window.gesture.filter.beta, 0.015, places=3)

            window.smooth_slider.setValue(1)
            self.assertAlmostEqual(window.cutoff.value(), 2.50, places=2)
            self.assertAlmostEqual(window.beta.value(), 0.080, places=3)
            self.assertEqual(window.smooth_slider_label.text(), "Çok Hızlı")
            self.assertEqual(window.smooth_preset_select.currentData(), "custom")

            # 2) Advanced cutoff / beta spinboxes -> smooth_slider & label (without signal loop)
            before_smooth_sigs = slider_signals["smooth"]
            window.cutoff.setValue(0.75)
            window.beta.setValue(0.025)
            self.assertEqual(window.smooth_slider.value(), 4)
            self.assertEqual(window.smooth_slider_label.text(), "Yumuşak")
            self.assertEqual(slider_signals["smooth"], before_smooth_sigs)

            # 3) Yazım profili combobox -> cutoff, beta & smooth_slider
            balanced_idx = window.smooth_preset_select.findData("balanced")
            self.assertGreaterEqual(balanced_idx, 0)
            window.smooth_preset_select.setCurrentIndex(balanced_idx)
            _, bal_cut, bal_beta = SMOOTHING_PRESETS["balanced"]
            self.assertAlmostEqual(window.cutoff.value(), bal_cut, places=2)
            self.assertAlmostEqual(window.beta.value(), bal_beta, places=3)
            self.assertEqual(window.smooth_slider.value(), 3)
            self.assertEqual(window.smooth_slider_label.text(), "Dengeli")
            self.assertEqual(window.smooth_preset_select.currentData(), "balanced")
            self.assertEqual(slider_signals["smooth"], before_smooth_sigs)

            # 4) Advanced pinch spinboxes & sensitivity -> pinch_slider & label (no signal loop)
            before_pinch_sigs = slider_signals["pinch"]
            window.pinch_start_spin.setValue(0.22)
            window.pinch_end_spin.setValue(0.34)
            self.assertEqual(window.pinch_slider.value(), 22)
            self.assertEqual(window.pinch_slider_label.text(), "Sıkı")
            window.sensitivity.setValue(1.40)
            self.assertEqual(window.pinch_slider.value(), 31)  # round(0.22 * 1.40 * 100)
            self.assertEqual(window.pinch_slider_label.text(), "Normal")
            self.assertEqual(slider_signals["pinch"], before_pinch_sigs)

            # 5) Simple pinch_slider -> pinch_start_spin, pinch_end_spin & sensitivity reset to 1.00
            window.pinch_slider.setValue(39)
            self.assertAlmostEqual(window.pinch_start_spin.value(), 0.39, places=2)
            self.assertAlmostEqual(window.pinch_end_spin.value(), 0.50, places=2)
            self.assertAlmostEqual(window.sensitivity.value(), 1.00, places=2)
            self.assertEqual(window.pinch_slider_label.text(), "Kolay")
            self.assertEqual(window.gesture.thresholds, (0.39, 0.50))
        finally:
            window.close()

        # 6) Startup loads saved advanced values into simple sliders consistently
        with TemporaryDirectory() as directory:
            cfg = Path(directory) / "geoair_settings.json"
            cfg.write_text(
                json.dumps(
                    {
                        "min_cutoff": 0.45,
                        "beta": 0.015,
                        "pinch_start": 0.22,
                        "pinch_end": 0.34,
                        "sensitivity": 1.25,
                    }
                ),
                encoding="utf-8",
            )
            w_saved = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                self.assertEqual(w_saved.smooth_slider.value(), 5)
                self.assertEqual(w_saved.smooth_slider_label.text(), "Çok Düzgün")
                self.assertEqual(w_saved.pinch_slider.value(), 28)
                self.assertEqual(w_saved.pinch_slider_label.text(), "Normal")
            finally:
                w_saved.close()

    def test_custom_preset_persists_across_preset_switches_and_restarts(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from geoair.filtering import SMOOTHING_PRESETS
        from geoair.settings import sanitize_custom_preset
        from geoair.ui import MainWindow

        self.assertEqual(sanitize_custom_preset(["corrupt"]), sanitize_custom_preset(None))

        with TemporaryDirectory() as directory:
            cfg = Path(directory) / "geoair_settings.json"
            w1 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                # 1) Enter custom values: 0.17, 0.24, 1.20, 0.040, 0.00
                w1.pinch_start_spin.setValue(0.17)
                w1.pinch_end_spin.setValue(0.24)
                w1.cutoff.setValue(1.20)
                w1.beta.setValue(0.040)
                w1.z_weight_spin.setValue(0.00)
                self.assertEqual(w1.smooth_preset_select.currentData(), "custom")

                # 2) Switch to another built-in preset ("fast") -> updates active filter, keeps custom_preset
                fast_idx = w1.smooth_preset_select.findData("fast")
                self.assertGreaterEqual(fast_idx, 0)
                w1.smooth_preset_select.setCurrentIndex(fast_idx)
                _, fast_cut, fast_beta = SMOOTHING_PRESETS["fast"]
                self.assertAlmostEqual(w1.cutoff.value(), fast_cut, places=2)
                self.assertAlmostEqual(w1.beta.value(), fast_beta, places=3)
                self.assertAlmostEqual(w1.gesture.filter.min_cutoff, fast_cut, places=2)
                self.assertAlmostEqual(w1.gesture.filter.beta, fast_beta, places=3)

                saved = json.loads(cfg.read_text(encoding="utf-8"))
                cp = saved.get("custom_preset", {})
                self.assertAlmostEqual(cp.get("pinch_start", 0.0), 0.17, places=3)
                self.assertAlmostEqual(cp.get("pinch_end", 0.0), 0.24, places=3)
                self.assertAlmostEqual(cp.get("min_cutoff", 0.0), 1.20, places=3)
                self.assertAlmostEqual(cp.get("beta", 0.0), 0.040, places=4)
                self.assertAlmostEqual(cp.get("z_weight", -1.0), 0.00, places=3)

                # Switch once more in-session to custom, verify restoration
                custom_idx = w1.smooth_preset_select.findData("custom")
                w1.smooth_preset_select.setCurrentIndex(custom_idx)
                self.assertAlmostEqual(w1.pinch_start_spin.value(), 0.17, places=2)
                self.assertAlmostEqual(w1.pinch_end_spin.value(), 0.24, places=2)
                self.assertAlmostEqual(w1.cutoff.value(), 1.20, places=2)
                self.assertAlmostEqual(w1.beta.value(), 0.040, places=3)
                self.assertAlmostEqual(w1.z_weight_spin.value(), 0.00, places=2)

                # Switch back to "balanced" before closing to verify persistence across restart
                bal_idx = w1.smooth_preset_select.findData("balanced")
                w1.smooth_preset_select.setCurrentIndex(bal_idx)
                self.assertEqual(w1.smooth_preset_select.currentData(), "balanced")
            finally:
                w1.close()

            # 3) Restart app on saved JSON ("balanced" active, custom_preset still saved) -> choose Özel Ayar
            w2 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                self.assertEqual(w2.smooth_preset_select.currentData(), "balanced")
                slider_sigs = {"smooth": 0, "pinch": 0}
                w2.smooth_slider.valueChanged.connect(
                    lambda _v: slider_sigs.__setitem__("smooth", slider_sigs["smooth"] + 1)
                )
                w2.pinch_slider.valueChanged.connect(
                    lambda _v: slider_sigs.__setitem__("pinch", slider_sigs["pinch"] + 1)
                )

                custom_idx2 = w2.smooth_preset_select.findData("custom")
                w2.smooth_preset_select.setCurrentIndex(custom_idx2)
                self.assertEqual(w2.smooth_preset_select.currentData(), "custom")
                self.assertAlmostEqual(w2.pinch_start_spin.value(), 0.17, places=2)
                self.assertAlmostEqual(w2.pinch_end_spin.value(), 0.24, places=2)
                self.assertAlmostEqual(w2.cutoff.value(), 1.20, places=2)
                self.assertAlmostEqual(w2.beta.value(), 0.040, places=3)
                self.assertAlmostEqual(w2.z_weight_spin.value(), 0.00, places=2)
                self.assertAlmostEqual(w2.gesture.pinch_start, 0.17, places=2)
                self.assertAlmostEqual(w2.gesture.pinch_end, 0.24, places=2)
                self.assertAlmostEqual(w2.gesture.filter.min_cutoff, 1.20, places=2)
                self.assertAlmostEqual(w2.gesture.filter.beta, 0.040, places=3)
                self.assertAlmostEqual(w2.gesture.z_weight, 0.00, places=2)
                self.assertEqual(w2.pinch_slider.value(), 17)
                self.assertEqual(w2.smooth_slider.value(), 3)
                self.assertEqual(slider_sigs, {"smooth": 0, "pinch": 0})
            finally:
                w2.close()

    def test_clean_first_launch_loads_balanced_preset_and_synced_sliders(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from geoair.ui import MainWindow

        with TemporaryDirectory() as directory:
            missing_cfg = Path(directory) / "geoair_settings.json"
            self.assertFalse(missing_cfg.exists())
            win = MainWindow(auto_scan=False, settings_path=missing_cfg)
            try:
                self.assertEqual(win.smooth_preset_select.currentData(), "balanced")
                self.assertAlmostEqual(win.pinch_start_spin.value(), 0.25, places=2)
                self.assertAlmostEqual(win.pinch_end_spin.value(), 0.31, places=2)
                self.assertAlmostEqual(win.sensitivity.value(), 1.00, places=2)
                self.assertAlmostEqual(win.cutoff.value(), 0.85, places=2)
                self.assertAlmostEqual(win.beta.value(), 0.030, places=3)
                self.assertAlmostEqual(win.active_margin_spin.value(), 0.00, places=2)
                self.assertAlmostEqual(win.z_weight_spin.value(), 0.00, places=2)

                self.assertAlmostEqual(win.gesture.pinch_start, 0.25, places=2)
                self.assertAlmostEqual(win.gesture.pinch_end, 0.31, places=2)
                self.assertAlmostEqual(win.gesture.sensitivity, 1.00, places=2)
                self.assertAlmostEqual(win.gesture.filter.min_cutoff, 0.85, places=2)
                self.assertAlmostEqual(win.gesture.filter.beta, 0.030, places=3)
                self.assertAlmostEqual(win.gesture.active_margin, 0.00, places=2)
                self.assertAlmostEqual(win.gesture.z_weight, 0.00, places=2)

                self.assertEqual(win.smooth_slider.value(), 3)
                self.assertEqual(win.smooth_slider_label.text(), "Dengeli")
                self.assertEqual(win.pinch_slider.value(), 25)
            finally:
                win.close()

            # Existing custom_preset in settings JSON must NOT be clobbered on startup
            existing_cfg = Path(directory) / "existing_settings.json"
            existing_cfg.write_text(
                json.dumps(
                    {
                        "pinch_start": 0.25,
                        "pinch_end": 0.31,
                        "sensitivity": 1.0,
                        "min_cutoff": 0.85,
                        "beta": 0.030,
                        "active_margin": 0.0,
                        "z_weight": 0.0,
                        "custom_preset": {
                            "pinch_start": 0.19,
                            "pinch_end": 0.27,
                            "sensitivity": 1.0,
                            "min_cutoff": 1.15,
                            "beta": 0.038,
                            "active_margin": 0.02,
                            "z_weight": 0.05,
                        },
                    }
                ),
                encoding="utf-8",
            )
            win2 = MainWindow(auto_scan=False, settings_path=existing_cfg)
            try:
                self.assertEqual(win2.smooth_preset_select.currentData(), "balanced")
                self.assertAlmostEqual(win2._custom_preset["pinch_start"], 0.19, places=3)
                self.assertAlmostEqual(win2._custom_preset["min_cutoff"], 1.15, places=3)
                self.assertAlmostEqual(win2._custom_preset["beta"], 0.038, places=4)
            finally:
                win2.close()

    def test_builtin_preset_updates_all_seven_fields_and_preserves_custom_preset(self):
        from geoair.ui import MainWindow

        win = MainWindow(auto_scan=False, settings_path=None)
        try:
            # 1) Configure custom values (including non-default pinch, sensitivity, active_margin, z_weight)
            win.pinch_start_spin.setValue(0.25)
            win.pinch_end_spin.setValue(0.37)
            win.sensitivity.setValue(1.15)
            win.active_margin_spin.setValue(0.04)
            win.z_weight_spin.setValue(0.10)
            self.assertEqual(win.smooth_preset_select.currentData(), "custom")

            # 2) Switch to Dengeli El Yazısı (Önerilen) -> ALL 7 fields reset to exact balanced values
            bal_idx = win.smooth_preset_select.findData("balanced")
            self.assertGreaterEqual(bal_idx, 0)
            win.smooth_preset_select.setCurrentIndex(bal_idx)
            self.assertEqual(win.smooth_preset_select.currentData(), "balanced")
            self.assertAlmostEqual(win.pinch_start_spin.value(), 0.25, places=2)
            self.assertAlmostEqual(win.pinch_end_spin.value(), 0.31, places=2)
            self.assertAlmostEqual(win.sensitivity.value(), 1.00, places=2)
            self.assertAlmostEqual(win.cutoff.value(), 0.85, places=2)
            self.assertAlmostEqual(win.beta.value(), 0.030, places=3)
            self.assertAlmostEqual(win.active_margin_spin.value(), 0.00, places=2)
            self.assertAlmostEqual(win.z_weight_spin.value(), 0.00, places=2)
            self.assertAlmostEqual(win.gesture.pinch_start, 0.25, places=2)
            self.assertAlmostEqual(win.gesture.pinch_end, 0.31, places=2)
            self.assertAlmostEqual(win.gesture.sensitivity, 1.00, places=2)
            self.assertAlmostEqual(win.gesture.filter.min_cutoff, 0.85, places=2)
            self.assertAlmostEqual(win.gesture.filter.beta, 0.030, places=3)
            self.assertAlmostEqual(win.gesture.active_margin, 0.00, places=2)
            self.assertAlmostEqual(win.gesture.z_weight, 0.00, places=2)

            # 3) Switch back to Özel Ayar -> custom 0.25 / 0.37 (+ rest) is restored cleanly
            custom_idx = win.smooth_preset_select.findData("custom")
            win.smooth_preset_select.setCurrentIndex(custom_idx)
            self.assertEqual(win.smooth_preset_select.currentData(), "custom")
            self.assertAlmostEqual(win.pinch_start_spin.value(), 0.25, places=2)
            self.assertAlmostEqual(win.pinch_end_spin.value(), 0.37, places=2)
            self.assertAlmostEqual(win.sensitivity.value(), 1.15, places=2)
            self.assertAlmostEqual(win.active_margin_spin.value(), 0.04, places=2)
            self.assertAlmostEqual(win.z_weight_spin.value(), 0.10, places=2)
            self.assertAlmostEqual(win.gesture.pinch_start, 0.25, places=2)
            self.assertAlmostEqual(win.gesture.pinch_end, 0.37, places=2)
        finally:
            win.close()

    def test_editing_only_pinch_threshold_switches_preset_combobox_to_custom(self):
        from geoair.ui import MainWindow

        win = MainWindow(auto_scan=False, settings_path=None)
        try:
            for preset_key in ("balanced", "fast"):
                idx = win.smooth_preset_select.findData(preset_key)
                self.assertGreaterEqual(idx, 0)
                win.smooth_preset_select.setCurrentIndex(idx)
                self.assertEqual(win.smooth_preset_select.currentData(), preset_key)

                # Changing only pinch_start_spin immediately switches combobox to Özel Ayar ("custom")
                win.pinch_start_spin.setValue(0.33)
                self.app.processEvents()
                self.assertEqual(win.smooth_preset_select.currentData(), "custom")
                self.assertAlmostEqual(win._custom_preset["pinch_start"], 0.33, places=3)
        finally:
            win.close()

    def test_pinch_calibration_guide_card_lifecycle_and_themes(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from time import perf_counter_ns
        from geoair.camera import Camera
        from geoair.observations import HandObservation
        from geoair.ui import MainWindow, UI_THEME_ORDER

        class FakeMailbox:
            def __init__(self):
                self.items = []

            def publish(self, obs):
                self.items.append(obs)

            def drain(self):
                out = tuple(self.items)
                self.items.clear()
                return out, 0

        class FakeFrames:
            def peek(self):
                return None

        class FakePipeline:
            def __init__(self, camera, *_):
                self.camera = camera
                self.alive = True
                self.frames = FakeFrames()
                self.output = FakeMailbox()

            def start(self):
                self.alive = True

            def status(self):
                return None, None

            def shutdown(self):
                self.alive = False

            def join(self, _):
                return True

        def make_cal_obs(t_ns: int, ratio: float, detected: bool = True) -> HandObservation:
            if not detected:
                return HandObservation(t_ns, BOARD_SIZE, ())
            w, h = BOARD_SIZE
            pts = [(0.5, 0.5)] * 21
            pts[0] = (0.5, 0.70)
            pts[9] = (0.5, 0.50)  # palm = 0.20
            pts[10], pts[11], pts[12] = (0.52, 0.36), (0.52, 0.30), (0.52, 0.24)  # middle open -> not fist
            pts[14], pts[16] = (0.56, 0.38), (0.56, 0.28)
            pts[18], pts[20] = (0.60, 0.40), (0.60, 0.32)
            pts[5], pts[6], pts[7], pts[8] = (0.46, 0.45), (0.45, 0.36), (0.45, 0.30), (0.45, 0.26)
            pts[4] = (0.45 + ratio * 0.20 * h / w, 0.26)
            return HandObservation(t_ns, BOARD_SIZE, tuple(pts), handedness="right")

        with TemporaryDirectory() as directory:
            model_file = Path(directory) / "hand_landmarker.task"
            model_file.write_bytes(b"mock")
            window = MainWindow(
                pipeline_factory=FakePipeline,
                auto_scan=False,
                settings_path=None,
                model_path=model_file,
            )
            try:
                window.resize(1280, 760)
                window.show()
                window.camera_select.addItem("Test Cam", Camera(0, "DSHOW"))
                window._start_camera()
                window.settings_toggle.setChecked(True)
                self.app.processEvents()

                init_cutoff = window.cutoff.value()
                init_beta = window.beta.value()
                init_smooth = window.smooth_slider.value()

                # 1) Stage 1 (Intro): clicking "Elimi Tanı" closes settings drawer and opens preparation instructions
                # without starting PinchCalibrator yet, with cyclic hand animation active
                window._start_pinch_calibration()
                self.app.processEvents()
                self.assertFalse(window.settings_drawer.isVisible())
                self.assertTrue(window.calibration_card.isVisible())
                self.assertIsNone(window._calibrator)
                self.assertFalse(window._calibration_countdown_timer.isActive())
                self.assertEqual(window.calibration_title.text(), "El kalibrasyonu")
                self.assertTrue(window.calibration_intro_strip.isVisible())
                self.assertTrue(window.calibration_start_btn.isVisible())
                self.assertEqual(window.calibration_start_btn.text(), "El Kalibrasyonunu Başlat")
                self.assertFalse(window.calibration_progress_row.isVisible())
                self.assertTrue(window.calibration_hand_preview.isVisible())
                self.assertEqual(window.calibration_hand_preview._mode, "cycle")
                self.assertTrue(window.calibration_hand_preview.is_animating())
                intro_h = window.calibration_card.height()
                self.assertLess(intro_h, 390)

                # Theme check across all 3 themes while intro & vector hand animation are visible
                for theme_name in UI_THEME_ORDER:
                    window._set_ui_theme(theme_name)
                    self.app.processEvents()
                    self.assertTrue(window.calibration_card.isVisible())
                    for tip_lbl in window._calibration_intro_icons.values():
                        self.assertFalse(tip_lbl.pixmap().isNull())
                    card_pm = window.calibration_card.grab()
                    anim_pm = window.calibration_hand_preview.grab()
                    self.assertFalse(card_pm.isNull())
                    self.assertFalse(anim_pm.isNull())
                    self.assertGreater(anim_pm.width(), 0)
                    self.assertGreater(anim_pm.height(), 0)

                # 2) Stage 2 (5-second countdown): clicking "El Kalibrasyonunu Başlat" starts 5..1 countdown
                # and MUST NOT create/feed PinchCalibrator before countdown hits 0; height shrinks cleanly
                window.calibration_start_btn.click()
                self.app.processEvents()
                self.assertIsNone(window._calibrator)
                self.assertTrue(window._calibration_countdown_timer.isActive())
                self.assertEqual(window._calibration_countdown_sec, 5)
                self.assertEqual(window.calibration_countdown_lbl.text(), "5")
                self.assertIn("Hazırlan — 5", window.calibration_title.text())
                self.assertIn("kameranın ortasında açık tut", window.calibration_subtitle.text())
                self.assertFalse(window.calibration_start_btn.isVisible())
                self.assertEqual(window.calibration_hand_preview._mode, "open")
                self.assertTrue(window.calibration_hand_preview.is_animating())
                self.assertLess(window.calibration_card.height(), intro_h)

                base_ns = perf_counter_ns() + 100_000_000
                # Feed frames during countdown -> calibrator stays None, no accidental board strokes
                for step_sec in (4, 3, 2, 1):
                    window.session.output.publish(make_cal_obs(base_ns + (5 - step_sec) * 33_000_000, 0.18))
                    window._tick()
                    self.assertIsNone(window._calibrator)
                    self.assertEqual(len(window.drawing.strokes), 0)
                    window._on_calibration_countdown_tick()
                    self.app.processEvents()
                    self.assertEqual(window._calibration_countdown_sec, step_sec)
                    self.assertEqual(window.calibration_countdown_lbl.text(), str(step_sec))
                    self.assertIn(f"Hazırlan — {step_sec}", window.calibration_title.text())

                # Final countdown tick starts PinchCalibrator in Stage 3 ("open")
                window._on_calibration_countdown_tick()
                self.app.processEvents()
                self.assertFalse(window._calibration_countdown_timer.isActive())
                self.assertIsNotNone(window._calibrator)
                self.assertEqual(window._calibrator.stage, "open")
                self.assertEqual(window.calibration_title.text(), "Elini açık tut")
                self.assertEqual(window.calibration_progress.value(), 0)
                self.assertEqual(window.calibration_hint.text(), "Elini kameraya göster")
                self.assertEqual(window.calibration_hand_preview._mode, "open")
                self.assertTrue(window.calibration_hand_preview.is_animating())

                # Theme check while live calibration preview is visible
                for theme_name in UI_THEME_ORDER:
                    window._set_ui_theme(theme_name)
                    self.app.processEvents()
                    self.assertFalse(window.calibration_hand_preview.grab().isNull())

                # 3) Stage 3 (Live open -> pinch -> done): missing hand warns, open advances to pinch
                window.session.output.publish(make_cal_obs(base_ns + 500_000_000, 0.65, detected=False))
                window._tick()
                self.assertEqual(window.calibration_hint.text(), "Elini kameraya göster")

                for idx in range(27):
                    window.session.output.publish(make_cal_obs(base_ns + (20 + idx) * 33_000_000, 0.65))
                    window._tick()
                    if idx == 14:
                        self.assertGreater(window.calibration_progress.value(), 0)
                        self.assertIn("Sabit tut", window.calibration_hint.text())

                self.assertIsNotNone(window._calibrator)
                self.assertEqual(window._calibrator.stage, "pinch")
                self.assertIn("Parmaklarını birleştir", window.calibration_title.text())
                self.assertIn("Şimdi parmaklarını birleştir", window.calibration_subtitle.text())
                self.assertEqual(window.calibration_progress.value(), 0)
                self.assertEqual(window.calibration_hand_preview._mode, "pinch")
                self.assertTrue(window.calibration_hand_preview.is_animating())

                # After the 3s transition pause, while hand is still open/unpinched, card shows waiting hint
                pinch_ready_ns = base_ns + (47 * 33_000_000) + 3_150_000_000
                window.session.output.publish(make_cal_obs(pinch_ready_ns, 0.65))
                window._tick()
                self.assertEqual(window.calibration_progress.value(), 0)
                self.assertEqual(window.calibration_hint.text(), "Parmaklarını birleştirip sabit tut...")

                # Pinch samples (3 stability + 24 collected) complete calibration, stop loop timer & update thresholds
                for idx in range(27):
                    window.session.output.publish(make_cal_obs(pinch_ready_ns + (idx + 1) * 33_000_000, 0.18))
                    window._tick()

                self.assertIsNone(window._calibrator)
                self.assertTrue(window.calibration_card.isVisible())
                self.assertIn("Kalibrasyon tamamlandı", window.calibration_title.text())
                self.assertEqual(window.calibration_progress.value(), 100)
                self.assertTrue(window._calibration_done_timer.isActive())
                self.assertEqual(window.calibration_hand_preview._mode, "done")
                self.assertFalse(window.calibration_hand_preview.is_animating())
                self.assertFalse(window.calibration_card.grab().isNull())
                self.assertAlmostEqual(window.cutoff.value(), init_cutoff, places=2)
                self.assertAlmostEqual(window.beta.value(), init_beta, places=3)
                self.assertEqual(window.smooth_slider.value(), init_smooth)

                saved_start = window.pinch_start_spin.value()
                saved_end = window.pinch_end_spin.value()
                self.assertEqual(window.pinch_slider.value(), int(round(saved_start * window.sensitivity.value() * 100)))

                # Timer callback closes the completed card cleanly
                window._hide_calibration_card()
                self.assertFalse(window.calibration_card.isVisible())
                self.assertFalse(window.calibration_hand_preview.is_animating())

                # 4) Cancel during countdown stops countdown + animation timers, hides card & preserves thresholds
                window._start_pinch_calibration()
                self.app.processEvents()
                window.calibration_start_btn.click()
                self.app.processEvents()
                self.assertTrue(window._calibration_countdown_timer.isActive())
                self.assertTrue(window.calibration_hand_preview.is_animating())
                window.calibration_cancel_btn.click()
                self.app.processEvents()
                self.assertFalse(window._calibration_countdown_timer.isActive())
                self.assertFalse(window.calibration_hand_preview.is_animating())
                self.assertIsNone(window._calibrator)
                self.assertFalse(window.calibration_card.isVisible())
                self.assertAlmostEqual(window.pinch_start_spin.value(), saved_start, places=2)
                self.assertAlmostEqual(window.pinch_end_spin.value(), saved_end, places=2)

                # 5) Close button (×) during intro also cancels cleanly, stops animation & restores calibrate button text
                window._start_pinch_calibration()
                self.app.processEvents()
                self.assertTrue(window.calibration_card.isVisible())
                self.assertTrue(window.calibration_hand_preview.is_animating())
                window.calibration_close_btn.click()
                self.app.processEvents()
                self.assertFalse(window.calibration_card.isVisible())
                self.assertFalse(window.calibration_hand_preview.is_animating())
                self.assertEqual(window.calibrate_btn.text(), "Elimi Tanı (Otomatik Ayar)")
            finally:
                window.close()

    def test_gesture_mode_visual_cards_and_hidpi_temalar_icon(self):
        from PySide6.QtCore import QSize
        from geoair.ui import MainWindow, UI_THEME_ORDER

        window = MainWindow(auto_scan=False, settings_path=None)
        window.resize(1280, 760)
        window.show()
        self.app.processEvents()
        try:
            # HiDPI Temalar button icon (3x physical 48x48 -> 16x16 logical) across all 3 themes
            self.assertEqual(window.ui_theme_toggle.iconSize(), QSize(16, 16))
            for tk in UI_THEME_ORDER:
                window._set_ui_theme(tk)
                self.app.processEvents()
                pm = window.ui_theme_toggle.icon().pixmap(QSize(16, 16), 3.0)
                self.assertFalse(pm.isNull())
                self.assertGreaterEqual(pm.devicePixelRatio(), 2.0)
                self.assertEqual(window.ui_theme_toggle.text(), "Temalar")
                self.assertGreaterEqual(window.btn_mode_pinch.hand_icon_lbl.pixmap().devicePixelRatio(), 2.0)
                self.assertGreaterEqual(window.btn_mode_index.hand_icon_lbl.pixmap().devicePixelRatio(), 2.0)

            # Open settings drawer -> "Nasıl Yazılsın?" visual cards & YAZ | DUR guide strip
            window.settings_toggle.setChecked(True)
            self.app.processEvents()
            self.assertTrue(window.btn_mode_pinch.isCheckable())
            self.assertTrue(window.btn_mode_index.isCheckable())
            self.assertTrue(window.btn_mode_pinch.isChecked())
            self.assertFalse(window.btn_mode_index.isChecked())
            self.assertEqual(window.btn_mode_pinch.title_lbl.text(), "Çimdik")
            self.assertEqual(window.btn_mode_pinch.badge_lbl.text(), "Önerilen")
            self.assertEqual(window.btn_mode_index.title_lbl.text(), "Tek Parmak")
            self.assertIn("YAZ:", window.mode_write_label.text())
            self.assertIn("DUR:", window.mode_stop_label.text())
            self.assertIn("Başparmak + işaret", window.mode_write_label.text())

            # Click Tek Parmak visual card -> switches engine, combobox, checked state & YAZ | DUR strip
            window.btn_mode_index.click()
            self.app.processEvents()
            self.assertEqual(window.gesture.mode, "index")
            self.assertEqual(window.gesture_mode_select.currentData(), "index")
            self.assertFalse(window.btn_mode_pinch.isChecked())
            self.assertTrue(window.btn_mode_index.isChecked())
            self.assertIn("Yalnızca işaret parmağı", window.mode_write_label.text())
            self.assertIn("Diğer parmakları aç", window.mode_stop_label.text())

            # Click Çimdik visual card -> restores pinch mode cleanly
            window.btn_mode_pinch.click()
            self.app.processEvents()
            self.assertEqual(window.gesture.mode, "pinch")
            self.assertTrue(window.btn_mode_pinch.isChecked())
            self.assertFalse(window.btn_mode_index.isChecked())
            self.assertIn("Başparmak + işaret", window.mode_write_label.text())
            self.assertIn("Parmakları birbirinden ayır", window.mode_stop_label.text())
        finally:
            window.close()

    def test_drawing_active_matches_real_stroke_and_point_recovers_missing_begin(self):
        from time import perf_counter_ns
        from geoair.camera import Camera
        from geoair.observations import HandObservation
        from geoair.ui import MainWindow

        class FakeMailbox:
            def __init__(self):
                self.items = []

            def publish(self, obs):
                self.items.append(obs)

            def drain(self):
                out = tuple(self.items)
                self.items.clear()
                return out, 0

        class FakeFrames:
            def peek(self):
                return None

        class FakePipeline:
            def __init__(self, camera, *_):
                self.camera = camera
                self.alive = True
                self.frames = FakeFrames()
                self.output = FakeMailbox()

            def start(self):
                self.alive = True

            def status(self):
                return None, None

            def shutdown(self):
                self.alive = False

            def join(self, _):
                return True

        def make_pinch(t_ns: int, ratio: float, x: float = 0.45, y: float = 0.45) -> HandObservation:
            w, h = BOARD_SIZE
            pts = [(x, y)] * 21
            pts[0] = (x, y + 0.30)
            pts[9] = (x, y + 0.10)
            pts[4] = (x + ratio * 0.20 * h / w, y)
            return HandObservation(t_ns, BOARD_SIZE, tuple(pts))

        window = MainWindow(pipeline_factory=FakePipeline, auto_scan=False, settings_path=None)
        window.resize(1280, 760)
        window.show()
        window._dismiss_onboarding_card()
        self.app.processEvents()
        try:
            window.camera_select.addItem("Test", Camera(0, "DSHOW"))
            window._start_camera()
            base_ns = perf_counter_ns() + 100_000_000

            # Start a normal pinch stroke so gesture.active == True
            window.session.output.publish(make_pinch(base_ns, 0.70, x=0.45, y=0.45))
            window.session.output.publish(make_pinch(base_ns + 20_000_000, 0.18, x=0.45, y=0.45))
            window.session.output.publish(make_pinch(base_ns + 55_000_000, 0.18, x=0.46, y=0.45))
            window._tick()
            self.assertTrue(window.gesture.active)
            self.assertTrue(window.drawing.has_active)
            self.assertTrue(window.board.drawing_active)

            # Simulate lost/finished drawing.active while gesture.active is still True and pointer is in toolbar
            window.drawing.finish()
            self.assertFalse(window.drawing.has_active)
            window._toolbar_captured = True
            window.session.output.publish(make_pinch(base_ns + 85_000_000, 0.18, x=0.47, y=0.45))
            window._tick()
            self.assertTrue(window.gesture.active)
            self.assertFalse(window.drawing.has_active)
            # board.drawing_active MUST stay False (never lie "Yazıyor" when no stroke is active)
            self.assertFalse(window.board.drawing_active)

            # Once outside floating UI (_toolbar_captured=False), next point auto-recovers with PenEvent("begin")
            window._toolbar_captured = False
            window.session.output.publish(make_pinch(base_ns + 115_000_000, 0.18, x=0.48, y=0.45))
            window._tick()
            self.assertTrue(window.drawing.has_active)
            self.assertTrue(window.board.drawing_active)
            self.assertIsNotNone(window.drawing.active)
        finally:
            window.close()

    def test_aero_glass_persistence_toggle_and_three_theme_rendering(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from geoair.settings import DEFAULT_AERO_GLASS, sanitize_aero_glass
        from geoair.ui import MainWindow, UI_THEME_ORDER

        self.assertTrue(DEFAULT_AERO_GLASS)
        self.assertTrue(sanitize_aero_glass(None))
        self.assertTrue(sanitize_aero_glass("invalid"))
        self.assertFalse(sanitize_aero_glass(False))
        self.assertTrue(sanitize_aero_glass(True))

        with TemporaryDirectory() as td:
            cfg = Path(td) / "geoair_settings.json"
            window = MainWindow(auto_scan=False, default_layout="ders", settings_path=cfg)
            window.resize(1280, 760)
            window.show()
            self.app.processEvents()
            try:
                self.assertTrue(window.aero_glass)
                self.assertTrue(window.board.aero_glass)
                window.ui_theme_toggle.click()
                self.app.processEvents()
                pop = window._appearance_popover
                self.assertTrue(pop.isVisible())
                self.assertEqual(pop.aero_glass_check.text(), "Cam Görünümü (Aero)")
                self.assertEqual(pop.aero_glass_sub.text(), "Yarı saydam buzlu cam paneller")
                self.assertTrue(pop.aero_glass_check.isChecked())

                # Verify frosted 1/8 backdrop & rendering across all 3 themes with Aero ON and OFF
                window.settings_toggle.setChecked(True)
                self.app.processEvents()
                for aero_state in (True, False):
                    pop.aero_glass_check.setChecked(aero_state)
                    self.app.processEvents()
                    self.assertEqual(window.aero_glass, aero_state)
                    self.assertEqual(window.board.aero_glass, aero_state)
                    for tk in UI_THEME_ORDER:
                        window._set_ui_theme(tk)
                        self.app.processEvents()
                        frosted = window.board.get_frosted_backdrop()
                        if aero_state:
                            self.assertIsNotNone(frosted)
                            self.assertFalse(frosted.isNull())
                            self.assertLessEqual(frosted.width(), max(32, window.board.width() // 4))
                        else:
                            self.assertIsNone(frosted)
                        for widget in (
                            window.board,
                            window.top_tools_bar,
                            window.ders_bar,
                            window.onboarding_card,
                            window.settings_drawer,
                            pop,
                        ):
                            pm = widget.grab()
                            self.assertFalse(pm.isNull())

                # Toggle Aero OFF via popover checkbox and confirm persistence
                pop.aero_glass_check.setChecked(False)
                self.app.processEvents()
                self.assertFalse(window.aero_glass)
                self.assertFalse(window.board.aero_glass)
                pop.hide()
            finally:
                window.close()

            saved = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertFalse(saved.get("aero_glass"))

            win2 = MainWindow(auto_scan=False, default_layout="ders", settings_path=cfg)
            try:
                self.assertFalse(win2.aero_glass)
                self.assertFalse(win2.board.aero_glass)
                self.assertFalse(win2._appearance_popover.aero_glass_check.isChecked())
            finally:
                win2.close()


class UiConfigAndQssTests(unittest.TestCase):
    def test_default_settings_use_procreate_dark_and_first_launch_prompt(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from geoair.ui import DEFAULT_UI_THEME, MainWindow

        self.assertEqual(DEFAULT_UI_THEME, "goodnotes_light")
        with TemporaryDirectory() as directory:
            cfg_path = Path(directory) / "geoair_settings.json"
            win = MainWindow(auto_scan=False, settings_path=cfg_path)
            try:
                self.assertEqual(win.ui_theme, "goodnotes_light")
                self.assertFalse(win._theme_chosen)
                self.assertEqual(win.gesture.active_margin, 0.0)
                self.assertEqual(win.input_mode, "hybrid")
            finally:
                win.close()

            cfg_path.write_text(json.dumps({"palm_eraser": True}), encoding="utf-8")
            win2 = MainWindow(auto_scan=False, settings_path=cfg_path)
            try:
                self.assertTrue(win2.gesture.palm_eraser)
            finally:
                win2.close()

    def test_build_qss_renders_all_three_themes_without_format_errors(self):
        import ast
        from pathlib import Path
        ui_src = (Path(__file__).resolve().parents[1] / "src/geoair/ui.py").read_text(encoding="utf-8")
        tree = ast.parse(ui_src)
        build_qss = None
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == "_build_qss":
                ns = {}
                exec(compile(ast.Module(body=[node], type_ignores=[]), "<_build_qss>", "exec"), ns)
                build_qss = ns["_build_qss"]
                break
        self.assertIsNotNone(build_qss)
        q_light = build_qss(True)
        q_apple = build_qss("apple_dark")
        q_notion = build_qss("notion_dark")
        q_goodnotes = build_qss("goodnotes_light")
        q_legacy_dark = build_qss(False)
        self.assertIn("QFrame#DockPopover {", q_light)
        self.assertIn("#F3F2EE", q_goodnotes)
        self.assertIn("#141416", q_apple)
        self.assertIn("#141416", q_legacy_dark)
        self.assertIn("#191919", q_notion)
        self.assertIn("QPushButton#DockRestoreBtn {", q_apple)
        self.assertIn("QDialog#ThemePickerDialog {", q_apple)
        self.assertIn("QPushButton#ThemeSettingBtn {", q_apple)
        for q_theme in (q_goodnotes, q_apple, q_notion):
            self.assertIn("QFrame#OnboardingCard {", q_theme)
            self.assertIn("QFrame#OnboardingStrip {", q_theme)
            self.assertIn("QFrame#OnboardingTipsBox {", q_theme)
            self.assertIn("QPushButton#OnboardingTipsToggle {", q_theme)
            self.assertIn("QFrame#CalibrationCard {", q_theme)
            self.assertIn("QLabel#CalibrationCountdown {", q_theme)
            self.assertIn("QProgressBar#CalibrationProgress {", q_theme)
        # Notion Dark primary action buttons must use dark text (#191919) on light accent (#D4D3CE)
        self.assertIn("color: #191919;", q_notion)

    def test_shape_presets_commit_correct_shape_kinds(self):
        from pathlib import Path
        from geoair.drawing import StrokeEngine
        from geoair.gestures import PenEvent
        from geoair.toolbar import SHAPE_PRESETS

        ui_text = (Path(__file__).resolve().parents[1] / "src" / "geoair" / "ui.py").read_text(encoding="utf-8")
        self.assertNotIn("drawing.shape_kind", ui_text)

        drawing = StrokeEngine()
        drawing.tool = "shape"
        for idx, (kind, _label) in enumerate(SHAPE_PRESETS):
            drawing.shape = kind
            t0 = (idx + 1) * 1_000_000
            drawing.handle(PenEvent("begin", t0, (100.0, 100.0), None), 0.28)
            drawing.handle(PenEvent("point", t0 + 10_000, (240.0, 220.0), None), 0.28)
            drawing.handle(PenEvent("end", t0 + 20_000, (240.0, 220.0), None), 0.28)
            self.assertIsNotNone(drawing.strokes[-1].shape)
            self.assertEqual(drawing.strokes[-1].shape, kind)

    def test_area_and_stroke_eraser_modes_with_undo(self):
        from geoair.drawing import StrokeEngine
        from geoair.gestures import PenEvent

        eng = StrokeEngine()
        eng.tool = "pen"
        # Draw a long horizontal stroke from x=50 to x=350
        eng.handle(PenEvent("begin", 1_000, (50.0, 200.0), None), 0.28)
        for i in range(1, 31):
            eng.handle(PenEvent("point", 1_000 + i * 100, (50.0 + i * 10.0, 200.0), None), 0.28)
        eng.handle(PenEvent("end", 5_000, (350.0, 200.0), None), 0.28)
        self.assertEqual(len(eng.strokes), 1)

        # Area eraser through the middle (x=200) should split into 2 surviving fragments
        eng.tool = "eraser"
        eng.eraser_mode = "area"
        eng.eraser_radius = 20
        eng.handle(PenEvent("begin", 6_000, (200.0, 190.0), None), 0.28)
        eng.handle(PenEvent("point", 6_500, (200.0, 210.0), None), 0.28)
        eng.handle(PenEvent("end", 7_000, (200.0, 210.0), None), 0.28)
        self.assertEqual(len(eng.strokes), 2)

        # Undo should restore the single original stroke cleanly
        self.assertTrue(eng.undo())
        self.assertEqual(len(eng.strokes), 1)

        # Stroke eraser through the middle should remove the entire stroke
        eng.eraser_mode = "stroke"
        eng.handle(PenEvent("begin", 8_000, (200.0, 190.0), None), 0.28)
        eng.handle(PenEvent("point", 8_500, (200.0, 210.0), None), 0.28)
        eng.handle(PenEvent("end", 9_000, (200.0, 210.0), None), 0.28)
        self.assertEqual(len(eng.strokes), 0)

    def test_mainwindow_init_never_reads_uninitialized_attributes(self):
        import ast
        from pathlib import Path

        ui_src = (Path(__file__).resolve().parents[1] / "src/geoair/ui.py").read_text(encoding="utf-8")
        tree = ast.parse(ui_src)
        mw = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
        methods = {n.name: n for n in mw.body if isinstance(n, ast.FunctionDef)}
        init_fn = methods["__init__"]

        assigned = {}
        for node in ast.walk(init_fn):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                        assigned.setdefault(t.attr, node.lineno)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Attribute) and isinstance(node.target.value, ast.Name) and node.target.value.id == "self":
                assigned.setdefault(node.target.attr, node.lineno)

        def direct_calls(node):
            if isinstance(node, ast.Lambda):
                return
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "self":
                if node.func.attr in methods:
                    yield (node.lineno, node.func.attr)
            for child in ast.iter_child_nodes(node):
                yield from direct_calls(child)

        def attrs_read(fn):
            reads = []
            def walk(n):
                if isinstance(n, ast.Lambda):
                    return
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "self" and isinstance(n.ctx, ast.Load):
                    if n.attr not in methods:
                        reads.append((n.lineno, n.attr))
                for c in ast.iter_child_nodes(n):
                    walk(c)
            walk(fn)
            return reads

        violations = []
        for call_line, mname in direct_calls(init_fn):
            for rline, attr in attrs_read(methods[mname]):
                if attr in assigned and assigned[attr] > call_line:
                    violations.append(f"self.{mname}()@L{call_line} reads self.{attr}@L{rline} (assigned@L{assigned[attr]})")
        self.assertEqual(violations, [], f"Early attribute reads in MainWindow.__init__: {violations}")

    def test_belge_unit_circle_angles_and_page_drawer_fixes(self):
        import ast
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        ui_text = (root / "src/geoair/ui.py").read_text(encoding="utf-8")
        pages_text = (root / "src/geoair/pages.py").read_text(encoding="utf-8")
        raster_tree = ast.parse((root / "src/geoair/raster.py").read_text(encoding="utf-8"))
        draw_guides_fn = next(n for n in raster_tree.body if isinstance(n, ast.FunctionDef) and n.name == "draw_guides")
        dg_args = [a.arg for a in draw_guides_fn.args.args]

        self.assertIn('_make_top_tool("Belge"', ui_text)
        self.assertIn("ScrollBarAlwaysOff", ui_text)
        self.assertIn("ElideRight", ui_text)
        self.assertIn("self.btn_export_pdf.hide()", ui_text)
        self.assertIn("self._pop_uc_angles_check", ui_text)
        self.assertIn("pen=pen_for(", pages_text)
        self.assertIn("show_unit_circle_angles", dg_args)

    def test_serbest_mode_includes_text_tool_and_hides_page_drawer(self):
        from pathlib import Path
        ui_text = (Path(__file__).resolve().parents[1] / "src/geoair/ui.py").read_text(encoding="utf-8")
        self.assertIn('("pen", "eraser", "shape", "text", "select", "laser")', ui_text)
        self.assertIn('if hasattr(self, "ders_rainbow_btn"):', ui_text)

    def test_hidpi_antialiasing_and_notion_karanlik_label(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        ui_text = (root / "src/geoair/ui.py").read_text(encoding="utf-8")
        icons_text = (root / "src/geoair/icons.py").read_text(encoding="utf-8")
        pages_text = (root / "src/geoair/pages.py").read_text(encoding="utf-8")
        self.assertIn('"notion_dark": "Notion Karanlık"', ui_text)
        self.assertIn('DEFAULT_UI_THEME: str = "goodnotes_light"', ui_text)
        self.assertIn("class ColorSwatchButton", ui_text)
        self.assertIn("PassThrough", ui_text)
        self.assertIn("PreferAntialias", ui_text)
        self.assertIn("setDevicePixelRatio(dpr)", icons_text)
        self.assertIn("setDevicePixelRatio(dpr)", pages_text)

    def test_settings_drawer_auto_closes_when_board_drawing_begins(self):
        from PySide6.QtWidgets import QApplication
        from geoair.gestures import PenEvent
        from geoair.ui import MainWindow

        app = QApplication.instance() or QApplication([])
        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            app.processEvents()

            # 1) Air drawing begin closes visible settings_drawer
            window.settings_toggle.setChecked(True)
            app.processEvents()
            self.assertTrue(window.settings_drawer.isVisible())
            window._handle_drawing_event(PenEvent("begin", 1_000_000, (420.0, 320.0), 0.20))
            app.processEvents()
            self.assertFalse(window.settings_drawer.isVisible())
            self.assertFalse(window.settings_toggle.isChecked())
            window._handle_drawing_event(PenEvent("end", 2_000_000))

            # 2) Palm eraser begin also closes visible settings_drawer
            window.settings_toggle.setChecked(True)
            app.processEvents()
            self.assertTrue(window.settings_drawer.isVisible())
            window._handle_drawing_event(PenEvent("begin", 3_000_000, (420.0, 320.0), None, eraser=True))
            app.processEvents()
            self.assertFalse(window.settings_drawer.isVisible())
            self.assertFalse(window.settings_toggle.isChecked())
            window._handle_drawing_event(PenEvent("end", 4_000_000, eraser=True))

            # 3) Mouse pointer begin on board closes visible settings_drawer
            window.settings_toggle.setChecked(True)
            app.processEvents()
            self.assertTrue(window.settings_drawer.isVisible())
            window._handle_pointer_event("begin", (420.0, 320.0), False, 5_000_000)
            app.processEvents()
            self.assertFalse(window.settings_drawer.isVisible())
            self.assertFalse(window.settings_toggle.isChecked())
        finally:
            window.close()

    def test_page_drawer_uses_aero_glass_frame_and_is_registered_in_glass_panels(self):
        from PySide6.QtWidgets import QApplication
        from geoair.ui import MainWindow, _AeroGlassFrame

        app = QApplication.instance() or QApplication([])
        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            self.assertIsInstance(window.page_drawer, _AeroGlassFrame)
            self.assertIn(window.page_drawer, window._glass_panels)
            self.assertEqual(window.page_drawer.objectName(), "PageDrawer")
            for theme_name in ("goodnotes_light", "apple_dark", "notion_dark"):
                window._set_ui_theme(theme_name)
                window._set_aero_glass(True)
                window.page_drawer.show()
                app.processEvents()
                window.page_drawer.repaint()
                window._set_aero_glass(False)
                window.page_drawer.repaint()
        finally:
            window.close()
