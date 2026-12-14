import ast
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from geoair import config


class PackagingTests(unittest.TestCase):
    def test_resolve_roots_in_source_mode(self):
        root, app_root = config._resolve_roots()
        self.assertEqual(root, app_root)
        self.assertEqual(config.MODEL_PATH, root / "assets" / "models" / "hand_landmarker.task")

    @unittest.skipUnless(config.MODEL_PATH.is_file(), "hand_landmarker.task yerel olarak indirilmemiş.")
    def test_bundled_hand_landmarker_model_exists(self):
        self.assertTrue(config.MODEL_PATH.is_file())

    def test_resolve_roots_in_frozen_mode_writable_exe_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            meipass = tmp_path / "_MEI12345"
            exe_dir = tmp_path / "portable"
            meipass.mkdir()
            exe_dir.mkdir()
            fake_exe = exe_dir / "GeoAirStudio.exe"

            with (
                mock.patch.object(sys, "frozen", True, create=True),
                mock.patch.object(sys, "_MEIPASS", str(meipass), create=True),
                mock.patch.object(sys, "executable", str(fake_exe)),
            ):
                root, app_root = config._resolve_roots()
                self.assertEqual(root, meipass)
                self.assertEqual(app_root, exe_dir.resolve())

    def test_resolve_roots_in_frozen_mode_readonly_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            meipass = tmp_path / "_MEI99999"
            exe_dir = tmp_path / "program_files"
            local_app = tmp_path / "local_appdata"
            meipass.mkdir()
            exe_dir.mkdir()
            local_app.mkdir()
            fake_exe = exe_dir / "GeoAirStudio.exe"

            with (
                mock.patch.object(sys, "frozen", True, create=True),
                mock.patch.object(sys, "_MEIPASS", str(meipass), create=True),
                mock.patch.object(sys, "executable", str(fake_exe)),
                mock.patch.object(config, "_is_dir_writable", return_value=False),
                mock.patch.dict("os.environ", {"LOCALAPPDATA": str(local_app)}),
            ):
                root, app_root = config._resolve_roots()
                self.assertEqual(root, meipass)
                self.assertEqual(app_root, local_app / "GeoAir Studio")

    def test_pyinstaller_files_present_and_valid_syntax(self):
        repo_root = config.ROOT
        launcher = repo_root / "geoair_launcher.py"
        spec = repo_root / "geoair.spec"
        bat = repo_root / "EXE_OLUSTUR.bat"

        self.assertTrue(launcher.is_file())
        self.assertTrue(spec.is_file())
        self.assertTrue(bat.is_file())

        ast.parse(launcher.read_text(encoding="utf-8"))
        ast.parse(spec.read_text(encoding="utf-8"))
        bat_text = bat.read_text(encoding="utf-8")
        self.assertIn("PyInstaller --clean --noconfirm geoair.spec", bat_text)
        self.assertIn("GeoAirStudio.exe", bat_text)


if __name__ == "__main__":
    unittest.main()
