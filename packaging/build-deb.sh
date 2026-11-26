#!/usr/bin/env bash
# Build snapmark_<version>_all.deb from this source tree.
# The package tree is staged in a temp directory because the project may live
# on a drive that does not keep Unix permissions.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VERSION="$(python3 -c 'import re,sys; print(re.search(r"__version__ = \"([^\"]+)\"", open("snapmark/__init__.py").read()).group(1))')"
APP_ID="io.tt.snapmark"
OUT="$ROOT/snapmark_${VERSION}_all.deb"

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
PKG="$STAGE/pkg"

echo "==> Validating metadata"
desktop-file-validate "data/${APP_ID}.desktop"
# A missing homepage URL is only a warning; any real error (E:) aborts the build.
if ! APPSTREAM_OUT="$(appstreamcli validate --no-net "data/${APP_ID}.metainfo.xml" 2>&1)"; then
  echo "$APPSTREAM_OUT"
  if echo "$APPSTREAM_OUT" | grep -q '^E:'; then
    echo "AppStream validation errors" >&2
    exit 1
  fi
fi

echo "==> Staging package tree"
install -d -m 0755 \
  "$PKG/DEBIAN" \
  "$PKG/usr/bin" \
  "$PKG/usr/lib/snapmark" \
  "$PKG/usr/share/applications" \
  "$PKG/usr/share/metainfo" \
  "$PKG/usr/share/icons/hicolor/scalable/apps" \
  "$PKG/usr/share/icons/hicolor/symbolic/apps" \
  "$PKG/usr/share/locale/vi/LC_MESSAGES" \
  "$PKG/usr/share/doc/snapmark"

# Python package (no bytecode caches).
cp -r snapmark "$PKG/usr/lib/snapmark/snapmark"
find "$PKG/usr/lib/snapmark" -name '__pycache__' -type d -prune -exec rm -rf {} +

# Launcher.
cat > "$PKG/usr/bin/snapmark" <<'EOF'
#!/bin/sh
export PYTHONPATH="/usr/lib/snapmark${PYTHONPATH:+:$PYTHONPATH}"
exec /usr/bin/python3 -m snapmark "$@"
EOF

# Desktop integration.
cp "data/${APP_ID}.desktop" "$PKG/usr/share/applications/${APP_ID}.desktop"
cp "data/${APP_ID}.metainfo.xml" "$PKG/usr/share/metainfo/${APP_ID}.metainfo.xml"
cp "data/icons/hicolor/scalable/apps/${APP_ID}.svg" "$PKG/usr/share/icons/hicolor/scalable/apps/"
cp "data/icons/hicolor/symbolic/apps/${APP_ID}-symbolic.svg" "$PKG/usr/share/icons/hicolor/symbolic/apps/"
[ -f LICENSE ] && cp LICENSE "$PKG/usr/share/doc/snapmark/copyright"

# Translations.
python3 packaging/compile_mo.py po/vi.po "$PKG/usr/share/locale/vi/LC_MESSAGES/snapmark.mo"

# Permissions: directories 0755, files 0644, launcher 0755.
find "$PKG" -type d -exec chmod 0755 {} +
find "$PKG" -type f -exec chmod 0644 {} +
chmod 0755 "$PKG/usr/bin/snapmark"

INSTALLED_KB="$(du -sk "$PKG" | cut -f1)"
cat > "$PKG/DEBIAN/control" <<EOF
Package: snapmark
Version: ${VERSION}
Section: graphics
Priority: optional
Architecture: all
Installed-Size: ${INSTALLED_KB}
Homepage: https://github.com/thai1995/snapmark
Maintainer: SnapMark contributors <snapmark@localhost>
Depends: python3 (>= 3.10), python3-gi, python3-gi-cairo, gir1.2-gtk-4.0, gir1.2-adw-1, gir1.2-gdkpixbuf-2.0, gir1.2-pango-1.0, xdg-desktop-portal, xdg-desktop-portal-gnome | xdg-desktop-portal-gtk
Recommends: gnome-shell-extension-appindicator, wl-clipboard
Description: Native screenshot and annotation tool for GNOME
 Press a shortcut, drag to select a region of the frozen screen, annotate it
 with a pen, lines, arrows, rectangles, a marker or text, then copy, save or
 print it. Works on Wayland through the desktop screenshot portal. Nothing is
 ever uploaded.
EOF
chmod 0644 "$PKG/DEBIAN/control"

echo "==> Building $OUT"
rm -f "$OUT"
dpkg-deb --root-owner-group --build "$PKG" "$OUT"

if command -v lintian >/dev/null 2>&1; then
  echo "==> lintian"
  lintian "$OUT" || true
else
  echo "(lintian not installed, skipping)"
fi
echo "Done: $OUT"
