# AGENTS.md

Guidelines for coding agents and contributors working on **SnapMark** (`io.tt.snapmark`).

## 1. Project Overview & Non-Goals
- **What it is:** A native screenshot and on-the-spot annotation tool for Ubuntu (GNOME / Wayland), written in Python 3 + PyGObject (GTK 4, libadwaita, Cairo, PangoCairo).
- **Zero pip dependencies:** Rely exclusively on Python's standard library and Ubuntu system GI typelibs (`python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`, `gir1.2-gdkpixbuf-2.0`, `gir1.2-pango-1.0`).
- **Strict local-only rule:** Do **not** add upload, cloud sharing, reverse image search, analytics, or telemetry features. Everything stays local.

---

## 2. Repository Structure

| Path | Purpose |
| --- | --- |
| `snapmark/__init__.py` | `APP_ID` (`io.tt.snapmark`), `APP_NAME`, `__version__` |
| `snapmark/__main__.py` | CLI entrypoint (`python3 -m snapmark`), checks `gi.require_foreign("cairo")` |
| `snapmark/app.py` | `SnapMarkApp(Adw.Application)` lifecycle, resident `hold()`, actions, notifications, first-run dialog |
| `snapmark/capture.py` | Wayland screen capture via `org.freedesktop.portal.Screenshot` (`Gio.DBusProxy` / `Gio.DBusConnection`) |
| `snapmark/selection.py` | **Pure logic:** `Rect`, `Handle`, `hit_test`, `CoordMapper` (HiDPI / fractional scaling) |
| `snapmark/shapes.py` | **Pure Cairo/Pango:** `Color`, `PenShape`, `LineShape`, `ArrowShape`, `RectShape`, `MarkerShape`, `TextShape` |
| `snapmark/history.py` | **Pure logic:** `History` undo/redo stack + `translate_all(dx, dy)` |
| `snapmark/toolbars.py` | `compute_toolbar_positions()` (pure logic) + `AnnotationToolbar`, `ActionToolbar`, CSS |
| `snapmark/overlay.py` | Fullscreen `CaptureOverlay` window, custom `_CanvasLayout`, input state machine, right-click menu |
| `snapmark/export.py` | 1:1 physical-pixel cropping/rendering, Wayland clipboard, PNG/JPEG saving, `Gtk.PrintOperation` |
| `snapmark/config.py` | Atomic JSON config at `$XDG_CONFIG_HOME/snapmark/config.json` with clamping via `Config.normalize()` |
| `snapmark/hotkey.py` | GNOME custom keybindings (`gsettings`) + `Print` conflict resolution with `org.gnome.shell.keybindings` |
| `snapmark/autostart.py` | `~/.config/autostart/io.tt.snapmark.desktop` management |
| `snapmark/preferences.py` | `Adw.PreferencesDialog` inside `PreferencesWindow` + shortcut capture dialog |
| `snapmark/tray.py` | `org.kde.StatusNotifierItem` + `com.canonical.dbusmenu` implemented directly over `Gio.DBus` |
| `snapmark/i18n.py` | `gettext` loader (`setup_i18n`, `_()`) checking repo `locale/` before `/usr/share/locale` |
| `data/` | `.desktop`, `.metainfo.xml`, scalable + symbolic SVG icons |
| `po/` | `POTFILES`, `snapmark.pot`, `vi.po` |
| `packaging/` | `extract_pot.py`, `compile_mo.py` (with pure-Python `.mo` fallback), `build-deb.sh` |
| `tests/` | Headless `unittest` (and `pytest`-compatible) suite |

---

## 3. Coding Conventions
- **Python version & typing:** Target Python 3.10+ (tested on 3.14). Start every module with `from __future__ import annotations`, use type annotations and `@dataclass` where appropriate, and keep modules small and single-purpose.
- **Keep pure logic display-free:** Do not import `Gtk` or `Gdk` at module top level inside `selection.py`, `history.py`, `config.py`, `i18n.py`, or `compute_toolbar_positions()` in `toolbars.py`. Headless unit tests must pass without a Wayland/X11 display.
- **GI version pinning:** Always call `gi.require_version(namespace, version)` immediately before importing from `gi.repository`.
- **Coordinate invariant (HiDPI / fractional scaling):**
  - Store all `Rect` selection coordinates and `Shape` geometry in **physical screenshot pixels**.
  - Convert between overlay logical pixels and physical image pixels exclusively via `CoordMapper`.
  - Every `Shape` subclass must implement both `draw(cr: cairo.Context) -> None` and `translate(dx: float, dy: float) -> None`.
- **Config safety:** Any new `Config` field must have a safe default and validation/clamping in `Config.normalize()`. Always persist config atomically via `save_config()`.
- **App ID consistency:** Always import `APP_ID` (`io.tt.snapmark`) from `snapmark`; keep `data/io.tt.snapmark.*` filenames and `packaging/build-deb.sh` in sync.

---

