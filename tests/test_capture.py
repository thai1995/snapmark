import tempfile
import unittest
from pathlib import Path

import cairo
from gi.repository import Gio, GLib

import _setup  # noqa: F401
from snapmark.capture import capture_screen


class FakeDBusConnection:
    def __init__(self, responses):
        self._responses = list(responses)
        self._next_id = 1
        self._subs = {}
        self.calls = []

    def get_unique_name(self) -> str:
        return ":1.42"

    def signal_subscribe(self, _sender, _iface, _member, object_path, _arg0, _flags, callback):
        sub_id = self._next_id
        self._next_id += 1
        self._subs[sub_id] = (object_path, callback)
        return sub_id

    def signal_unsubscribe(self, sub_id: int) -> None:
        self._subs.pop(sub_id, None)

    def call(self, _bus, _path, _iface, _method, params, _reply_type, _flags, _timeout, _cancellable, callback):
        parent_window, options = params.unpack()
        self.calls.append((parent_window, options))
        req_path = f"/org/freedesktop/portal/desktop/request/1_42/{options['handle_token']}"
        callback(self, req_path)
        code, results = self._responses.pop(0)
        variant = GLib.Variant("(ua{sv})", (code, {k: GLib.Variant("s", v) for k, v in results.items()}))
        for path, cb in list(self._subs.values()):
            if path == req_path:
                cb(self, "org.freedesktop.portal.Desktop", req_path, "org.freedesktop.portal.Request", "Response", variant)

    def call_finish(self, result):
        return GLib.Variant("(o)", (result,))


def _make_png(path: Path) -> str:
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, 12, 8)
    s.write_to_png(str(path))
    return Gio.File.new_for_path(str(path)).get_uri()


class CapturePortalTests(unittest.TestCase):
    def test_non_interactive_success_with_parent_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            shot_path = Path(tmp) / "shot.png"
            uri = _make_png(shot_path)
            conn = FakeDBusConnection([(0, {"uri": uri})])
            got, errs = [], []
            capture_screen(conn, got.append, lambda: errs.append("cancel"), errs.append, parent_window="wayland:abc")
            self.assertEqual(len(conn.calls), 1)
            parent_window, opts = conn.calls[0]
            self.assertEqual(parent_window, "wayland:abc")
            self.assertFalse(opts["interactive"])
            self.assertEqual(len(got), 1)
            self.assertEqual((got[0].get_width(), got[0].get_height()), (12, 8))
            self.assertEqual(errs, [])
            self.assertFalse(shot_path.exists())

    def test_removes_portal_file_outside_tmp(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            shot_path = Path(tmp) / "Screenshot.png"
            uri = _make_png(shot_path)
            conn = FakeDBusConnection([(0, {"uri": uri})])
            got, errs = [], []
            capture_screen(conn, got.append, lambda: errs.append("cancel"), errs.append)
            self.assertEqual(len(got), 1)
            self.assertEqual((got[0].get_width(), got[0].get_height()), (12, 8))
            self.assertEqual(errs, [])
            self.assertFalse(shot_path.exists())

    def test_removes_portal_file_on_load_error(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            shot_path = Path(tmp) / "Screenshot.png"
            shot_path.write_bytes(b"not a valid image")
            uri = Gio.File.new_for_path(str(shot_path)).get_uri()
            conn = FakeDBusConnection([(0, {"uri": uri})])
            got, errs = [], []
            capture_screen(conn, got.append, lambda: errs.append("cancel"), errs.append)
            self.assertEqual(got, [])
            self.assertEqual(len(errs), 1)
            self.assertFalse(shot_path.exists())

    def test_does_not_unlink_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            real_path = Path(tmp) / "real.png"
            link_path = Path(tmp) / "link.png"
            _make_png(real_path)
            link_path.symlink_to(real_path)
            uri = Gio.File.new_for_path(str(link_path)).get_uri()
            conn = FakeDBusConnection([(0, {"uri": uri})])
            got, errs = [], []
            capture_screen(conn, got.append, lambda: errs.append("cancel"), errs.append)
            self.assertEqual(len(got), 1)
            self.assertEqual((got[0].get_width(), got[0].get_height()), (12, 8))
            self.assertEqual(errs, [])
            self.assertTrue(link_path.is_symlink())
            self.assertTrue(real_path.exists())

    def test_cancel_calls_on_cancel(self):
        conn = FakeDBusConnection([(1, {})])
        cancelled, errs = [], []
        capture_screen(conn, errs.append, lambda: cancelled.append(True), errs.append)
        self.assertEqual(len(conn.calls), 1)
        self.assertEqual(cancelled, [True])
        self.assertEqual(errs, [])

    def test_code_2_triggers_permission_denied_callback(self):
        conn = FakeDBusConnection([(2, {})])
        denied, errs = [], []
        capture_screen(
            conn,
            errs.append,
            lambda: errs.append("cancel"),
            errs.append,
            on_permission_denied=lambda: denied.append(True),
        )
        self.assertEqual(len(conn.calls), 1)
        self.assertFalse(conn.calls[0][1]["interactive"])
        self.assertEqual(denied, [True])
        self.assertEqual(errs, [])

    def test_code_2_without_handler_reports_error(self):
        conn = FakeDBusConnection([(2, {})])
        got, errs = [], []
        capture_screen(conn, got.append, lambda: got.append("cancel"), errs.append)
        self.assertEqual(len(conn.calls), 1)
        self.assertEqual(got, [])
        self.assertEqual(errs, ["Screenshot portal returned error code 2"])


if __name__ == "__main__":
    unittest.main()
