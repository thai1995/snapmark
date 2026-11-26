# SnapMark

A native screenshot and on-the-spot annotation tool for Ubuntu (GNOME on Wayland), built with Python 3, GTK 4, libadwaita, and Cairo.

Everything stays 100% local on your machine — there is no upload or cloud sharing service.

## Features

- **Wayland-native frozen screen capture** via `xdg-desktop-portal` (`org.freedesktop.portal.Screenshot`) with full HiDPI & fractional scaling support (exports at exact physical pixel resolution).
- **Interactive region selection:** dimmed backdrop, live `W × H` physical pixel badge, 8 resize handles, drag-to-move, arrow keys for 1px precision (`Shift + Arrow` to resize), and optional **Keep selected area position**.
- **On-the-spot annotation tools:**
  - **Select / Move** pointer tool (switch back anytime to move the selection)
  - **Pen** (freehand)
  - **Line** (`Shift` snaps to 45°)
  - **Arrow** (`Shift` snaps to 45°)
  - **Rectangle** (`Shift` snaps to square)
  - **Marker** (semi-transparent highlighter with uniform overlap)
  - **Text** (inline editor rendered via PangoCairo)
  - **Color picker** (12 presets + custom `Gtk.ColorDialog`)
  - **Size slider (1–100)** with direct numeric input and mouse-wheel adjustment
  - **Undo / Redo** (`Ctrl+Z`, `Ctrl+Shift+Z` / `Ctrl+Y`)
- **Seamless frame + drawing movement:** moving the selection frame shifts all drawn annotations along with it; selecting a new region clears previous drawings.
- **Quick actions & context menu:** Copy (`Ctrl+C`), Save As (`Ctrl+S`), Quick Save (`Ctrl+Shift+S`), Print (`Ctrl+P`), Close (`Esc`), and right-click context menu on the overlay.
- **Desktop integration:**
  - Global GNOME shortcut setup (default `Print`, with automatic conflict detection & resolution for GNOME's built-in screenshot UI)
  - Optional second hotkey for **Instant fullscreen save**
  - System tray icon (`StatusNotifierItem` + `dbusmenu`)
  - Desktop notifications with **Open folder** button
  - Autostart at login
  - Bilingual UI: **English** and **Vietnamese** (`gettext`)

## Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| `Print` (configurable) | Start region capture |
| `Ctrl+C` | Copy selection to clipboard |
| `Ctrl+S` | Save as… |
| `Ctrl+Shift+S` | Quick save to default folder |
| `Ctrl+P` | Print… |
| `Ctrl+A` | Select entire screen |
| `Ctrl+Z` / `Ctrl+Shift+Z` (`Ctrl+Y`) | Undo / Redo |
| `Arrow keys` | Move selection by 1px (along with drawings) |
| `Shift + Arrow keys` | Resize selection by 1px |
| `Mouse wheel` | Adjust active stroke width / font size |
| `Esc` | Cancel text input or close overlay |

## Installation

### From `.deb` package (Ubuntu 24.04+ / 26.04)

```bash
sudo apt install ./snapmark_0.1.0_all.deb
```

### Run from source

Install system dependencies:

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 \
  gir1.2-gdkpixbuf-2.0 gir1.2-pango-1.0 xdg-desktop-portal-gnome wl-clipboard
```

Clone and run:

```bash
git clone https://github.com/thai1995/snapmark.git
cd snapmark
python3 packaging/compile_mo.py po/vi.po locale/vi/LC_MESSAGES/snapmark.mo
python3 -m snapmark &
```

## CLI Usage

```bash
snapmark                          # First-run setup / trigger capture
snapmark --capture                # Open capture overlay
snapmark --preferences            # Open preferences window
snapmark --fullscreen-to-clipboard
snapmark --fullscreen-save
snapmark --background             # Start resident tray daemon (used by autostart)
snapmark --version
```

## Development

### Run tests

```bash
python3 packaging/compile_mo.py po/vi.po locale/vi/LC_MESSAGES/snapmark.mo
python3 -m unittest discover -s tests -v
```

### Build `.deb` package

```bash
bash packaging/build-deb.sh
```

### Update translations

```bash
python3 packaging/extract_pot.py
# edit po/vi.po
python3 packaging/compile_mo.py po/vi.po locale/vi/LC_MESSAGES/snapmark.mo
```

## License

Licensed under the [Apache License, Version 2.0](LICENSE).