## 4. GTK 4.22 / Wayland / GNOME Gotchas
Follow these rules to avoid regressions discovered on Ubuntu 26.04 (GTK 4.22.4 / Adw 1.9.1 / PyGObject 3.56):
1. **Clipboard:** `Gdk.Clipboard.set_texture` does not exist. Use `Gdk.Clipboard.set_content` with `Gdk.ContentProvider.new_union` providing both `image/png` bytes (`new_for_bytes`) and `Gdk.MemoryTexture` (`new_for_value`). Keep `wl-copy` fallback in `SnapMarkApp._copy` for background `--fullscreen-to-clipboard` invocations where GTK lacks a Wayland input serial.
2. **Overlay positioning:** Do **not** position floating toolbars or the inline text entry using `Gtk.Overlay` + `margin_start`/`margin_top` (in GTK4, `measure()`/`get_preferred_size()` includes margins and causes cumulative drift). Keep `_CanvasContainer` + `_CanvasLayout(Gtk.LayoutManager)` allocating exact pixel positions with `Gsk.Transform().translate(...)`, and call `clear_children()` on window `destroy`.
3. **Toolbar & drawing behavior:**
   - Keep both toolbars anchored to the **bottom-right corner** of the selection (flipping inside at screen edges instead of jumping to opposite edges).
   - Toolbars live-track frame move/resize, stay fixed during/after `_DRAWING`, move all shapes (`history.translate_all`) when the selection frame moves, and clear `history` when starting a brand-new selection (`_SELECTING`).
4. **CSS scoping:** Use direct-child selectors (`.snapmark-toolbar > button`, `.snapmark-toolbar > menubutton > button`) so toolbar styles never bleed into child `Gtk.Popover`s. Explicitly style `.snapmark-popover` (dark surface, light text) so controls remain legible under both Ubuntu Light and Dark themes.
5. **Dialogs & Wayland focus:**
   - Never pass `None` to `Adw.Dialog.present(...)` — always host inside an `Adw.ApplicationWindow` (see `PreferencesWindow` and `_show_first_run`).
   - Close `CaptureOverlay` before opening `Gtk.FileDialog` or `Gtk.PrintOperation` so portal dialogs are never obscured by the fullscreen window.
   - Always call `popover.unparent()` when closing/destroying custom popovers.
6. **JPEG saving:** GTK4 has no `Gdk.pixbuf_get_from_surface`. Composite onto a white `cairo.FORMAT_RGB24` surface, encode to an in-memory PNG buffer, load via `GdkPixbuf.PixbufLoader`, and save JPEG with `quality`.
7. **Tray icon:** Never import `AyatanaAppIndicator` (GTK3-only). Keep the pure `Gio.DBus` implementation in `snapmark/tray.py`.
8. **Wayland screenshot portal permission:** Always keep `"interactive": False` in `capture_screen` (never use `interactive=True`, which launches GNOME's built-in screenshot UI). On GNOME 50, `xdg-desktop-portal` blocks background access-prompt dialogs with `response = 2` (`Only the focused app is allowed to show a system access dialog`) until granted once from a focused window: `SnapMarkApp._show_permission_window` presents a focused window and exports a `wayland:<handle>` via `GdkWayland.WaylandToplevel.export_handle` for the one-time grant.
9. **Testing source changes on desktop:** Because `SnapMarkApp` uses `self.hold()` as a single-instance D-Bus service, kill the running daemon before restarting from source:
   ```bash
   pkill -9 -f snapmark
   python3 -m snapmark &
   python3 -m snapmark --capture
   ```

---

## 5. Localization (i18n) Workflow
- Wrap all user-facing strings in `_("...")` imported from `snapmark.i18n`.
- Whenever you add, edit, or remove any `_("...")` string in `snapmark/*.py`:
  1. Regenerate `po/snapmark.pot`:
     ```bash
     python3 packaging/extract_pot.py
     ```
  2. Update `po/vi.po` (all strings must be translated, with matching `%s` placeholders and no stale keys — enforced by `tests/test_i18n.py`).
  3. Compile local `.mo` for source testing:
     ```bash
     python3 packaging/compile_mo.py po/vi.po locale/vi/LC_MESSAGES/snapmark.mo
     ```
- `tests/test_i18n.py` will fail automatically if `po/snapmark.pot` or `po/vi.po` falls out of sync with `snapmark/*.py`.

---

## 6. Testing & Verification
Run these checks before considering any change complete:

```bash
# 1. Bytecode & syntax check
python3 -m compileall -q snapmark tests packaging/compile_mo.py packaging/extract_pot.py

# 2. Full unit test suite (also compatible with: python3 -m pytest tests/)
python3 -m unittest discover -s tests -v

# 3. Desktop & AppStream metadata validation
desktop-file-validate data/io.tt.snapmark.desktop
appstreamcli validate --no-net data/io.tt.snapmark.metainfo.xml

# 4. Build Debian package (stages in /tmp to preserve Unix permissions)
bash packaging/build-deb.sh
```

- Tests use `unittest.TestCase` (and avoid requiring a display server or `pytest`). Add tests in `tests/` for every non-GUI behavior change or bug fix.
- `test_text_draws_pixels` and `test_vietnamese_text_draws_pixels` require `python3-gi-cairo` (`gi.require_foreign("cairo")`).

---

## 7. Packaging & Git Hygiene
- **Packaging:** `packaging/build-deb.sh` stages into `mktemp -d` under `/tmp` because the workspace may reside on a filesystem that does not preserve Unix permissions. Keep all `chmod` rules (`0755` dirs & `/usr/bin/snapmark`, `0644` files) in `build-deb.sh`.
- **Git:** Do not commit `*.deb`, `locale/` (generated `.mo` files), or `__pycache__/`; these are excluded in `.gitignore`.
- **License:** Apache License, Version 2.0 (`LICENSE`).
