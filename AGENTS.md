# SmartCore-LLM-Proxy — Agent Guide & Recent Updates

## Project Overview
SmartCore Studio (`SmartCore-LLM-Proxy`) is a local-first, self-hosted LLM gateway and AI Studio workspace built with:
- **Backend (`scripts/`)**: Python 3.12, FastAPI, LiteLLM / built-in gateway routing with automatic retries, cooldowns, fallback pools, Free Engine, and local GGUF inference.
- **Frontend (`app/`)**: React, TypeScript, Vite, Tailwind CSS (full RTL/Arabic & LTR/English support).
- **Browser Extension (`extension/`)**: Chrome/Edge MV3 Side Panel Companion (`page_companion.js`, `sidepanel.js`), Web Chat Bridge (`bridge_content.js`, `background.js`), and site detection (`site_detection.js`).
- **Tests (`tests/`, `app/tests/`)**: Python `unittest` suite (`python -m unittest discover -s tests -v`), Vitest frontend suite (`npm --prefix app test`), Node extension JS tests (`node --test tests/test_extension_js.mjs`), and Chromium UI RTL/LTR verification (`python tests/check_chat_ui.py`).

## Key Architecture & Modules
- `scripts/studio_api.py` & `scripts/studio_*_routes.py`: Modular FastAPI routers for chat, admin, bridge, browser, computer-use, media, workspace, MCP, and skills endpoints.
- `scripts/studio_gateway_api.py`: Built-in OpenAI-compatible gateway and SSE response adapter.
- `scripts/chat_engine.py`, `scripts/chat_store.py`, `scripts/chat_targets.py`: Modular SQLite chat persistence, model target/catalog resolution, and multi-provider streaming engine.
- `scripts/free_engine.py`, `scripts/free_catalog.py`, `scripts/free_public.py`, `scripts/local_inference.py`, `scripts/key_health.py`: Strict $0 Free Engine routing, local `llama-server` Qwen3 1.7B inference, and Key Vault health diagnostics.
- `scripts/mcp_*.py` & `scripts/skills.py`: MCP server/tool client + approvals and Skills registry (`use_skill`).
- `scripts/agent_loop.py`, `scripts/agent_protocol.py`: Shared composable multi-step tool loop, balanced JSON directive parser, and SSRF-hardened browser research (`web_fetch`, `browser_open`).
- `scripts/workspace_agent.py`, `scripts/workspace_files.py`, `scripts/workspace_actions.py`: Local workspace sandbox agent with non-blocking scans/searches, path traversal/symlink protection, secret blocking, approval-gated mutations (`write_file`, `edit_file`, `run_command`), and bounded tool loops.
- `scripts/command_runner.py`: Streaming subprocess runner with live stdout/stderr output, bounded head/tail capture, timeouts, and cancellation.
- `scripts/browser_agent.py`, `scripts/browser_session.py`, `scripts/browser_paths.py`, `scripts/computer_*.py`: Isolated Playwright browser automation with wire-level SSRF guards and local OS / screen-capture agent.
- `scripts/web_bridge.py`, `scripts/bridge_diagnostics.py`, `scripts/bridge_transports.py`, `scripts/bridge_adapters.py`: Persistent web-chat bridge, site selectors (`error_selectors`), bounded `[diag: ...]` diagnostics, webhook delivery, and extension WebSocket coordinator.
- `app/src/App.tsx`, `app/src/components/layout/`, `app/src/components/ChatView.tsx`, `app/src/components/chat/`: Code-split lazy views, visibility-aware sequenced polling (`useStudioController`), shared LIFO `Modal` + `useEscapeLayer`, and modular chat/workspace UI (`useChatSession`).
- `app/src/components/Markdown.tsx`: Safe Markdown renderer with mixed RTL/LTR (`dir="auto"`) support.

## Development & Verification Commands
- **Run Python unit tests**:
  ```bash
  python -m unittest discover -s tests -v
  ```
- **Run Frontend unit & DOM tests**:
  ```bash
  npm --prefix app test
  ```
- **Build Frontend (TypeScript + Vite)**:
  ```bash
  npm --prefix app run build
  ```
- **Check Extension JS Syntax & Unit Tests**:
  ```bash
  node --test tests/test_extension_js.mjs
  node --check extension/background.js
  node --check extension/bridge_content.js
  node --check extension/page_companion.js
  node --check extension/sidepanel.js
  node --check extension/site_detection.js
  ```
- **Run Live Chromium UI Smoke Check (RTL & LTR)**:
  ```bash
  python tests/check_chat_ui.py
  ```
- **Validate Proxy Config**:
  ```bash
  python scripts/check_config.py config.yaml --check-versions
  ```

## Coding Conventions
- Keep workspace security strict: never bypass `SENSITIVE_DIR_NAMES`, `SENSITIVE_BASENAMES`, `SENSITIVE_SUFFIXES`, or `is_relative_to(root)` in `scripts/workspace_files.py` (re-exported by `scripts/workspace_agent.py`).
- Every mutating workspace action (`write_file`, `edit_file`, `run_command`) requires explicit user approval.
- Preserve RTL/LTR parity in UI components (use logical properties like `start-0`, `border-e`, `dir="auto"`, and `rtl:-scale-x-100` for directional icons).

## Latest Updates Log (December 2026 — v2.0.2)
1. **CI Completeness, Bundle Code-Splitting & Frontend/Extension Tests**:
   - Enabled full Playwright Chromium execution with zero-skip enforcement across all 38 `unittest` classes plus live RTL/LTR UI checks (`tests/check_chat_ui.py`) in GitHub Actions `studio-tests`.
   - Split frontend views via `React.lazy` + Rollup `manualChunks` (`< 100 kB` main entry), unified `Modal` + LIFO `useEscapeLayer`, modularized `App.tsx` (`components/layout/`) and `ChatView.tsx` (`components/chat/useChatSession.ts`), and added automated `Vitest` UI/hook tests plus `node:test` extension tests.
2. **Backend Modularization & Composable SSRF-Hardened Agents**:
   - Split `chat_engine.py` into `chat_store.py`, `chat_targets.py`, and slim streaming orchestration; split `web_bridge.py` into `bridge_diagnostics.py` and `bridge_transports.py`.
   - Extracted shared `scripts/agent_loop.py` enabling simultaneous `use_browser`, `workspace_root`, `computer_use`, `skills`, and `mcp` composition with WHATWG/NAT64 IP filtering, pinned-IP DNS-rebinding protection, and isolated wire-level Playwright route enforcement.
   - Added Web Bridge `error_selectors`, bounded `[diag: ...]` error diagnostics, and live Streamable HTTP MCP test coverage.
3. **Verification**:
   - Python full suite: `148 tests` ran (`OK`, zero skipped across 38 suites, plus `PyYAML`-only validation passing).
   - Frontend & extension tests: `npm --prefix app test` (`9 tests passed`), `node --test tests/test_extension_js.mjs` (`5 tests passed`), `npm --prefix app run build` (`OK`, zero warnings), and `tests/check_chat_ui.py` (`rtl OK`, `ltr OK`).
