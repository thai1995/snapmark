import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _setup  # noqa: F401
import compile_mo
import extract_pot
from snapmark import i18n

ROOT = Path(__file__).resolve().parent.parent


class TranslationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        mo = Path(cls.tmp.name) / "vi" / "LC_MESSAGES" / "snapmark.mo"
        compile_mo.compile_po(ROOT / "po" / "vi.po", mo, use_msgfmt=False)
        cls.patch = mock.patch.object(i18n, "locale_dirs", lambda: [cls.tmp.name])
        cls.patch.start()

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()
        i18n.setup_i18n("en")
        cls.tmp.cleanup()

    def test_vietnamese_strings(self):
        i18n.setup_i18n("vi")
        self.assertEqual(i18n._("Capture"), "Chụp màn hình")
        self.assertEqual(i18n._("Preferences"), "Tùy chọn")
        self.assertEqual(i18n._("Quit"), "Thoát")
        self.assertIn("Print", i18n._("SnapMark will use the %s key to take screenshots.") % "Print")

    def test_english_is_untranslated(self):
        i18n.setup_i18n("vi")
        i18n.setup_i18n("en")
        self.assertEqual(i18n._("Capture"), "Capture")

    def test_auto_follows_language_env(self):
        with mock.patch.dict("os.environ", {"LANGUAGE": "vi", "LC_ALL": "", "LC_MESSAGES": "", "LANG": ""}):
            i18n.setup_i18n("auto")
            self.assertEqual(i18n._("Quit"), "Thoát")
        with mock.patch.dict("os.environ", {"LANGUAGE": "en", "LC_ALL": "", "LC_MESSAGES": "", "LANG": ""}):
            i18n.setup_i18n("auto")
            self.assertEqual(i18n._("Quit"), "Quit")

    def test_unknown_string_passes_through(self):
        i18n.setup_i18n("vi")
        self.assertEqual(i18n._("Not a real string"), "Not a real string")

    def test_vi_po_covers_every_string_in_the_code(self):
        translated = compile_mo.parse_po((ROOT / "po" / "vi.po").read_text(encoding="utf-8"))
        missing = [m for m in extract_pot.extract() if not translated.get(m)]
        self.assertEqual(missing, [], "strings missing from po/vi.po")

    def test_vi_po_has_no_stale_strings(self):
        translated = compile_mo.parse_po((ROOT / "po" / "vi.po").read_text(encoding="utf-8"))
        used = set(extract_pot.extract())
        stale = [m for m in translated if m and m not in used]
        self.assertEqual(stale, [], "po/vi.po has strings no longer used")

    def test_percent_placeholders_match(self):
        translated = compile_mo.parse_po((ROOT / "po" / "vi.po").read_text(encoding="utf-8"))
        for msgid, msgstr in translated.items():
            self.assertEqual(msgid.count("%s"), msgstr.count("%s"), msgid)

    def test_pot_lists_the_same_strings_as_the_code(self):
        import json

        committed = {
            json.loads(line[6:])
            for line in (ROOT / "po" / "snapmark.pot").read_text(encoding="utf-8").splitlines()
            if line.startswith("msgid ") and line != 'msgid ""'
        }
        self.assertEqual(committed, set(extract_pot.extract()), "run: python3 packaging/extract_pot.py")


class PoParserTests(unittest.TestCase):
    def test_multiline_escapes_and_fuzzy(self):
        text = (
            'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
            'msgid "Line one\\n"\n"line two"\nmsgstr "Một\\n"\n"hai"\n\n'
            '#, fuzzy\nmsgid "Skip me"\nmsgstr "Bỏ qua"\n\n'
            'msgid "Quote \\"x\\""\nmsgstr "Trích \\"x\\""\n\n'
            'msgid "Empty"\nmsgstr ""\n'
        )
        parsed = compile_mo.parse_po(text)
        self.assertEqual(parsed["Line one\nline two"], "Một\nhai")
        self.assertEqual(parsed['Quote "x"'], 'Trích "x"')
        self.assertNotIn("Skip me", parsed)
        self.assertNotIn("Empty", parsed)


if __name__ == "__main__":
    unittest.main()
