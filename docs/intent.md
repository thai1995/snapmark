# Plan: SnapMark, a native screenshot tool for Ubuntu

## Context
The user wants a native Ubuntu screenshot and annotation app: press a hotkey, the screen freezes, drag to select a region, annotate it on the spot, then copy, save or print. The working directory (`/run/media/minhthai/New Volume/12. Claude/test-ubuntu`) is empty, so this is a new project.

Environment: Ubuntu 26.04, GNOME 50, **Wayland**, a single 2560x1440 monitor, Python 3.14, GTK 4.22 and libadwaita already installed, and xdg-desktop-portal-gnome 50.

Decisions the user made:
- **No upload.** Everything stays local, so there are no Upload, Share or "Search similar" buttons.
- **The UI is in English and Vietnamese** through gettext.
- **Packaging is a .deb.**

The app gets its own name and icon (**SnapMark**, app id `io.tt.snapmark`).

## Technology
- **Python 3 + PyGObject with GTK4, libadwaita and Cairo.** All of these are native on Ubuntu, so there are no pip dependencies.
- **Capture on Wayland.** X11-style screen grabbing does not work on Wayland. Instead, the app calls the D-Bus API `org.freedesktop.portal.Screenshot.Screenshot` with `interactive=false` through `Gio.DBusProxy` (no libportal GIR needed). The portal returns a PNG URI of the whole screen. The app loads it and shows it frozen in a fullscreen overlay. GNOME asks for permission only once. The app must be launched from its `.desktop` file so the portal can identify its app id.
- **Single instance plus a resident process.** `Adw.Application` is unique on D-Bus, so `snapmark --capture` just triggers the `capture` action in the instance that is already running. The process stays running so the clipboard keeps its data after the overlay closes, and so the tray icon can live.
- **Global hotkey.** The app registers a GNOME custom keybinding through gsettings (`org.gnome.settings-daemon.plugins.media-keys custom-keybindings`) that runs `snapmark --capture`. The default is `Print`. If the user picks Print, the app offers to move GNOME's built-in `show-screenshot-ui` binding to another key. This is set up on first run, not in postinst, because gsettings is per-user.
- **Tray icon.** A minimal StatusNotifierItem plus `com.canonical.dbusmenu`, written directly over Gio D-Bus. AyatanaAppIndicator is GTK3 and cannot be mixed with GTK4. Ubuntu ships the AppIndicator extension, so the icon will show. The menu has: Capture, Settings, Open screenshots folder, Quit.
- **HiDPI and fractional scaling.** The portal image is in physical pixels while the overlay uses logical pixels. All geometry is stored in image coordinates and converted with `scale = image_width / monitor_logical_width`.

## Features (local-only, no upload)
1. **Region selection:** a dimmed overlay with the selected area shown clear, a live "W × H" label, 8 resize handles, dragging to move the selection, and redrawing outside it. Arrow keys move it by 1px; Shift+arrow resizes it.
2. **Vertical toolbar of annotation tools:** Pen (freehand), Line, Arrow, Rectangle, Marker (semi-transparent highlighter), Text (inline entry with adjustable font size), a color picker (palette plus `Gtk.ColorDialog`), line width, Undo/Redo.
3. **Horizontal toolbar of actions:** Copy (Ctrl+C), Save (Ctrl+S, `Gtk.FileDialog`), Quick save to the default folder (Ctrl+Shift+S), Print (Ctrl+P, `Gtk.PrintOperation`), Close (Esc).
4. **Toolbars stick to the selection** and flip to the inside when they would run off the screen edge.
5. **Settings** (`Adw.PreferencesDialog`): hotkey, save folder, file-name pattern (`Screenshot_%Y-%m-%d_%H-%M-%S`), format PNG/JPG with JPEG quality, "copy to clipboard after saving", notifications, autostart at login, language (Auto/English/Vietnamese).
6. **After copy or save,** a `Gio.Notification` with an "Open folder" button.
7. **CLI:** `snapmark --capture`, `snapmark --fullscreen-to-clipboard`, `snapmark --preferences`.

