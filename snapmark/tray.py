"""StatusNotifierItem tray icon with a dbusmenu, implemented directly over Gio D-Bus.

AyatanaAppIndicator is GTK3-only and cannot be used from a GTK4 process, so the
two small D-Bus interfaces are implemented by hand.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

from . import APP_ID, APP_NAME
from .i18n import _

SNI_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"
WATCHER_NAME = "org.kde.StatusNotifierWatcher"
WATCHER_PATH = "/StatusNotifierWatcher"

SNI_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="WindowId" type="i" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="OverlayIconName" type="s" access="read"/>
    <property name="OverlayIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="AttentionIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionMovieName" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <method name="ContextMenu"><arg type="i" name="x" direction="in"/><arg type="i" name="y" direction="in"/></method>
    <method name="Activate"><arg type="i" name="x" direction="in"/><arg type="i" name="y" direction="in"/></method>
    <method name="SecondaryActivate"><arg type="i" name="x" direction="in"/><arg type="i" name="y" direction="in"/></method>
    <method name="Scroll"><arg type="i" name="delta" direction="in"/><arg type="s" name="orientation" direction="in"/></method>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewStatus"><arg type="s" name="status"/></signal>
  </interface>
</node>
"""

MENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg type="i" name="parentId" direction="in"/>
      <arg type="i" name="recursionDepth" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="u" name="revision" direction="out"/>
      <arg type="(ia{sv}av)" name="layout" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="a(ia{sv})" name="properties" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="name" direction="in"/>
      <arg type="v" name="value" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="eventId" direction="in"/>
      <arg type="v" name="data" direction="in"/>
      <arg type="u" name="timestamp" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg type="a(isvu)" name="events" direction="in"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg type="i" name="id" direction="in"/>
      <arg type="b" name="needUpdate" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="ai" name="updatesNeeded" direction="out"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})" name="updatedProps"/>
      <arg type="a(ias)" name="removedProps"/>
    </signal>
    <signal name="LayoutUpdated">
      <arg type="u" name="revision"/>
      <arg type="i" name="parent"/>
    </signal>
    <signal name="ItemActivationRequested">
      <arg type="i" name="id"/>
      <arg type="u" name="timestamp"/>
    </signal>
  </interface>
