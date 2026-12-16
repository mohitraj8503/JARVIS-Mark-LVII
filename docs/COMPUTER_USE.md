# Open-Source "Skydive-Style" Computer Control — Audit & License Check

| Repository | License | Windows Support | Decision | Rationale |
|---|---|---|---|---|
| `walidboulanouar/freefall` | MIT | Python `src/freefall` portable; `app/` is macOS Swift | **Port (Python ideas)** | Clean streamed one-command-per-line grammar, safety gate, decision model, MCP tools, six-clocks JSONL, Esc-twice stop. Mac Swift app skipped. |
| `saadkamal/opensky` | MIT | Yes (Electron/Node) | **Ideas only** | Useful patterns for Gemini Live 1fps screen streaming, Windows input/DPI/elevation notes, and latency budgeting. Do not embed Electron. |
| `github.com/topics/skydive` | Mixed / often unlicensed | Mostly macOS Swift/Rust | **Ideas only / Skip** | No code copied from unlicensed repos. |
| `simular-ai/agent-s` | Apache-2.0 | Yes | **Optional backend** | Good multi-step grounding; heavier dependency footprint. |
| `bytedance/UI-TARS-desktop` | Apache-2.0 | Yes | **Optional grounding** | Local VLM grounding via Ollama/vLLM. |
| `microsoft/UFO` | MIT | Windows-only | **Optional Windows backend** | Strong UIA-first Windows control. |
| `trycua/cua` | MIT | Yes (VM/native) | **Skip for core** | VM-oriented; overkill for direct desktop control. |

## Security Review
- No telemetry calls, no unauthenticated HTTP/MCP listeners (MCP binds to `127.0.0.1` with bearer token), no `eval`/`exec` of model output, and no hard-coded keys.
- `dry-run` is the default mode; `drive` mode requires explicit opt-in in Settings.
