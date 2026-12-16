"""gui/onboarding_v2.py — First-run onboarding: Choose Sarvam AI, Google Gemini, or Ollama."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui_kit.design_system import Card, KeyField, StatusChip


class ChooseAIOnboardingPage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)

        title = QLabel("Choose your AI")
        title.setObjectName("PageTitle")
        sub = QLabel("Pick Sarvam AI (great for Hindi/Indian languages), Google Gemini, or local Ollama.")
        sub.setObjectName("HelperText")
        root.addWidget(title)
        root.addWidget(sub)

        self.prefer_sarvam = QCheckBox("Prefer Sarvam AI (sarvam-105b) for Hindi / Indian languages")
        self.prefer_sarvam.setChecked(True)
        root.addWidget(self.prefer_sarvam)

        self.sarvam_card = Card("Sarvam AI (dashboard.sarvam.ai • sarvam-105b)")
        self.sarvam_status = StatusChip("Not configured")
        self.sarvam_key = KeyField(has_saved=False)
        self.sarvam_card.lay.addWidget(self.sarvam_status)
        self.sarvam_card.lay.addWidget(self.sarvam_key)
        root.addWidget(self.sarvam_card)

        self.gemini_card = Card("Google Gemini (aistudio.google.com/apikey)")
        self.gemini_status = StatusChip("Not configured")
        self.gemini_key = KeyField(has_saved=False)
        self.gemini_card.lay.addWidget(self.gemini_status)
        self.gemini_card.lay.addWidget(self.gemini_key)
        root.addWidget(self.gemini_card)

        btn_row = QHBoxLayout()
        self.try_btn = QPushButton("Try a command (label Hello)")
        self.try_btn.setObjectName("PrimaryButton")
        self.skip_btn = QPushButton("Skip for now")
        self.skip_btn.setObjectName("SecondaryButton")
        btn_row.addWidget(self.try_btn)
        btn_row.addWidget(self.skip_btn)
        root.addLayout(btn_row)

        self.feedback = QLabel("")
        self.feedback.setObjectName("HelperText")
        root.addWidget(self.feedback)
        self.try_btn.clicked.connect(lambda: self.feedback.setText("Overlay label 'Hello' ready (dry-run)."))
        self.skip_btn.clicked.connect(lambda: self.feedback.setText("Skipped: cloud AI features require an API key."))
        root.addStretch(1)