</node>
"""


def icon_theme_path() -> str:
    """Directory holding our icons when running from a source checkout."""
    system = Path("/usr/share/icons/hicolor/scalable/apps") / f"{APP_ID}.svg"
    if system.exists():
        return ""
    local = Path(__file__).resolve().parent.parent / "data" / "icons"
    return str(local) if local.is_dir() else ""


def menu_items() -> List[Tuple[int, Optional[str], Optional[str]]]:
    """(id, label, app action) - label ``None`` means separator."""
    return [
        (1, _("Capture"), "capture"),
        (2, _("Save fullscreen"), "fullscreen-save"),
        (3, _("Copy fullscreen to clipboard"), "fullscreen-to-clipboard"),
        (4, None, None),
        (5, _("Open screenshots folder"), "open-screenshots-folder"),
        (6, _("Preferences"), "preferences"),
        (7, None, None),
        (8, _("Quit"), "quit"),
    ]


class TrayIcon:
    def __init__(self, app):
        self.app = app
        self.conn: Optional[Gio.DBusConnection] = None
        self.revision = 1
        self._bus_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self._owned = False
        self._watcher_present = False
        self._registered = False
        self._ids: List[int] = []
        self._theme_path = icon_theme_path()

    # ------------------------------------------------------------------
    def start(self) -> bool:
        try:
            self.conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            sni_info = Gio.DBusNodeInfo.new_for_xml(SNI_XML).interfaces[0]
            menu_info = Gio.DBusNodeInfo.new_for_xml(MENU_XML).interfaces[0]
            self._ids.append(
                self.conn.register_object(SNI_PATH, sni_info, self._on_sni_call, self._sni_property, None)
            )
            self._ids.append(
                self.conn.register_object(MENU_PATH, menu_info, self._on_menu_call, self._menu_property, None)
            )
        except GLib.Error:
            return False
        Gio.bus_own_name_on_connection(
            self.conn,
            self._bus_name,
            Gio.BusNameOwnerFlags.NONE,
            self._on_name_acquired,
            lambda *_a: None,
        )
        Gio.bus_watch_name_on_connection(
            self.conn,
            WATCHER_NAME,
            Gio.BusNameWatcherFlags.NONE,
            self._on_watcher_appeared,
            self._on_watcher_vanished,
        )
        return True

    def stop(self) -> None:
        if self.conn is None:
            return
        for reg_id in self._ids:
            self.conn.unregister_object(reg_id)
        self._ids.clear()

    # -- registration with the watcher -----------------------------------
    def _on_name_acquired(self, _conn, _name) -> None:
        self._owned = True
        self._try_register()

    def _on_watcher_appeared(self, _conn, _name, _owner) -> None:
        self._watcher_present = True
        self._registered = False
        self._try_register()

    def _on_watcher_vanished(self, _conn, _name) -> None:
        self._watcher_present = False
        self._registered = False

    def _try_register(self) -> None:
        if self._registered or not (self._owned and self._watcher_present) or self.conn is None:
            return
        self._registered = True
        self.conn.call(
            WATCHER_NAME,
            WATCHER_PATH,
            WATCHER_NAME,
            "RegisterStatusNotifierItem",
            GLib.Variant("(s)", (self._bus_name,)),
            None,
            Gio.DBusCallFlags.NONE,
            -1,
            None,
            lambda src, res: self._finish_register(src, res),
        )

    def _finish_register(self, source, result) -> None:
        try:
            source.call_finish(result)
        except GLib.Error:
            self._registered = False

    # -- StatusNotifierItem ----------------------------------------------
    def _sni_property(self, _conn, _sender, _path, _iface, name):
        props: Dict[str, GLib.Variant] = {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", APP_ID),
            "Title": GLib.Variant("s", APP_NAME),
            "Status": GLib.Variant("s", "Active"),
            "WindowId": GLib.Variant("i", 0),
            "IconName": GLib.Variant("s", f"{APP_ID}-symbolic"),
            "IconPixmap": GLib.Variant("a(iiay)", []),
            "OverlayIconName": GLib.Variant("s", ""),
            "OverlayIconPixmap": GLib.Variant("a(iiay)", []),
            "AttentionIconName": GLib.Variant("s", ""),
            "AttentionIconPixmap": GLib.Variant("a(iiay)", []),
            "AttentionMovieName": GLib.Variant("s", ""),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", ("", [], APP_NAME, "")),
            "IconThemePath": GLib.Variant("s", self._theme_path),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", MENU_PATH),
        }
        return props.get(name)

    def _on_sni_call(self, _conn, _sender, _path, _iface, method, _params, invocation) -> None:
        if method in ("Activate", "SecondaryActivate"):
            self._activate("capture")
        invocation.return_value(None)

    def _activate(self, action: str) -> None:
        GLib.idle_add(self._run_action, action)

    def _run_action(self, action: str) -> bool:
        self.app.activate_action(action, None)
        return False

    # -- dbusmenu --------------------------------------------------------
    def _menu_property(self, _conn, _sender, _path, _iface, name):
        return {
            "Version": GLib.Variant("u", 3),
            "TextDirection": GLib.Variant("s", "ltr"),
            "Status": GLib.Variant("s", "normal"),
            "IconThemePath": GLib.Variant("as", []),
        }.get(name)

    @staticmethod
    def _props_for(item_id: int, label: Optional[str]) -> Dict[str, GLib.Variant]:
        if label is None:
            return {"type": GLib.Variant("s", "separator")}
        return {"label": GLib.Variant("s", label), "enabled": GLib.Variant("b", True), "visible": GLib.Variant("b", True)}

    def _child_variant(self, item_id: int, label: Optional[str]) -> GLib.Variant:
        return GLib.Variant("(ia{sv}av)", (item_id, self._props_for(item_id, label), []))

    def _layout(self, parent: int):
        items = menu_items()
        if parent == 0:
            root_props = {"children-display": GLib.Variant("s", "submenu")}
            children = [self._child_variant(i, label) for i, label, _a in items]
            return (0, root_props, children)
        for item_id, label, _action in items:
            if item_id == parent:
                return (item_id, self._props_for(item_id, label), [])
        return (parent, {}, [])

    def _on_menu_call(self, _conn, _sender, _path, _iface, method, params, invocation) -> None:
        if method == "GetLayout":
            parent = params.unpack()[0]
            invocation.return_value(GLib.Variant("(u(ia{sv}av))", (self.revision, self._layout(parent))))
        elif method == "GetGroupProperties":
            ids = params.unpack()[0]
            items = {i: label for i, label, _a in menu_items()}
            result = [(i, self._props_for(i, items[i])) for i in (ids or list(items)) if i in items]
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (result,)))
        elif method == "GetProperty":
            item_id, name = params.unpack()
            items = {i: label for i, label, _a in menu_items()}
            props = self._props_for(item_id, items.get(item_id))
            if name in props:
                invocation.return_value(GLib.Variant("(v)", (props[name],)))
            else:
                invocation.return_dbus_error("org.freedesktop.DBus.Error.InvalidArgs", "No such property")
        elif method == "Event":
            item_id, event_id, _data, _ts = params.unpack()
            if event_id == "clicked":
                for i, _label, action in menu_items():
                    if i == item_id and action:
                        self._activate(action)
            invocation.return_value(None)
        elif method == "EventGroup":
            for item_id, event_id, _data, _ts in params.unpack()[0]:
                if event_id == "clicked":
                    for i, _label, action in menu_items():
                        if i == item_id and action:
                            self._activate(action)
            invocation.return_value(GLib.Variant("(ai)", ([],)))
        elif method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
        elif method == "AboutToShowGroup":
            invocation.return_value(GLib.Variant("(aiai)", ([], [])))
        else:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)

    def refresh_labels(self) -> None:
        """Re-emit the menu layout after the UI language changed."""
        if self.conn is None:
            return
        self.revision += 1
        self.conn.emit_signal(
            None,
            MENU_PATH,
            "com.canonical.dbusmenu",
            "LayoutUpdated",
            GLib.Variant("(ui)", (self.revision, 0)),
        )