## Project layout
```
test-ubuntu/
├── snapmark/                 # Python package
│   ├── __main__.py           # entry point, CLI args
│   ├── app.py                # Adw.Application, actions, lifecycle, first-run setup
│   ├── capture.py            # portal Screenshot via Gio.DBusProxy (async, Response signal)
│   ├── overlay.py            # fullscreen window, Gtk.DrawingArea, input state machine
│   ├── selection.py          # Rect geometry, handles, hit-testing, clamping (pure logic)
│   ├── shapes.py             # Shape classes: Pen/Line/Arrow/Rect/Marker/Text, draw(cr)
│   ├── history.py            # undo/redo stack
│   ├── toolbars.py           # the 2 toolbars, positioning logic
│   ├── export.py             # render selection+shapes → cairo surface → PNG/JPG/texture/print
│   ├── config.py             # JSON at ~/.config/snapmark/config.json
│   ├── preferences.py        # Adw.PreferencesDialog
│   ├── hotkey.py             # GNOME custom keybinding via Gio.Settings
│   ├── autostart.py          # ~/.config/autostart/io.tt.snapmark.desktop
│   ├── tray.py               # StatusNotifierItem + dbusmenu over Gio D-Bus
│   └── i18n.py               # gettext setup, locale dir
├── data/  io.tt.snapmark.desktop, .svg icon (+ symbolic), metainfo.xml
├── po/    POTFILES, snapmark.pot, vi.po
├── tests/ test_selection.py, test_shapes.py, test_export.py, test_config.py
├── packaging/build-deb.sh    # build into DEBIAN tree with dpkg-deb
└── README.md
```

## Implementation steps
1. Skeleton: `config.py`, `i18n.py`, `app.py`, `__main__.py`, with a single instance and a `capture` action.
2. `capture.py`: call the portal and handle the `org.freedesktop.portal.Request::Response` signal. Codes 1/2 mean cancelled or failed, so the app shows a notification.
3. `selection.py`, `overlay.py`: frozen background, dimming, region selection with handles and the size label, keyboard handling.
4. `shapes.py`, `history.py`, `toolbars.py`: the annotation tools and undo/redo. Text uses a `Gtk.Entry` placed at the click point, and its result is drawn with PangoCairo.
5. `export.py`: crop and render at the image's full resolution. Copy uses `Gdk.Clipboard.set_texture`, saving uses `GdkPixbuf` for PNG/JPG, and printing uses `Gtk.PrintOperation`.
6. `preferences.py`, `hotkey.py`, `autostart.py`, first-run wizard (set up the hotkey and handle the Print key conflict).
7. `tray.py`: SNI and menu.
8. i18n: wrap strings in `_()`, `xgettext` to `.pot`, write `vi.po` in full, `msgfmt` builds the `.mo` during packaging.
9. `build-deb.sh`: install to `/usr/lib/snapmark/`, a launcher at `/usr/bin/snapmark`, `.desktop`, icons at `/usr/share/icons/hicolor/`, locale at `/usr/share/locale/vi/LC_MESSAGES/`. Depends: `python3 (>=3.10), python3-gi, python3-gi-cairo, gir1.2-gtk-4.0, gir1.2-adw-1, xdg-desktop-portal, xdg-desktop-portal-gnome | xdg-desktop-portal-gtk`. The tree is built in a temp directory because the external drive may not keep Unix permissions.

## Verification
- `python3 -m pytest tests/` covers selection geometry and clamping, rendering shapes onto a `cairo.ImageSurface` (checking pixels), exporting PNG/JPG at the right size and scale, and reading and writing config.
- Running from source: `python3 -m snapmark`, then `python3 -m snapmark --capture`. Approve the portal permission, then try each tool, Undo/Redo, Copy (paste into an image editor), Save, Print (print to PDF), and Esc.
- Language: run with `LANGUAGE=vi python3 -m snapmark --preferences` and check that the strings are Vietnamese.
- Package: run `packaging/build-deb.sh`, then `lintian` on the .deb, then `sudo apt install ./snapmark_0.1.0_all.deb`. After that, open the app from the menu, check the tray icon, press the Print hotkey, enable autostart, log out and back in.
- HiDPI: turn on 125% scaling and check that the saved image has the correct physical pixel size.
