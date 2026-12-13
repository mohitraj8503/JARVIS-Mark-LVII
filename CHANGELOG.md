# Changelog

All notable changes to **Mark-LVII-Jarvis** are documented in this file.

## [0.6.7] — 2026-12-13

### Fixed
- Auto-update now finishes on Windows: a small helper waits for JARVIS to close,
  runs the installer silently, and starts the new version again. Before this
  change the installer started while `Jarvis.exe` was open and could not
  replace its own files.
- Auto-update on Debian and Ubuntu: the release also offers the `.deb`. JARVIS
  downloads it, checks SHA-256, and installs it with `pkexec dpkg -i`.

### Added
- Startup auto-update obeys the Settings switches: `auto_check`, `auto_download`
  and `auto_install`. The last result is saved in `updater_state.json`.
- Settings, Software Updates: a Download & install button, so the update does
  not need a typed command.

### Changed
- The release pipeline is one workflow again. The duplicate `Windows Release`
  workflow failed on every tag because it required code-signing secrets, so it
  is removed. `JARVIS Cross-Platform Release` builds Windows, Debian and macOS
  assets and publishes them with `SHA256SUMS.txt`.

## [Unreleased]

### Added
- `docs/STATUS.md`: Evidence-based capability audit and prioritized roadmap.
- `docs/OFFLINE_MODEL.md`: Feasibility study, hardware matrix, and Ollama integration guide.
- `docs/ARCHITECTURE.md`: System architecture and module layout documentation.
- `core/reliability.py`: retry with backoff, circuit breaker and failure log, wired into the one-shot provider request and described in `docs/RELIABILITY.md`.
- `llms.txt`: Structured project summary for AI crawlers and agents.
- Community & governance files: `CITATION.cff`, `CONTRIBUTING.md`, `SECURITY.md`, `.github/` issue and PR templates.
- Integrated upstream PR #167 (Gesture Studio: `core/gesture_engine.py`, `plugins/gesture_studio.py`).
- Integrated upstream PR #169 (Default startup briefing to off).
- Integrated upstream PR #147 (Fixed `.gitignore` patterns).
- Integrated upstream PR #116 (UTF-8 stdout/stderr and `pip-system-certs` for Windows).
- Integrated upstream PR #89 (Fixed `setup.py` `UnicodeEncodeError` on Windows consoles).

### Changed
- Rewrote `README.md` with accurate setup, architecture diagram, and upstream attribution.
