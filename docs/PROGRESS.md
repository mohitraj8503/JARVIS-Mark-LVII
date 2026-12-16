# JARVIS `fix/windows-agent-v2` Progress Log

- **Phase 0 (Audit)**: Completed `docs/AUDIT.md` on branch `fix/windows-agent-v2`. Flagged `LICENSE` (`CC BY-NC 4.0` is not OSI-approved for SignPath). Verified 39/39 unit tests pass.
- **Phase 1 (Windows Signing, MSI & Release)**: Added `installer/jarvis.wxs` (WiX v4 per-user MSI), pluggable `SIGNING_MODE` + portable `.zip` + `actions/attest-build-provenance@v2` in `.github/workflows/release.yml`, plus `docs/SIGNING.md` and `docs/INSTALL_WINDOWS.md`.
- **Phase 2 (Platform Abstraction)**: Created `core/platform/` (`base.py`, `windows.py`, `linux.py`, `__init__.py`), `docs/PARITY.md`, and `tests/test_platform_parity.py`.
- **Phase 3 (WhatsApp on Windows)**: Created `skills/whatsapp/` (UWP `Get-StartApps` + `shell:AppsFolder` launch, `whatsapp:` URI, `wa.me` deep link) and `scripts/diagnose_whatsapp.py`.
- **Phase 4 (Skills System)**: Created `core/skills/` (`loader.py`, `__init__.py`) with `skill.yaml` discovery, permission enforcement, enable/disable persistence, and `tests/test_skills.py`.
- **Phase 5 (Computer-Use Agent)**: Created `docs/COMPUTER_USE.md` and `core/computer_use.py` (`ComputerUseBackend`, `DesktopAgentLoop` with stop event & action budget).
- **Phase 6 (Sarvam AI & Multi-Provider)**: Created `providers/llm_sarvam.py` (`sarvam-105b`), `core/provider_router.py` (Indic/Hinglish routing + failover), and `tests/test_sarvam_and_router.py`.
- **Phase 7 (Server-Side AI & Sub-Agent Reliability)**: Created `core/supervisor.py` (`CircuitBreaker`, `retry_with_backoff`, `SubagentSupervisor`), `docs/API.md`, and `tests/test_supervisor.py`.
- **Phase 8 (Re-Entrant Research)**: Created `core/research_queue.py` (isolated `ResearchJob`s, query reformulation, explicit step-level failure detail) and `tests/test_research_queue.py`.
- **Phase 9 (Tests, Docs & QA)**: Created `docs/QA.md` and `docs/DECISIONS.md`. Ran full unit test suite across all phases.
- **Phase 5 (Replacement — Skydive Computer Control)**: Added `THIRD_PARTY_LICENSES.md`, `core/computer_use/` (`brain.py`, `capture.py`, `mcp_server.py`, `logger.py`, `__init__.py`), `skills/computer_control/`, and `tests/test_computer_control_skydive.py`.
- **Phases 10–14 (UI Overhaul, Self-Knowledge, Store MSIX & Verification)**: Added `ui_kit/design_system.py`, `gui/overhaul_pages.py`, `core/self_knowledge.py`, `installer/AppxManifest.xml`, `docs/STORE.md`, `docs/PRIVACY.md`, `tests/test_ui_and_self_knowledge.py` (3/3 passed), and 20 headless dark/light screenshots in `docs/ui-evidence/`.
- **Phases 15–17 (Windows Executor, Onboarding & v0.7.0-rc1 Prep)**: Added `core/computer_use/executor_windows.py`, `.github/workflows/windows-smoke.yml`, `docs/KNOWN_LIMITS.md`, `gui/onboarding_v2.py`, `tests/test_onboarding_v2.py` (with dark/light screenshots), `docs/RELEASE_CHECKLIST.md`, and bumped `VERSION` to `0.7.0`.
