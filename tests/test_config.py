import json
import os
import tempfile
import unittest
from pathlib import Path

import _setup  # noqa: F401
from snapmark.config import Config, get_config_path, load_config, save_config


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "snapmark" / "config.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults(self):
        cfg = Config()
        self.assertEqual(cfg.hotkey, "Print")
        self.assertEqual(cfg.filename_pattern, "Screenshot_%Y-%m-%d_%H-%M-%S")
        self.assertEqual((cfg.image_format, cfg.jpeg_quality), ("png", 92))
        self.assertFalse(cfg.keep_selection)
        self.assertIsNone(cfg.last_selection)
        self.assertFalse(cfg.fullscreen_save_enabled)
        self.assertTrue(cfg.save_dir.endswith("SnapMark"))

    def test_missing_file_gives_defaults(self):
        self.assertEqual(load_config(self.path), Config(save_dir=load_config(self.path).save_dir))

    def test_roundtrip(self):
        cfg = Config(
            hotkey="<Control>Print",
            keep_selection=True,
            last_selection=[10, 20, 300, 200],
            fullscreen_save_enabled=True,
            fullscreen_save_hotkey="<Shift>Print",
            image_format="jpg",
            jpeg_quality=70,
            language="vi",
            copy_after_save=True,
        )
        save_config(cfg, self.path)
        self.assertEqual(load_config(self.path), cfg)

    def test_corrupt_json_recovers(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{ not json", encoding="utf-8")
        self.assertEqual(load_config(self.path).hotkey, "Print")

    def test_non_dict_json_recovers(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("[1, 2, 3]", encoding="utf-8")
        self.assertEqual(load_config(self.path).image_format, "png")

    def test_unknown_keys_ignored_and_values_clamped(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(
            json.dumps(
                {
                    "bogus": 1,
                    "jpeg_quality": 1000,
                    "default_line_width": -3,
                    "default_font_size": "big",
                    "image_format": "gif",
                    "language": "fr",
                    "last_selection": [1, 2, 0, 5],
                    "hotkey": "",
                }
            ),
            encoding="utf-8",
        )
        cfg = load_config(self.path)
        self.assertEqual(cfg.jpeg_quality, 100)
        self.assertEqual(cfg.default_line_width, 1)
        self.assertEqual(cfg.default_font_size, 18)
        self.assertEqual(cfg.image_format, "png")
        self.assertEqual(cfg.language, "auto")
        self.assertIsNone(cfg.last_selection)
        self.assertEqual(cfg.hotkey, "Print")
        self.assertFalse(hasattr(cfg, "bogus"))

    def test_low_quality_clamped(self):
        cfg = Config(jpeg_quality=2, default_line_width=150, default_font_size=0).normalize()
        self.assertEqual(cfg.jpeg_quality, 10)
        self.assertEqual(cfg.default_line_width, 100)
        self.assertEqual(cfg.default_font_size, 1)

    def test_save_leaves_no_temp_files(self):
        save_config(Config(), self.path)
        save_config(Config(), self.path)
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["config.json"])

    def test_config_path_respects_xdg(self):
        old = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = self.tmp.name
        try:
            self.assertEqual(get_config_path(), Path(self.tmp.name) / "snapmark" / "config.json")
        finally:
            if old is None:
                del os.environ["XDG_CONFIG_HOME"]
            else:
                os.environ["XDG_CONFIG_HOME"] = old


if __name__ == "__main__":
    unittest.main()
