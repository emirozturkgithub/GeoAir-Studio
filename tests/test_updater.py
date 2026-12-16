from importlib.util import find_spec
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import urllib.error

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair import __version__
from geoair.config import APP_VERSION, BOARD_SIZE, GITHUB_REPO
from geoair.geometry import Fit
from geoair.settings import DEFAULT_DISMISSED_UPDATE_VERSION, sanitize_dismissed_update_version
from geoair.updater import UpdateInfo, check_latest_release, is_newer_version, parse_version_tuple


class _FakeResponse:
    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class UpdaterCoreTests(unittest.TestCase):
    def test_version_constants_and_settings_sanitizer(self):
        self.assertEqual(APP_VERSION, "0.8.0")
        self.assertEqual(__version__, APP_VERSION)
        self.assertEqual(GITHUB_REPO, "emirozturkgithub/GeoAir-Studio")
        self.assertEqual(DEFAULT_DISMISSED_UPDATE_VERSION, "")
        self.assertEqual(sanitize_dismissed_update_version(None), "")
        self.assertEqual(sanitize_dismissed_update_version(123), "")
        self.assertEqual(sanitize_dismissed_update_version("  v0.8.0  "), "v0.8.0")

    def test_parse_version_tuple_and_is_newer_version(self):
        self.assertEqual(parse_version_tuple("v0.8"), (0, 8))
        self.assertEqual(parse_version_tuple("0.7.0"), (0, 7, 0))
        self.assertEqual(parse_version_tuple("v0.7.1"), (0, 7, 1))
        self.assertEqual(parse_version_tuple(""), ())
        self.assertEqual(parse_version_tuple("invalid"), ())

        self.assertTrue(is_newer_version("v0.8", "0.7.0"))
        self.assertFalse(is_newer_version("v0.7", "0.7.0"))
        self.assertTrue(is_newer_version("v0.7.1", "0.7.0"))
        self.assertFalse(is_newer_version("v0.6.9", "0.7.0"))
        self.assertFalse(is_newer_version("0.7.0", "0.7.0"))
        self.assertFalse(is_newer_version("invalid", "0.7.0"))

    def test_check_latest_release_with_fake_opener_and_error_fallbacks(self):
        seen_requests = []

        def ok_opener(req, timeout=4.0):
            seen_requests.append((req.full_url, req.get_header("User-agent"), req.get_header("Accept"), timeout))
            body = json.dumps(
                {
                    "tag_name": "v0.8.0",
                    "html_url": "https://github.com/emirozturkgithub/GeoAir-Studio/releases/tag/v0.8.0",
                    "name": "GeoAir Studio v0.8.0",
                    "draft": False,
                    "prerelease": False,
                }
            ).encode("utf-8")
            return _FakeResponse(body)

        info = check_latest_release(current_version="0.7.0", timeout=3.5, opener=ok_opener)
        self.assertIsInstance(info, UpdateInfo)
        self.assertEqual(info.tag, "v0.8.0")
        self.assertEqual(info.version, "0.8.0")
        self.assertEqual(info.url, "https://github.com/emirozturkgithub/GeoAir-Studio/releases/tag/v0.8.0")
        self.assertEqual(len(seen_requests), 1)
        self.assertIn("/repos/emirozturkgithub/GeoAir-Studio/releases/latest", seen_requests[0][0])
        self.assertEqual(seen_requests[0][1], "GeoAir-Studio/0.7.0")
        self.assertEqual(seen_requests[0][2], "application/vnd.github+json")
        self.assertEqual(seen_requests[0][3], 3.5)

        # Same or older version returns None
        self.assertIsNone(check_latest_release(current_version="0.8.0", opener=ok_opener))
        self.assertIsNone(check_latest_release(current_version="0.9.0", opener=ok_opener))

        # Draft or prerelease returns None
        for flag in ("draft", "prerelease"):
            def flagged_opener(req, timeout=4.0, _flag=flag):
                payload = json.dumps(
                    {
                        "tag_name": "v0.9.0",
                        "html_url": "https://github.com/emirozturkgithub/GeoAir-Studio/releases/tag/v0.9.0",
                        _flag: True,
                    }
                ).encode("utf-8")
                return _FakeResponse(payload)

            self.assertIsNone(check_latest_release(current_version="0.7.0", opener=flagged_opener))

        # Network errors, timeouts, and corrupt JSON safely return None without raising
        def url_err_opener(req, timeout=4.0):
            raise urllib.error.URLError("offline")

        def timeout_opener(req, timeout=4.0):
            raise TimeoutError("timed out")

        def bad_json_opener(req, timeout=4.0):
            return _FakeResponse(b"{not valid json")

        for bad_opener in (url_err_opener, timeout_opener, bad_json_opener):
            self.assertIsNone(check_latest_release(current_version="0.7.0", opener=bad_opener))


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class UpdaterBannerQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_update_banner_three_themes_aero_mouse_only_and_dismiss_persistence(self):
        from geoair.ui import MainWindow, UI_THEME_ORDER

        with TemporaryDirectory() as td:
            cfg = Path(td) / "geoair_settings.json"
            window = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                window.resize(1280, 760)
                window.show()
                window._dismiss_onboarding_card()
                self.app.processEvents()

                # Offscreen mode must NOT start background network auto-check timer
                self.assertFalse(window._update_check_timer.isActive())
                self.assertFalse(window.update_banner.isVisible())
                self.assertEqual(window.settings_version_label.text(), f"GeoAir Studio v{APP_VERSION}")

                # Manual check when already up-to-date shows status message and keeps banner hidden
                window._on_update_check_finished(None, True)
                self.assertFalse(window.update_banner.isVisible())
                self.assertIn(f"GeoAir Studio güncel (v{APP_VERSION})", window.statusBar().currentMessage())

                # Newer release shows banner across all 3 themes (Aero ON and OFF)
                info = UpdateInfo(
                    version="0.8.0",
                    tag="v0.8.0",
                    url="https://github.com/emirozturkgithub/GeoAir-Studio/releases/tag/v0.8.0",
                    title="GeoAir Studio v0.8.0",
                )
                window._on_update_check_finished(info, False)
                self.app.processEvents()
                self.assertTrue(window.update_banner.isVisible())
                self.assertEqual(window.update_banner_label.text(), "Yeni sürüm hazır: v0.8.0")

                for aero_on in (True, False):
                    window._set_aero_glass(aero_on)
                    for tk in UI_THEME_ORDER:
                        window._set_ui_theme(tk)
                        self.app.processEvents()
                        self.assertTrue(window.update_banner.isVisible())
                        self.assertFalse(window.update_banner.grab().isNull())

                # update_banner stays strictly mouse-only (no air-dwell click)
                dl_root = window.update_download_btn.mapTo(window._root, window.update_download_btn.rect().center())
                dl_board = window.board.mapFrom(window._root, dl_root)
                fit_in = Fit.inside(BOARD_SIZE, (max(1, window.board.width()), max(1, window.board.height())))
                bx = (float(dl_board.x()) - fit_in.x) * BOARD_SIZE[0] / max(1.0, fit_in.width)
                by = (float(dl_board.y()) - fit_in.y) * BOARD_SIZE[1] / max(1.0, fit_in.height)
                air_btn, in_ui, _ = window._air_button_at_board_point((bx, by))
                self.assertIsNone(air_btn)
                self.assertFalse(in_ui)

                # Clicking ✕ closes banner and persists dismissed_update_version
                window.update_close_btn.click()
                self.app.processEvents()
                self.assertFalse(window.update_banner.isVisible())
                self.assertEqual(window._dismissed_update_version, "v0.8.0")

                # Subsequent auto-check for same dismissed version stays hidden
                window._on_update_check_finished(info, False)
                self.assertFalse(window.update_banner.isVisible())

                # Manual check for same version still shows banner on demand
                window._on_update_check_finished(info, True)
                self.assertTrue(window.update_banner.isVisible())
            finally:
                window.close()

            saved = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertEqual(saved.get("dismissed_update_version"), "v0.8.0")

            win2 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                self.assertEqual(win2._dismissed_update_version, "v0.8.0")
            finally:
                win2.close()


if __name__ == "__main__":
    unittest.main()
