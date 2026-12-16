from importlib.util import find_spec
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class OnboardingCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_onboarding_card_visible_with_hybrid_default_and_closes_on_x_or_basla(self):
        from geoair.ui import MainWindow

        for btn_attr in ("onboarding_close_btn", "onboarding_start_btn"):
            with self.subTest(button=btn_attr):
                win = MainWindow(auto_scan=False, settings_path=None)
                try:
                    win.resize(1280, 760)
                    win.show()
                    self.app.processEvents()

                    self.assertIs(win.start_overlay, win.onboarding_card)
                    self.assertEqual(win.input_mode, "hybrid")
                    self.assertTrue(win.onboarding_card.isVisible())
                    self.assertLessEqual(win.onboarding_card.width(), 520)

                    getattr(win, btn_attr).click()
                    self.app.processEvents()
                    self.assertFalse(win.onboarding_card.isVisible())
                    self.assertFalse(win.board.show_onboarding_hint)
                    self.assertEqual(win.input_mode, "hybrid")
                finally:
                    win.close()

    def test_unified_card_camera_scan_states_and_start_camera_on_click(self):
        from geoair.camera import Camera
        from geoair.ui import MainWindow

        class FakePipeline:
            def __init__(self, camera, *_):
                self.camera = camera
                self.alive = False

            def start(self):
                self.alive = True

            def status(self):
                return None, None

            def shutdown(self):
                self.alive = False

            def join(self, _):
                return True

        from threading import Event

        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.touch()
            scan_started = Event()
            release_scan = Event()

            def controlled_lookup(_cancel):
                scan_started.set()
                release_scan.wait(2.0)
                return []

            win = MainWindow(
                camera_lookup=controlled_lookup,
                pipeline_factory=FakePipeline,
                model_path=model,
                auto_scan=True,
                settings_path=None,
            )
            try:
                win.resize(1280, 760)
                win.show()
                self.app.processEvents()
                # Scanning state: single unified card visible, disabled button + scanning subtitle
                self.assertIs(win.start_overlay, win.onboarding_card)
                self.assertTrue(win.onboarding_card.isVisible())
                self.assertEqual(win.onboarding_start_btn.text(), "Kamera aranıyor...")
                self.assertEqual(
                    win.onboarding_subtitle.text(),
                    "Kameran aranıyor, istersen hemen fareyle başlayabilirsin.",
                )
                self.assertFalse(win.onboarding_start_btn.isEnabled())

                # Let the background scan finish with 0 cameras
                release_scan.set()
                if win.scan is not None:
                    win.scan.join(2.0)
                win._finish_scan()
                self.app.processEvents()
                self.assertFalse(win.onboarding_start_btn.isEnabled())
                self.assertEqual(win.onboarding_start_btn.text(), "Kamera bulunamadı")
                self.assertEqual(
                    win.onboarding_subtitle.text(),
                    "Kamera bulunamadı. Fareyle hemen çizime başlayabilirsin.",
                )

                # Ready state with an MSMF camera
                win.scan_results.put(([Camera(0, "MSMF")], None))
                win._finish_scan()
                self.app.processEvents()

                self.assertTrue(win.onboarding_card.isVisible())
                self.assertTrue(win.onboarding_start_btn.isEnabled())
                self.assertEqual(win.onboarding_start_btn.text(), "Kamerayı Başlat")
                self.assertEqual(
                    win.onboarding_subtitle.text(),
                    "Kameran hazır. Havada el hareketleriyle veya fareyle yazabilirsin.",
                )

                # Clicking "Kamerayı Başlat" starts camera and closes unified card
                win.onboarding_start_btn.click()
                self.app.processEvents()
                self.assertFalse(win.onboarding_card.isVisible())
                self.assertIsNotNone(win.session)
                self.assertTrue(win.session.alive)
                self.assertEqual(win.input_mode, "hybrid")
            finally:
                win.close()

    def test_collapsible_setup_tips_strip_toggles_cleanly(self):
        from geoair.ui import MainWindow

        win = MainWindow(auto_scan=False, settings_path=None)
        try:
            win.resize(1280, 760)
            win.show()
            self.app.processEvents()

            self.assertFalse(win.onboarding_tips_toggle.isChecked())
            self.assertFalse(win.onboarding_tips_details.isVisible())
            self.assertEqual(win.onboarding_tips_chevron.text(), "Detaylar")
            collapsed_h = win.onboarding_card.height()

            win.onboarding_tips_toggle.click()
            self.app.processEvents()
            self.assertTrue(win.onboarding_tips_toggle.isChecked())
            self.assertTrue(win.onboarding_tips_details.isVisible())
            self.assertEqual(win.onboarding_tips_chevron.text(), "Gizle")
            self.assertGreater(win.onboarding_card.height(), collapsed_h)
            self.assertLessEqual(win.onboarding_card.width(), 520)

            win.onboarding_tips_toggle.click()
            self.app.processEvents()
            self.assertFalse(win.onboarding_tips_toggle.isChecked())
            self.assertFalse(win.onboarding_tips_details.isVisible())
            self.assertEqual(win.onboarding_tips_chevron.text(), "Detaylar")
        finally:
            win.close()

    def test_onboarding_mouse_only_switches_mode_and_stops_active_camera(self):
        from geoair.ui import MainWindow

        class FakeSession:
            def __init__(self):
                self.shutdown_called = False
                self.frames = type("F", (), {"overwritten": 0})()
                self.output = type("O", (), {"drain": lambda self: ([], 0)})()

            def shutdown(self):
                self.shutdown_called = True

        win = MainWindow(auto_scan=False, settings_path=None)
        try:
            win.resize(1280, 760)
            win.show()
            self.app.processEvents()

            fake = FakeSession()
            win.session = fake
            win.paused = False

            win.onboarding_mouse_btn.click()
            self.app.processEvents()

            self.assertFalse(win.onboarding_card.isVisible())
            self.assertEqual(win.input_mode, "pointer_only")
            self.assertTrue(fake.shutdown_called)
            self.assertTrue(win.paused)
        finally:
            win.session = None
            win.close()

    def test_onboarding_auto_hides_on_first_stroke_and_updates_across_themes(self):
        from geoair.gestures import PenEvent
        from geoair.ui import MainWindow

        win = MainWindow(auto_scan=False, settings_path=None)
        try:
            win.resize(1280, 760)
            win.show()
            self.app.processEvents()
            self.assertTrue(win.onboarding_card.isVisible())

            # Switching across all 3 themes updates HiDPI monochrome hand + tip icons without error
            for theme_key in ("goodnotes_light", "apple_dark", "notion_dark"):
                win._set_ui_theme(theme_key, mark_chosen=False)
                self.app.processEvents()
                self.assertFalse(win.onboarding_pinch_icon.pixmap().isNull())
                self.assertFalse(win.onboarding_palm_icon.pixmap().isNull())
                for lbl in win._onboarding_tip_icons.values():
                    self.assertFalse(lbl.pixmap().isNull())
                self.assertTrue(win.onboarding_card.isVisible())

            # First stroke (mouse or hand) automatically dismisses the card
            win._handle_drawing_event(PenEvent("begin", 1_000_000, (300.0, 300.0), 0.18))
            win._handle_drawing_event(PenEvent("point", 2_000_000, (360.0, 320.0), 0.18))
            win._handle_drawing_event(PenEvent("end", 3_000_000, (360.0, 320.0), 0.18))
            self.app.processEvents()

            self.assertFalse(win.onboarding_card.isVisible())
            self.assertFalse(win.board.show_onboarding_hint)

            # Theme switches afterwards must never resurrect a dismissed card
            win._set_ui_theme("apple_dark", mark_chosen=False)
            self.app.processEvents()
            self.assertFalse(win.onboarding_card.isVisible())
        finally:
            win.close()

    def test_real_startup_card_visible_bounded_and_matches_final_design(self):
        from threading import Event
        from PySide6.QtWidgets import QLabel
        from geoair.camera import Camera
        from geoair.ui import MainWindow

        scan_done = Event()

        def lookup_one(_cancel):
            scan_done.set()
            return [Camera(0, "MSMF")]

        win = MainWindow(camera_lookup=lookup_one, auto_scan=True, settings_path=None)
        try:
            win.resize(1280, 760)
            win.show()
            self.app.processEvents()

            card = win.onboarding_card
            self.assertTrue(card.isVisible())
            self.assertGreater(card.width(), 0)
            self.assertGreater(card.height(), 0)
            geo = card.geometry()
            brect = win.board.rect()
            self.assertGreaterEqual(geo.left(), 0)
            self.assertGreaterEqual(geo.top(), 0)
            self.assertLessEqual(geo.right(), brect.right())
            self.assertLessEqual(geo.bottom(), brect.bottom())

            self.assertEqual(win.onboarding_title.text(), "Çizime hazır")
            self.assertEqual(win.onboarding_close_btn.text(), "×")
            self.assertEqual(win.onboarding_footnote.text(), "Başlatınca otomatik gizlenir")
            self.assertEqual(win.onboarding_mouse_btn.text(), "Yalnızca Fare")

            all_texts = [lbl.text() for lbl in card.findChildren(QLabel)]
            for expected_fragment in (
                "Çimdikle yaz",
                "Başparmak ve işaret parmağını birleştir",
                "Avuçla sil",
                "5 parmağını kameraya doğru aç",
                "Önden ışık",
                "50–80 cm",
                "Kamera boşta",
                "Önden aydınlatma:",
                "İdeal mesafe (50–80 cm):",
                "Kamera erişimi:",
            ):
                self.assertTrue(
                    any(expected_fragment in txt for txt in all_texts),
                    f"Eksik metin: {expected_fragment}",
                )

            scan_done.wait(2.0)
            if win.scan is not None:
                win.scan.join(2.0)
            win._finish_scan()
            self.app.processEvents()
            self.assertTrue(card.isVisible())
            self.assertEqual(win.onboarding_start_btn.text(), "Kamerayı Başlat")
            self.assertEqual(
                win.onboarding_subtitle.text(),
                "Kameran hazır. Havada el hareketleriyle veya fareyle yazabilirsin.",
            )
        finally:
            win.close()

    def test_startup_with_saved_pointer_only_or_mouse_btn_still_shows_card_next_launch(self):
        import json
        from geoair.ui import MainWindow

        with TemporaryDirectory() as directory:
            cfg = Path(directory) / "geoair_settings.json"
            cfg.write_text(json.dumps({"input_mode": "pointer_only"}), encoding="utf-8")

            win1 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                win1.resize(1280, 760)
                win1.show()
                self.app.processEvents()
                self.assertTrue(win1.onboarding_card.isVisible())
                self.assertGreater(win1.onboarding_card.width(), 0)
                self.assertGreater(win1.onboarding_card.height(), 0)
                geo = win1.onboarding_card.geometry()
                brect = win1.board.rect()
                self.assertGreaterEqual(geo.left(), 0)
                self.assertGreaterEqual(geo.top(), 0)
                self.assertLessEqual(geo.right(), brect.right())
                self.assertLessEqual(geo.bottom(), brect.bottom())
            finally:
                win1.close()

            # Clicking "Yalnızca Fare" is session-only and does not suppress next launch
            cfg.write_text(json.dumps({"input_mode": "hybrid"}), encoding="utf-8")
            win2 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                win2.resize(1280, 760)
                win2.show()
                self.app.processEvents()
                win2.onboarding_mouse_btn.click()
                win2._set_ui_theme("apple_dark", mark_chosen=True)
                self.app.processEvents()
                self.assertFalse(win2.onboarding_card.isVisible())
                self.assertEqual(win2.input_mode, "pointer_only")
            finally:
                win2.close()

            saved_after = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertEqual(saved_after.get("input_mode"), "hybrid")

            win3 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                win3.resize(1280, 760)
                win3.show()
                self.app.processEvents()
                self.assertEqual(win3.input_mode, "hybrid")
                self.assertTrue(win3.onboarding_card.isVisible())
            finally:
                win3.close()

    def test_workspace_local_settings_startup_shows_onboarding_card(self):
        from geoair.settings import DEFAULT_SETTINGS_PATH
        from geoair.ui import MainWindow

        if not DEFAULT_SETTINGS_PATH.is_file():
            self.skipTest("Yerel geoair_settings.json yok.")

        win = MainWindow(auto_scan=False, settings_path=DEFAULT_SETTINGS_PATH)
        try:
            win.resize(1280, 760)
            win.show()
            self.app.processEvents()
            self.assertEqual(win.input_mode, "hybrid")
            self.assertTrue(win.onboarding_card.isVisible())
            self.assertGreater(win.onboarding_card.width(), 0)
            self.assertGreater(win.onboarding_card.height(), 0)
            geo = win.onboarding_card.geometry()
            brect = win.board.rect()
            self.assertGreaterEqual(geo.left(), 0)
            self.assertGreaterEqual(geo.top(), 0)
            self.assertLessEqual(geo.right(), brect.right())
            self.assertLessEqual(geo.bottom(), brect.bottom())
        finally:
            win.close()
