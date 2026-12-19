"""KDE Plasma 6 global shortcut helpers for launching/toggling NitroSense."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

# Acer Nitro AN515-46 NitroSense button maps to KEY_PROG1 via hwdb -> Launch (1) in Qt/KDE.
DEFAULT_NITRO_SHORTCUT = "Launch (1)"
DESKTOP_FILENAME = "nitrosense.desktop"
APP_DISPLAY_NAME = "NitroSense"
COMPONENT_DBUS_PATH = "/component/nitrosense_desktop"

_LONE_MODIFIER_KEYS = {
    0x01000020,  # Key_Shift
    0x01000021,  # Key_Control
    0x01000022,  # Key_Meta
    0x01000023,  # Key_Alt
    0x01001103,  # Key_AltGr
    0x01000024,  # Key_CapsLock
    0x01000025,  # Key_NumLock
    0x01000026,  # Key_ScrollLock
}


def qt_key_event_to_kde_shortcut(key: int, modifiers: object) -> str | None:
    """Convert a Qt key + modifiers into a portable KDE/Qt shortcut string.

    Returns ``None`` for lone modifier presses or unmapped unknown keys.
    """
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeySequence

    key_int = int(key)
    if key_int in (0, int(Qt.Key.Key_unknown)) or key_int in _LONE_MODIFIER_KEYS:
        return None

    mods = Qt.KeyboardModifier(modifiers)
    parts: list[str] = []
    if mods & Qt.KeyboardModifier.MetaModifier:
        parts.append("Meta")
    if mods & Qt.KeyboardModifier.ControlModifier:
        parts.append("Ctrl")
    if mods & Qt.KeyboardModifier.AltModifier:
        parts.append("Alt")
    if mods & Qt.KeyboardModifier.ShiftModifier:
        parts.append("Shift")

    key_text = QKeySequence(Qt.Key(key_int)).toString(QKeySequence.SequenceFormat.PortableText).strip()
    if not key_text:
        return None
    parts.append(key_text)
    return "+".join(parts)


def shortcut_to_qt_key_int(shortcut: str) -> int | None:
    """Convert a portable Qt/KDE shortcut string (e.g. ``'Launch (1)'``) to combined Qt key int."""
    from PySide6.QtGui import QKeySequence

    cleaned = shortcut.strip()
    if not cleaned:
        return None
    seq = QKeySequence(cleaned)
    if seq.isEmpty():
        return None
    combined = int(seq[0].toCombined())
    return combined if combined != 0 else None


def _register_with_kglobalaccel_dbus(key_int: int) -> tuple[bool, str]:
    """Register and activate ``nitrosense.desktop`` ``_launch`` live in kwin_wayland's kglobalaccel."""
    busctl = shutil.which("busctl")
    if busctl is None:
        return False, "busctl not found"

    action_id = [DESKTOP_FILENAME, "_launch", APP_DISPLAY_NAME, APP_DISPLAY_NAME]

    # 1. Register component & action
    p_reg = subprocess.run(
        [
            busctl,
            "--user",
            "call",
            "org.kde.kglobalaccel",
            "/kglobalaccel",
            "org.kde.KGlobalAccel",
            "doRegister",
            "as",
            "4",
            *action_id,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if p_reg.returncode != 0:
        return False, (p_reg.stderr or p_reg.stdout or "doRegister failed").strip()

    # 2. Set shortcut with flags SetPresent (2) | NoAutoloading (4) = 6
    p_set = subprocess.run(
        [
            busctl,
            "--user",
            "call",
            "org.kde.kglobalaccel",
            "/kglobalaccel",
            "org.kde.KGlobalAccel",
            "setShortcut",
            "asaiu",
            "4",
            *action_id,
            "1",
            str(key_int),
            "6",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if p_set.returncode != 0:
        return False, (p_set.stderr or p_set.stdout or "setShortcut failed").strip()

    # 3. Also call setForeignShortcut so kglobalaccel updates the active key grab immediately
    p_foreign = subprocess.run(
        [
            busctl,
            "--user",
            "call",
            "org.kde.kglobalaccel",
            "/kglobalaccel",
            "org.kde.KGlobalAccel",
            "setForeignShortcut",
            "asai",
            "4",
            *action_id,
            "1",
            str(key_int),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if p_foreign.returncode != 0:
        return False, (p_foreign.stderr or p_foreign.stdout or "setForeignShortcut failed").strip()

    # 4. Verify component is active inside kwin_wayland
    p_active = subprocess.run(
        [
            busctl,
            "--user",
            "call",
            "org.kde.kglobalaccel",
            COMPONENT_DBUS_PATH,
            "org.kde.kglobalaccel.Component",
            "isActive",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if p_active.returncode == 0 and "true" in p_active.stdout.lower():
        return True, "active"
    return False, f"isActive check failed: {(p_active.stdout or p_active.stderr).strip()}"


def ensure_user_desktop_files(
    repo_root: Path | None = None,
    autostart: bool = True,
    home_dir: Path | None = None,
) -> Path:
    """Create ``~/.local/share/applications/nitrosense.desktop`` (and optional autostart entry)."""
    home = home_dir or Path.home()
    apps_dir = home / ".local" / "share" / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    desktop_dst = apps_dir / DESKTOP_FILENAME

    ui_exec = shutil.which("nitrosense-ui")
    if ui_exec:
        exec_cmd = f"{ui_exec} --toggle"
    elif repo_root is not None:
        exec_cmd = f"env PYTHONPATH={repo_root / 'src'} {sys.executable} -m nitrosense.ui.app --toggle"
    else:
        exec_cmd = "nitrosense-ui --toggle"

    desktop_dst.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=NitroSense\n"
        "Comment=Acer Nitro fan control, power plans, and live monitoring\n"
        f"Exec={exec_cmd}\n"
        "Icon=nitrosense\n"
        "Terminal=false\n"
        "Categories=System;Utility;HardwareSettings;\n"
        "StartupWMClass=nitrosense\n"
        "StartupNotify=false\n"
        "X-KDE-GlobalAccel-CommandShortcut=true\n",
        encoding="utf-8",
    )

    if repo_root is not None:
        icon_src = repo_root / "packaging" / "icons" / "nitrosense.svg"
        if icon_src.exists():
            icon_dst = home / ".local" / "share" / "icons" / "hicolor" / "scalable" / "apps" / "nitrosense.svg"
            icon_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(icon_src, icon_dst)

    if autostart:
        auto_dir = home / ".config" / "autostart"
        auto_dir.mkdir(parents=True, exist_ok=True)
        auto_exec = exec_cmd.replace("--toggle", "--minimized")
        (auto_dir / "nitrosense-autostart.desktop").write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=NitroSense (System Tray)\n"
            f"Exec={auto_exec}\n"
            "Icon=nitrosense\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n",
            encoding="utf-8",
        )

    return desktop_dst


def read_kde_shortcut(config_path: Path | None = None) -> str:
    """Read the currently registered KDE Plasma 6 shortcut for ``nitrosense.desktop``."""
    target = config_path or (Path.home() / ".config" / "kglobalshortcutsrc")
    if not target.exists():
        return ""
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""

    in_section = False
    for raw in lines:
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            in_section = line == f"[services][{DESKTOP_FILENAME}]"
            continue
        if in_section and line.startswith("_launch="):
            value = line.split("=", 1)[1].strip()
            if value and value.lower() != "none":
                return value
    return ""


def save_kde_shortcut(
    shortcut: str,
    repo_root: Path | None = None,
    autostart: bool = True,
) -> tuple[bool, str]:
    """Register ``nitrosense.desktop`` global shortcut live in KDE Plasma 6 Wayland.

    1. Ensures ``~/.local/share/applications/nitrosense.desktop`` exists.
    2. Rebuilds KDE service cache (``kbuildsycoca6 --noincremental``).
    3. Writes ``[services][nitrosense.desktop] _launch=<shortcut>`` to ``kglobalshortcutsrc``
       for persistence across logins and cleans up any stale Plasma 5 group.
    4. Registers and activates the shortcut live inside ``kwin_wayland`` via
       ``org.kde.KGlobalAccel`` D-Bus so it works immediately without logging out.
    """
    shortcut = shortcut.strip()
    if not shortcut:
        return False, "Invalid shortcut."

    desktop_dst = ensure_user_desktop_files(repo_root=repo_root, autostart=autostart)

    kbuild = shutil.which("kbuildsycoca6")
    if kbuild:
        subprocess.run([kbuild, "--noincremental"], capture_output=True, check=False)

    kw = shutil.which("kwriteconfig6")
    if kw is None:
        return False, f"kwriteconfig6 not found. Desktop entry ready: {desktop_dst}"

    # Remove stale Plasma 5 section keys if present
    for stale_key in ("_launch", "_k_friendly_name"):
        subprocess.run(
            [
                kw,
                "--file",
                "kglobalshortcutsrc",
                "--group",
                DESKTOP_FILENAME,
                "--key",
                stale_key,
                "--delete",
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    # Write Plasma 6 global shortcut under [services][nitrosense.desktop]
    proc = subprocess.run(
        [
            kw,
            "--file",
            "kglobalshortcutsrc",
            "--group",
            "services",
            "--group",
            DESKTOP_FILENAME,
            "--key",
            "_launch",
            shortcut,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "kwriteconfig6 error").strip()
        return False, err

    key_int = shortcut_to_qt_key_int(shortcut)
    if key_int is not None:
        ok_dbus, detail = _register_with_kglobalaccel_dbus(key_int)
        if not ok_dbus:
            return False, f"Shortcut saved to disk, but kglobalaccel could not activate it live: {detail}"

    return True, f"Saved: {shortcut} — pressing this key now toggles NitroSense."
