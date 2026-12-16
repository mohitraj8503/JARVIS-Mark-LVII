"""ui_kit/design_system.py — Design tokens, dark/light themes, QSS, and reusable components."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

TOKENS = {
    "type": {"page_title": 24, "section_title": 16, "label": 13, "helper": 12},
    "space": {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24},
    "radius": {"sm": 6, "md": 10, "lg": 14},
    "dark": {
        "bg": "#0B0F17",
        "surface": "#131A26",
        "border": "#243044",
        "text": "#F1F5F9",
        "muted": "#94A3B8",
        "accent": "#38BDF8",
        "success": "#22C55E",
        "warning": "#F59E0B",
        "error": "#EF4444",
        "neutral": "#64748B",
    },
    "light": {
        "bg": "#F8FAFC",
        "surface": "#FFFFFF",
        "border": "#CBD5E1",
        "text": "#0F172A",
        "muted": "#475569",
        "accent": "#0284C7",
        "success": "#16A34A",
        "warning": "#D97706",
        "error": "#DC2626",
        "neutral": "#64748B",
    },
}


def build_qss(theme_name: str = "dark") -> str:
    t = TOKENS["light" if theme_name == "light" else "dark"]
    return f"""
    QWidget {{
        background-color: {t['bg']};
        color: {t['text']};
        font-size: {TOKENS['type']['label']}px;
    }}
    QFrame#Card {{
        background-color: {t['surface']};
        border: 1px solid {t['border']};
        border-radius: {TOKENS['radius']['md']}px;
    }}
    QLabel#PageTitle {{ font-size: {TOKENS['type']['page_title']}px; font-weight: 700; }}
    QLabel#SectionTitle {{ font-size: {TOKENS['type']['section_title']}px; font-weight: 600; }}
    QLabel#HelperText {{ font-size: {TOKENS['type']['helper']}px; color: {t['muted']}; }}
    QLineEdit {{
        background-color: {t['surface']};
        border: 1px solid {t['border']};
        border-radius: {TOKENS['radius']['sm']}px;
        padding: 6px 10px;
    }}
    QLineEdit:focus {{ border: 1px solid {t['accent']}; }}
    QPushButton#PrimaryButton {{
        background-color: {t['accent']};
        color: #FFFFFF;
        border: none;
        border-radius: {TOKENS['radius']['sm']}px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QPushButton#SecondaryButton {{
        background-color: {t['surface']};
        border: 1px solid {t['border']};
        border-radius: {TOKENS['radius']['sm']}px;
        padding: 7px 14px;
    }}
    QPushButton#DangerButton {{
        background-color: {t['error']};
        color: #FFFFFF;
        border: none;
        border-radius: {TOKENS['radius']['sm']}px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QComboBox {{
        background-color: {t['surface']};
        border: 1px solid {t['border']};
        border-radius: {TOKENS['radius']['sm']}px;
        padding: 5px 10px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {t['surface']};
        color: {t['text']};
        selection-background-color: {t['accent']};
        border: 1px solid {t['border']};
    }}
    """


class Card(QFrame):
    def __init__(self, title: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 14, 16, 14)
        self.lay.setSpacing(8)
        if title:
            lbl = QLabel(title)
            lbl.setObjectName("SectionTitle")
            self.lay.addWidget(lbl)


class StatusChip(QLabel):
    ICONS = {"Connected": "●", "Not configured": "○", "Error": "▲", "Needs attention": "◆"}

    def __init__(self, state: str = "Not configured", parent=None) -> None:
        super().__init__(parent)
        self.set_state(state)

    def set_state(self, state: str) -> None:
        icon = self.ICONS.get(state, "○")
        self.setText(f"{icon} {state}")


class KeyField(QWidget):
    """Masked key input: never reveals a saved key; supports Replace & Remove."""

    saved = pyqtSignal(str)
    removed = pyqtSignal()

    def __init__(self, has_saved: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._has_saved = has_saved
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self.input = QLineEdit()
        self.input.setEchoMode(QLineEdit.EchoMode.Password)
        self.show_btn = QPushButton("Show")
        self.show_btn.setObjectName("SecondaryButton")
        self.save_btn = QPushButton("Save Key")
        self.save_btn.setObjectName("PrimaryButton")
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.setObjectName("DangerButton")

        lay.addWidget(self.input, 1)
        lay.addWidget(self.show_btn)
        lay.addWidget(self.save_btn)
        lay.addWidget(self.remove_btn)

        self.show_btn.clicked.connect(self._toggle_show)
        self.save_btn.clicked.connect(self._on_save)
        self.remove_btn.clicked.connect(self._on_remove)
        self._sync_ui()

    def _sync_ui(self) -> None:
        if self._has_saved:
            self.input.clear()
            self.input.setPlaceholderText("Saved (encrypted)")
            self.input.setReadOnly(True)
            self.show_btn.setEnabled(False)
            self.save_btn.setText("Replace")
            self.remove_btn.setVisible(True)
        else:
            self.input.setPlaceholderText("Paste API key...")
            self.input.setReadOnly(False)
            self.show_btn.setEnabled(True)
            self.save_btn.setText("Save Key")
            self.remove_btn.setVisible(False)

    def _toggle_show(self) -> None:
        if self._has_saved:
            return
        is_pw = self.input.echoMode() == QLineEdit.EchoMode.Password
        self.input.setEchoMode(QLineEdit.EchoMode.Normal if is_pw else QLineEdit.EchoMode.Password)
        self.show_btn.setText("Hide" if is_pw else "Show")

    def _on_save(self) -> None:
        if self._has_saved:
            self._has_saved = False
            self._sync_ui()
            return
        val = self.input.text().strip()
        if val:
            self._has_saved = True
            self._sync_ui()
            self.saved.emit(val)

    def _on_remove(self) -> None:
        self._has_saved = False
        self._sync_ui()
        self.removed.emit()


class StyledComboBox(QComboBox):
    pass
