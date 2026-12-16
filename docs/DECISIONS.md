# Architectural Decisions (`fix/windows-agent-v2`)

1. **License & SignPath**: `LICENSE` is `CC BY-NC 4.0` (not OSI-approved). Kept untouched; flagged for owner decision before SignPath application.
2. **Pluggable Signing**: Controlled via `SIGNING_MODE` (`pfx`, `signpath`, `msix`, `none`) in `.github/workflows/release.yml` so no code changes are needed when credentials are added.
3. **Platform Layer**: Unified `core/platform/` (`WindowsPlatform`, `LinuxPlatform`) with graceful Wayland fallbacks.
4. **Sarvam AI**: Uses `https://api.sarvam.ai/v1/chat/completions` with `api-subscription-key` and `sarvam-105b`.
5. **Re-entrant Research**: Isolated `ResearchJob` instances in `core/research_queue.py` eliminate shared mutable state across consecutive runs.
