# JARVIS v0.7.0-rc1 — Windows Laptop Manual QA Checklist

1. Download `JARVIS-0.7.0.msi` (or `JARVIS-0.7.0-Setup.exe`) and `SHA256SUMS.txt` from the `v0.7.0-rc1` pre-release.
2. Verify SHA-256: `Get-FileHash .\JARVIS-0.7.0.msi -Algorithm SHA256`.
3. Install per-user without admin (`asInvoker`); confirm Start Menu shortcut & icon appear.
4. Launch JARVIS: confirm no console window flashes and no UAC prompt appears.
5. Complete **Choose your AI** onboarding (test Sarvam AI `sarvam-105b` and/or Google Gemini).
6. Run `python scripts/diagnose_whatsapp.py` and test opening WhatsApp + sending a verified message.
7. Run a `computer_control` dry-run (`label Hello`) and verify `Esc` twice within 1s stops execution.
8. Test clean uninstall (no leftovers in `%LOCALAPPDATA%\Programs\Jarvis`).
