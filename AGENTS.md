# SmartCore-LLM-Proxy — Agent Guide & Recent Updates

## Project Overview
SmartCore Studio (`SmartCore-LLM-Proxy`) is a local-first, self-hosted LLM gateway and AI Studio workspace built with:
- **Backend (`scripts/`)**: Python 3.12, FastAPI, LiteLLM / built-in gateway routing with automatic retries, cooldowns, fallback pools, Free Engine, and local GGUF inference.
- **Frontend (`app/`)**: React, TypeScript, Vite, Tailwind CSS (full RTL/Arabic & LTR/English support).
- **Browser Extension (`extension/`)**: Chrome/Edge MV3 Side Panel Companion (`page_companion.js`, `sidepanel.js`), Web Chat Bridge (`bridge_content.js`, `background.js`), and site detection (`site_detection.js`).
- **Tests (`tests/`)**: `unittest` suite (`python -m unittest discover -s tests -v`).

## Key Architecture & Modules
- `scripts/studio_api.py` & `scripts/studio_*_routes.py`: Modular FastAPI routers for chat, admin, bridge, browser, computer-use, media, workspace, MCP, and skills endpoints.
- `scripts/studio_gateway_api.py`: Built-in OpenAI-compatible gateway and SSE response adapter.
- `scripts/free_engine.py`, `scripts/free_catalog.py`, `scripts/free_public.py`, `scripts/local_inference.py`, `scripts/key_health.py`: Strict $0 Free Engine routing, local `llama-server` Qwen3 1.7B inference, and Key Vault health diagnostics.
- `scripts/mcp_*.py` & `scripts/skills.py`: MCP server/tool client + approvals and Skills registry (`use_skill`).
- `scripts/workspace_agent.py`, `scripts/workspace_files.py`, `scripts/workspace_actions.py`: Local workspace sandbox agent with non-blocking scans/searches, path traversal/symlink protection, secret blocking, approval-gated mutations (`write_file`, `edit_file`, `run_command`), and bounded tool loops.
- `scripts/agent_protocol.py`: Shared balanced JSON directive parser and tool schema formatter.
- `scripts/command_runner.py`: Streaming subprocess runner with live stdout/stderr output, bounded head/tail capture, timeouts, and cancellation.
- `scripts/browser_agent.py` & `scripts/computer_*.py`: Playwright browser automation and local OS / screen-capture agent.
- `scripts/web_bridge.py` & `scripts/bridge_adapters.py`: Persistent web-chat bridge, site selectors, human-gate detection, and extension WebSocket coordinator.
- `app/src/components/ChatView.tsx`: Main chat, workspace explorer, live command output, and approval workflow UI.
- `app/src/components/Markdown.tsx`: Safe Markdown renderer with mixed RTL/LTR (`dir="auto"`) support.

## Development & Verification Commands
- **Run Python unit tests**:
  ```bash
  python -m unittest discover -s tests -v
  ```
- **Build Frontend (TypeScript + Vite)**:
  ```bash
  npm --prefix app run build
  ```
- **Validate Proxy Config**:
  ```bash
  python scripts/check_config.py config.yaml --check-versions
  ```
- **Check Extension JS Syntax**:
  ```bash
  node --check extension/background.js
  node --check extension/bridge_content.js
  node --check extension/page_companion.js
  node --check extension/sidepanel.js
  node --check extension/site_detection.js
  ```

## Coding Conventions
- Keep workspace security strict: never bypass `SENSITIVE_DIR_NAMES`, `SENSITIVE_BASENAMES`, `SENSITIVE_SUFFIXES`, or `is_relative_to(root)` in `scripts/workspace_files.py` (re-exported by `scripts/workspace_agent.py`).
- Every mutating workspace action (`write_file`, `edit_file`, `run_command`) requires explicit user approval.
- Preserve RTL/LTR parity in UI components (use logical properties like `start-0`, `border-e`, `dir="auto"`, and `rtl:-scale-x-100` for directional icons).

## Latest Updates Log (December 2026 — v2.0.1)
1. **Free Engine, Local Qwen3 1.7B, Key Health, Skills & MCP**:
   - Added price-capped SmartCore Free routing (`scripts/free_engine.py`, AI Council, optional Kilo/AI Horde), bundled local `llama-server` Qwen3 1.7B inference (`scripts/local_inference.py`), Key Vault probes (`scripts/key_health.py`), Skills (`scripts/skills.py`), and MCP server/tool approvals (`scripts/mcp_*.py`).
2. **Modularization & Removed Electron Wrapper**:
   - Split workspace, computer-use, browser, bridge, and UI views into focused modules; removed the legacy `desktop/` Electron wrapper.
3. **v2.0.1 Bridge & Non-blocking Workspace Reliability**:
   - Added ChatGPT per-turn tracking + complete JSON wait, DeepSeek/generic adapter fixes, background tab `bridge_tick` wakeups, and `asyncio.to_thread` workspace scan/search with `compact` local mode.
4. **Verification**:
   - Python unit tests: `118 tests` ran (`OK`, zero skipped/failed).
   - Frontend production build (`npm --prefix app run build`): passed cleanly with zero TypeScript/Vite errors.
