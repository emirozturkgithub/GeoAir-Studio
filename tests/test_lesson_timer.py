from importlib.util import find_spec
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class LessonTimerPopoverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_quick_presets_custom_duration_countdown_expiry_and_reset(self):
        from geoair.ui import MainWindow, UI_THEME_ORDER

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()

            # Initial stopwatch mode (∞)
            self.assertEqual(window._lesson_target_sec, 0)
            self.assertEqual(window.lesson_timer_mode_btn.text(), "∞")
            self.assertEqual(window._format_timer_mmss(3900), "1:05:00")

            # Click mode button -> opens lesson_timer_pop
            window.lesson_timer_mode_btn.click()
            self.app.processEvents()
            self.assertTrue(window.lesson_timer_pop.isVisible())

            # Renders cleanly across all 3 themes
            for theme_id in UI_THEME_ORDER:
                window._set_ui_theme(theme_id)
                self.app.processEvents()
                self.assertFalse(window.lesson_timer_pop.grab().isNull())

            # Quick preset selection (5 dk = 300s) applies immediately and closes popover
            window._lesson_timer_preset_buttons[300].click()
            self.app.processEvents()
            self.assertFalse(window.lesson_timer_pop.isVisible())
            self.assertEqual(window._lesson_target_sec, 300)
            self.assertEqual(window._lesson_sec, 300)
            self.assertEqual(window.lesson_timer_mode_btn.text(), "5 dk")
            self.assertIn("05:00", window.lesson_timer_btn.text())

            # Custom duration (2 min 30 sec = 150s)
            window.lesson_timer_mode_btn.click()
            self.app.processEvents()
            self.assertTrue(window.lesson_timer_pop.isVisible())
            window.lesson_custom_min_spin.setValue(2)
            window.lesson_custom_sec_spin.setValue(30)
            window.lesson_custom_apply_btn.click()
            self.app.processEvents()
            self.assertFalse(window.lesson_timer_pop.isVisible())
            self.assertEqual(window._lesson_target_sec, 150)
            self.assertEqual(window._lesson_sec, 150)
            self.assertEqual(window.lesson_timer_mode_btn.text(), "02:30")
            self.assertIn("02:30", window.lesson_timer_btn.text())

            # Start countdown and tick down to expiry (0)
            window._toggle_lesson_timer()
            self.assertTrue(window._lesson_running)
            window._lesson_sec = 2
            window._lesson_timer_tick()
            self.assertEqual(window._lesson_sec, 1)
            self.assertTrue(window._lesson_running)
            window._lesson_timer_tick()
            self.assertEqual(window._lesson_sec, 0)
            self.assertFalse(window._lesson_running)
            self.assertTrue(window._lesson_expired)
            self.assertIn("#dc2626", window.lesson_timer_btn.styleSheet())

            # Reset restores target duration and clears expired state
            window._reset_lesson_timer()
            self.assertEqual(window._lesson_sec, 150)
            self.assertFalse(window._lesson_running)
            self.assertFalse(window._lesson_expired)
            self.assertIn("02:30", window.lesson_timer_btn.text())

            # Custom 0:00 switches back to ∞ stopwatch
            window.lesson_timer_mode_btn.click()
            self.app.processEvents()
            window.lesson_custom_min_spin.setValue(0)
            window.lesson_custom_sec_spin.setValue(0)
            window.lesson_custom_apply_btn.click()
            self.app.processEvents()
            self.assertEqual(window._lesson_target_sec, 0)
            self.assertEqual(window.lesson_timer_mode_btn.text(), "∞")
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
