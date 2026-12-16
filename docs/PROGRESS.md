# JARVIS `fix/windows-agent-v2` Progress Log

- **Phase 0 (Audit)**: Completed `docs/AUDIT.md` on branch `fix/windows-agent-v2`. Flagged `LICENSE` (`CC BY-NC 4.0` is not OSI-approved for SignPath). Verified 39/39 unit tests pass.
- **Phase 1 (Windows Signing, MSI & Release)**: Added `installer/jarvis.wxs` (WiX v4 per-user MSI), pluggable `SIGNING_MODE` + portable `.zip` + `actions/attest-build-provenance@v2` in `.github/workflows/release.yml`, plus `docs/SIGNING.md` and `docs/INSTALL_WINDOWS.md`.
