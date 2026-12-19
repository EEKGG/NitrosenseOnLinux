#!/usr/bin/env python3
"""Bind the physical Acer Nitro (N) key to toggle NitroSense on KDE Plasma 6."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Support running directly from the repo before pip install.
_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC_DIR = _REPO_ROOT / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from nitrosense.client.shortcuts import (  # noqa: E402
    DEFAULT_NITRO_SHORTCUT,
    ensure_user_desktop_files,
    qt_key_event_to_kde_shortcut,
    save_kde_shortcut,
)


def detect_key_with_qt() -> str | None:
    """Open a minimal PySide6 prompt so the user can press their physical Nitro key."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget
    except ImportError:
        return None

    result: dict[str, str | None] = {"key": None}
    app = QApplication(sys.argv[:1])
    win = QWidget()
    win.setWindowTitle("Nitro Key Detection")
    win.setMinimumSize(400, 140)
    lay = QVBoxLayout(win)
    lbl = QLabel("Press the Nitro (N) key on your keyboard...\n(Esc to cancel)")
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lay.addWidget(lbl)

    def _on_key(event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            win.close()
            return
        if event.key() in (Qt.Key.Key_unknown, 0):
            lbl.setText(
                f"This key is not mapped in Linux yet (nativeScanCode={event.nativeScanCode()}).\n"
                "Run 'sudo ./scripts/install.sh' first and try again."
            )
            return
        shortcut = qt_key_event_to_kde_shortcut(event.key(), event.modifiers())
        if shortcut is None:
            return
        result["key"] = shortcut
        win.close()

    win.keyPressEvent = _on_key  # type: ignore[method-assign]
    win.show()
    app.exec()
    return result["key"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Configure physical Nitro (N) key shortcut on KDE Plasma 6")
    parser.add_argument("--key", default="", help="Explicit Qt/KDE key sequence (e.g. 'Launch (1)', 'F15')")
    parser.add_argument("--detect", action="store_true", help="Interactively capture the Nitro key press")
    parser.add_argument("--no-autostart", action="store_true", help="Do not create tray autostart entry")
    args = parser.parse_args()

    shortcut = args.key.strip()
    if args.detect and not shortcut:
        detected = detect_key_with_qt()
        if not detected:
            ensure_user_desktop_files(repo_root=_REPO_ROOT, autostart=not args.no_autostart)
            print("Shortcut capture cancelled.", file=sys.stderr)
            return 1
        shortcut = detected
    if not shortcut:
        shortcut = DEFAULT_NITRO_SHORTCUT

    ok, msg = save_kde_shortcut(shortcut, repo_root=_REPO_ROOT, autostart=not args.no_autostart)
    stream = sys.stdout if ok else sys.stderr
    print(msg, file=stream)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
