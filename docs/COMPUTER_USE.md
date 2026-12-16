# Open-Source Computer-Use Backends Evaluation

| Backend | License | Windows Support | Scope | Integration Effort |
|---|---|---|---|---|
| **UI-TARS (ByteDance)** | Apache-2.0 | Yes (Desktop + local VLM via Ollama/vLLM) | Full OS | Low–Medium |
| **Agent S3 (simular-ai/agent-s)** | Apache-2.0 | Yes | Full OS | Medium |
| **Microsoft UFO** | MIT | Windows-only | Full OS (UIA-first) | Medium |
| **Cua (computer-server)** | MIT | Yes (VM/native) | Full OS | Medium–High |
| **Browser Use** | MIT | Yes (Playwright) | Browser only | Low |
| **Skyvern** | AGPL-3.0 | Yes | Browser only | Medium |
| **OpenAdapt** | MIT | Yes | Full OS | Medium |

**Selected Architecture:** Pluggable `ComputerUseBackend` in `core/computer_use.py` defaulting to `core/platform/` + vision grounding (local UI-TARS via Ollama or cloud Gemini/Sarvam vision), with `Ctrl+Alt+Esc` emergency stop and per-session action budget.
