# JARVIS Mark LVII — Master Engineering Audit

**Branch:** `fix/windows-agent-v2`  
**Base Version:** `0.6.5`  
**License Note:** `LICENSE` is currently **CC BY-NC 4.0** (non-commercial). This is **not** an OSI-approved license, which blocks free **SignPath Foundation** OSS code signing until the owner switches to an OSI-approved license (e.g., MIT/Apache-2.0/GPL-3.0).

---

## Problem-by-Problem Root Cause Analysis

### A. Windows SmartScreen / Certificate / "Unknown Publisher" Warning
- **Symptom:** Windows Defender SmartScreen shows "Windows protected your PC — Unknown Publisher" when running `JARVIS-Setup.exe` or `Jarvis.exe`.
- **Root Cause:** `.github/workflows/release.yml` currently skips Authenticode signing when `WINDOWS_SIGN_*` secrets are absent, and `jarvis.spec` / `installer/jarvis.iss` only produce an unsigned Inno Setup `.exe` (no WiX MSI, no MSIX Store package, no `actions/attest-build-provenance`).
- **Planned Fix:** Implement pluggable `SIGNING_MODE` (`signpath` / `pfx` / `msix` / `none`) in `.github/workflows/release.yml`, add WiX v4 MSI + portable `.zip` + `SHA256SUMS.txt` + build provenance, and document SmartScreen/Store submission in `docs/SIGNING.md` and `docs/INSTALL_WINDOWS.md`.
- **Risk:** Even with a valid OV certificate, SmartScreen reputation takes time to build; Azure Artifact Signing is unavailable to individual developers in India.

### B. WhatsApp Automation Broken on Windows
- **Symptom:** JARVIS cannot reliably see, open, or send messages in WhatsApp Desktop on Windows.
- **Root Cause:** WhatsApp on Windows is a Microsoft Store UWP/WebView2 app (`shell:AppsFolder\...`), not a traditional `.exe`; `core/appidentity.py` / `plugins/whatsapp.py` lack `Get-StartApps` AppUserModelID launch, per-monitor DPI awareness, UIPI elevation checks, and post-send UIA/vision verification.
- **Planned Fix:** Build `skills/whatsapp/` with `explorer.exe shell:AppsFolder\<AppUserModelID>` + `whatsapp://` URI fallback, DPI awareness, focus verification, post-send verification, and `scripts/diagnose_whatsapp.py`.
- **Risk:** UWP WebView2 UIA trees vary across WhatsApp Desktop updates; WhatsApp Web fallback is required.

### C. No Skills System (Hard-Coded Capabilities)
- **Symptom:** Capabilities are split across `actions/` and `plugins/` with no unified manifest, permission model, or HUD management.
- **Root Cause:** `core/action_loader.py` and `core/plugin_loader.py` load flat Python files without `skill.yaml`, permission sandboxing, or GitHub URL installation.
- **Planned Fix:** Implement `core/skills/` (`skill.yaml` loader, registry, permission checks, commit-pinned GitHub installer) and a **Skills** tab in `gui/modern_shell.py`.
- **Risk:** Existing `actions/` and `plugins/` must remain backward-compatible during migration.

### D. No Real "Control My Whole Computer" Agent Loop
- **Symptom:** `actions/computer_control.py` executes one-off clicks/keys without an observe → plan → act → verify loop or global stop hotkey.
- **Root Cause:** No `ComputerUseBackend` abstraction, no action budget/logging, and no HUD indicator + emergency stop hotkey.
- **Planned Fix:** Evaluate open-source backends in `docs/COMPUTER_USE.md`, implement `ComputerUseBackend` with observe→plan→act→verify loop, HUD indicator, and `Ctrl+Alt+Esc` stop hotkey.
- **Risk:** Blind pixel grounding without UIA/vision verification can misclick across DPI-scaled monitors.

### E. Only Gemini API Key Supported; Sarvam AI Missing
- **Symptom:** `memory/config_manager.py` and Settings UI center on Gemini; Sarvam AI (`sarvam-105b`) is not a first-class provider with failover or Hindi/Indian-language routing.
- **Root Cause:** `providers/` lacks a dedicated Sarvam AI client using `https://api.sarvam.ai/v1/chat/completions` (`api-subscription-key`) and Settings UI lacks Sarvam key test + priority failover.
- **Planned Fix:** Add `providers/llm_sarvam.py`, Settings UI key management + "Test key", encrypted storage, and automatic failover/language routing.
- **Risk:** Sarvam model names/endpoints must be verified against `docs.sarvam.ai`.

### F. Windows and Linux Features Have Diverged
- **Symptom:** OS-specific calls (`win32gui`, `os.startfile`, `xdg-open`, `xdotool`) are scattered across `actions/` and `core/`.
- **Root Cause:** `core/platform_adapter.py` exists for basic URL/app/notify/dirs, but `core/platform/` does not yet unify window listing, focus, screenshot, input, clipboard, autostart, and process control.
- **Planned Fix:** Create `core/platform/` (`base.py`, `windows.py`, `linux.py`) and `docs/PARITY.md`.
- **Risk:** Linux Wayland restricts synthetic input/capture without portals; must degrade gracefully.

### G. Server-Side AI Integration & Sub-Agent Spawning Unreliable
- **Symptom:** API calls fail on transient timeouts/rate limits, and sub-agents lack supervision, concurrency limits, or orphan cleanup.
- **Root Cause:** `core/llm_client.py` / `core/tasks/` lack a unified circuit breaker, exponential backoff with jitter, and supervised sub-agent lifecycle.
- **Planned Fix:** Add central provider client with retry/backoff/circuit breaker and a supervised sub-agent spawner with structured `{ok, output, evidence, error}` results.
- **Risk:** Event-loop blocking if sync requests run on the asyncio voice thread.

### H. Research: Consecutive Tasks Fail ("No Research Found")
- **Symptom:** Running consecutive research tasks fails or returns "No Research Found" even when results exist.
- **Root Cause:** `core/tasks/research.py` / `plugins/research_agent.py` share mutable state or treat rate-limited/empty parses as zero results without query reformulation.
- **Planned Fix:** Make research jobs re-entrant with unique job IDs, isolated state, multi-query retry/reformulation, and explicit step-level failure reporting.
- **Risk:** Search provider rate limits require backoff and fallback providers.
