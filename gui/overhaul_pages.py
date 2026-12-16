"""gui/overhaul_pages.py — Unified, token-driven Settings pages for JARVIS."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.research_queue import ResearchQueue
from core.skills import SkillRegistry
from core.supervisor import SubagentSupervisor
from ui_kit.design_system import Card, KeyField, StatusChip, StyledComboBox


def _header(title: str, subtitle: str) -> QVBoxLayout:
    lay = QVBoxLayout()
    t = QLabel(title)
    t.setObjectName("PageTitle")
    s = QLabel(subtitle)
    s.setObjectName("HelperText")
    lay.addWidget(t)
    lay.addWidget(s)
    return lay


class AIEnginePage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.addLayout(_header("AI Engine & Models", "Choose which AI models JARVIS uses, and in what order"))

        self.prefer_sarvam = QCheckBox("Prefer Sarvam AI (sarvam-105b) for Hindi / Indian languages")
        self.prefer_sarvam.setChecked(True)
        root.addWidget(self.prefer_sarvam)

        self.cards: dict[str, KeyField] = {}
        for pid, label, model in [
            ("gemini", "Google Gemini", "gemini-2.5-flash"),
            ("sarvam", "Sarvam AI (dashboard.sarvam.ai)", "sarvam-105b"),
            ("ollama", "Local (Ollama / LM Studio)", "llama3.2"),
            ("openai", "OpenAI-Compatible", "gpt-4o-mini"),
            ("openrouter", "OpenRouter", "openrouter/auto"),
        ]:
            card = Card(label)
            top = QHBoxLayout()
            top.addWidget(StatusChip("Not configured"))
            cb = StyledComboBox()
            cb.addItems([model])
            top.addWidget(cb)
            card.lay.addLayout(top)
            kf = KeyField(has_saved=False)
            self.cards[pid] = kf
            card.lay.addWidget(kf)
            root.addWidget(card)
        root.addStretch(1)


class SkillsPage(QWidget):
    def __init__(self, registry: SkillRegistry | None = None, parent=None) -> None:
        super().__init__(parent)
        self.registry = registry or SkillRegistry()
        root = QVBoxLayout(self)
        root.addLayout(_header("Skills", "Installed capabilities, permissions, and GitHub skill installer"))

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search skills...")
        root.addWidget(self.search)

        self.list_widget = QListWidget()
        for name, sk in self.registry.skills.items():
            perms = ", ".join(sk.required_permissions) or "none"
            self.list_widget.addItem(f"{name} v{sk.version} — {sk.description} [perms: {perms}]")
        root.addWidget(self.list_widget)

        inst_row = QHBoxLayout()
        self.url_in = QLineEdit()
        self.url_in.setPlaceholderText("https://github.com/owner/skill-repo")
        self.install_btn = QPushButton("Install from GitHub URL")
        self.install_btn.setObjectName("PrimaryButton")
        self.approved_cb = QCheckBox("I reviewed manifest & permissions")
        inst_row.addWidget(self.url_in, 1)
        inst_row.addWidget(self.approved_cb)
        inst_row.addWidget(self.install_btn)
        root.addLayout(inst_row)

        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("HelperText")
        root.addWidget(self.status_lbl)
        self.install_btn.clicked.connect(self._on_install)

    def _on_install(self) -> None:
        if not self.approved_cb.isChecked():
            self.status_lbl.setText("Blocked: explicit approval required before installing third-party skills.")
            return
        url = self.url_in.text().strip()
        self.status_lbl.setText(f"Ready to fetch & pin commit for {url}" if url else "Enter a GitHub URL.")


class ComputerControlPage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.addLayout(_header("Computer Control", "Skydive-style voice & screen agent (Esc twice within 1s stops all)"))
        card = Card("Execution Mode & Safety")
        self.mode_cb = StyledComboBox()
        self.mode_cb.addItems(["dry-run", "background", "drive"])
        card.lay.addWidget(self.mode_cb)
        card.lay.addWidget(QLabel("Stop Hotkey: Esc twice within 1s  •  User input pauses Drive mode"))
        root.addWidget(card)
        root.addStretch(1)


class ResearchPage(QWidget):
    def __init__(self, queue: ResearchQueue | None = None, parent=None) -> None:
        super().__init__(parent)
        self.queue = queue or ResearchQueue()
        root = QVBoxLayout(self)
        root.addLayout(_header("Research", "Independent, re-entrant research queue with source verification"))
        self.topic_in = QLineEdit()
        self.topic_in.setPlaceholderText("Enter research topic...")
        root.addWidget(self.topic_in)
        self.history_list = QListWidget()
        root.addWidget(self.history_list)


class AgentsPage(QWidget):
    def __init__(self, supervisor: SubagentSupervisor | None = None, parent=None) -> None:
        super().__init__(parent)
        self.supervisor = supervisor or SubagentSupervisor()
        root = QVBoxLayout(self)
        root.addLayout(_header("Agents & Status", "Live supervised sub-agent tasks and states"))
        self.agent_list = QListWidget()
        for aid, st in self.supervisor.states.items():
            self.agent_list.addItem(f"{aid}: {st}")
        root.addWidget(self.agent_list)
