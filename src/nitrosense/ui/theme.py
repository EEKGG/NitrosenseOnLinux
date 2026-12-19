"""NitroSense dark metallic + crimson Qt stylesheet and palette constants."""

BG_ROOT = "#0a0b0d"
BG_PANEL = "#121418"
BG_PANEL_ALT = "#16181d"
BG_HEADER = "#0e0f13"
BORDER_SUBTLE = "#2b2f38"
BORDER_STRONG = "#3f4450"
ACCENT_RED = "#e61c2e"
ACCENT_RED_BRIGHT = "#ff2d3e"
ACCENT_RED_SOFT = "rgba(230, 28, 46, 0.16)"
TEXT_PRIMARY = "#f1f2f5"
TEXT_SECONDARY = "#a6abb7"
TEXT_MUTED = "#6d7380"
TEMP_COLOR = "#e84a2a"
LOAD_COLOR = "#e8923a"
OK_GREEN = "#2ecc71"
WARN_AMBER = "#f39c12"

APP_STYLESHEET = f"""
QWidget {{
    color: {TEXT_PRIMARY};
    font-family: "Noto Sans", "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}}

QMainWindow, QDialog {{
    background-color: {BG_ROOT};
}}

QFrame#HeaderBar {{
    background-color: {BG_HEADER};
    border-bottom: 1px solid {BORDER_SUBTLE};
}}

QFrame#NitroCard {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 6px;
}}

QFrame#CardHeaderStrip {{
    background-color: #1c1f26;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    border-bottom: 1px solid {BORDER_SUBTLE};
}}

QLabel#CardTitle {{
    color: {TEXT_PRIMARY};
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.4px;
}}

QLabel#BrandWordmark {{
    color: #d8dce3;
    font-size: 20px;
    font-weight: 800;
    font-style: italic;
    letter-spacing: -0.5px;
}}

QLabel#AppTitle {{
    color: #c7ccd6;
    font-size: 18px;
    font-weight: 600;
    letter-spacing: 7px;
}}

QPushButton#HeaderIconBtn {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    color: {TEXT_SECONDARY};
    padding: 4px;
    min-width: 30px;
    min-height: 28px;
}}

QPushButton#HeaderIconBtn:hover {{
    background-color: #1f232b;
    border-color: {BORDER_SUBTLE};
    color: {TEXT_PRIMARY};
}}

QPushButton#HeaderSettingsBtn {{
    background-color: #16181e;
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 5px;
    color: {TEXT_SECONDARY};
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
    min-height: 20px;
}}

QPushButton#HeaderSettingsBtn:hover {{
    background-color: #1e222b;
    border-color: {ACCENT_RED_BRIGHT};
    color: {TEXT_PRIMARY};
}}

QPushButton#CaptureBtnActive {{
    background-color: rgba(230, 28, 46, 0.22);
    border: 1px solid {ACCENT_RED_BRIGHT};
    border-radius: 4px;
    color: #ffffff;
    padding: 7px 14px;
    font-weight: 700;
}}

QPushButton#ModeBtn {{
    background-color: #15171c;
    border: 1px solid #262a33;
    border-left: 3px solid transparent;
    border-radius: 4px;
    color: {TEXT_SECONDARY};
    text-align: left;
    padding: 9px 14px;
    font-size: 13px;
    font-weight: 600;
}}

QPushButton#ModeBtn:hover {{
    background-color: #1b1e25;
    border-color: {BORDER_STRONG};
    color: {TEXT_PRIMARY};
}}

QPushButton#ModeBtn:checked {{
    background-color: rgba(230, 28, 46, 0.14);
    border: 1px solid rgba(230, 28, 46, 0.55);
    border-left: 3px solid {ACCENT_RED_BRIGHT};
    color: {ACCENT_RED_BRIGHT};
}}

QPushButton#TabBtn {{
    background-color: #14161b;
    border: 1px solid {BORDER_SUBTLE};
    color: {TEXT_SECONDARY};
    padding: 7px 10px;
    font-weight: 600;
    font-size: 12px;
}}

QPushButton#TabBtn:hover {{
    color: {TEXT_PRIMARY};
    background-color: #1b1e26;
}}

QPushButton#TabBtn:checked {{
    background-color: #242831;
    border-bottom: 2px solid {ACCENT_RED_BRIGHT};
    color: {TEXT_PRIMARY};
}}

QPushButton#MiniTabBtn {{
    background-color: #14161b;
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 3px;
    color: {TEXT_SECONDARY};
    padding: 3px 10px;
    font-weight: 600;
    font-size: 11px;
}}

QPushButton#MiniTabBtn:hover:!disabled {{
    color: {TEXT_PRIMARY};
    background-color: #1f232c;
}}

QPushButton#MiniTabBtn:checked {{
    background-color: rgba(230, 28, 46, 0.18);
    border-color: {ACCENT_RED_BRIGHT};
    color: {ACCENT_RED_BRIGHT};
}}

QPushButton#MiniTabBtn:disabled {{
    color: {TEXT_MUTED};
    background-color: #111317;
    border-color: #20232b;
}}

QPushButton#PowerBtn {{
    background-color: #15171c;
    border: 1px solid #262a33;
    border-left: 3px solid transparent;
    border-radius: 4px;
    color: {TEXT_SECONDARY};
    text-align: left;
    padding: 10px 14px;
    font-size: 13px;
    font-weight: 600;
}}

QPushButton#PowerBtn:hover {{
    background-color: #1b1e25;
    border-color: {BORDER_STRONG};
    color: {TEXT_PRIMARY};
}}

QPushButton#PowerBtn:checked {{
    background-color: rgba(230, 28, 46, 0.14);
    border: 1px solid rgba(230, 28, 46, 0.5);
    border-left: 3px solid {ACCENT_RED_BRIGHT};
    color: {ACCENT_RED_BRIGHT};
}}

QFrame#CustomDrawer {{
    background-color: #0f1115;
    border: 1px solid #272b34;
    border-radius: 5px;
}}

QSlider::groove:horizontal {{
    border: none;
    height: 6px;
    background: #262a33;
    border-radius: 3px;
}}

QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #a6111e, stop:1 {ACCENT_RED_BRIGHT});
    border-radius: 3px;
}}

QSlider::handle:horizontal {{
    background: #f3f4f6;
    border: 2px solid {ACCENT_RED_BRIGHT};
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 9px;
}}

QSlider::handle:horizontal:hover {{
    background: #ffffff;
    border-color: #ff5a67;
}}

QFrame#StatusBanner {{
    background-color: rgba(243, 156, 18, 0.12);
    border: 1px solid rgba(243, 156, 18, 0.45);
    border-radius: 4px;
}}

QLabel#GuardBadge {{
    background-color: rgba(243, 156, 18, 0.18);
    border: 1px solid rgba(243, 156, 18, 0.6);
    border-radius: 4px;
    color: #f9c767;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 700;
}}

QPushButton#PrimaryBtn {{
    background-color: {ACCENT_RED};
    border: 1px solid {ACCENT_RED_BRIGHT};
    border-radius: 4px;
    color: #ffffff;
    padding: 7px 16px;
    font-weight: 700;
}}

QPushButton#PrimaryBtn:hover {{
    background-color: {ACCENT_RED_BRIGHT};
}}

QPushButton#SecondaryBtn {{
    background-color: #1c1f26;
    border: 1px solid {BORDER_STRONG};
    border-radius: 4px;
    color: {TEXT_PRIMARY};
    padding: 7px 14px;
    font-weight: 600;
}}

QPushButton#SecondaryBtn:hover {{
    background-color: #252933;
}}

QSpinBox {{
    background-color: #171a20;
    border: 1px solid {BORDER_STRONG};
    border-radius: 4px;
    padding: 4px 8px;
    color: {TEXT_PRIMARY};
    min-width: 88px;
}}

QSpinBox::up-button, QSpinBox::down-button {{
    background-color: #232732;
    border: 1px solid {BORDER_SUBTLE};
    width: 18px;
}}

QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: #2f3442;
}}

QToolTip {{
    background-color: #1c1f26;
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_STRONG};
    padding: 5px 8px;
}}
"""
