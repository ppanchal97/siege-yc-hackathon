## Project Overview

Siege is a standalone adversarial security agent — "Cursor for cybersecurity." Users paste a URL, and 10 attack agents (4 browser + 6 terminal) launch simultaneously in a swarm to probe for vulnerabilities. No orchestrator — agents coordinate organically through shared Supermemory. Everything streams live to a dashboard: a 2x2 browser grid with screenshots, event log, shared memory panel, and vulnerability findings.

---

## Architecture

```
                         ┌─────────────────┐
                         │  React Frontend  │
                         │  (Vite, port 5174)│
                         └────────┬─────────┘
                                  │ WebSocket + REST
                         ┌────────┴─────────┐
                         │  FastAPI Backend  │
                         │  (port 8001)      │
                         └──┬───────┬───────┬┘
                            │       │       │
           ┌────────────────┘       │       └──────────────────┐
           │                        │                          │
    ┌──────┴───────┐  ┌─────────────┴──────────┐       ┌──────┴─────────┐
    │ Screenshot   │  │  ClaudeSDKClient ×10   │       │  Supermemory   │
    │ Service      │  │  4 browser + 6 terminal│       │  (shared facts)│
    │ (Playwright) │  └──┬──┬──┬──┬────────────┘       └────────────────┘
    └──────┬───────┘     │  │  │  │
           │             │  │  │  │  Chrome DevTools MCP (×4 browser agents)
    ┌──────┴──┬──────┬───┴──┴──┴──┴──┐
    │Chrome   │Chrome │Chrome  │Chrome│
    │:9300    │:9301  │:9302   │:9303 │
    └─────────┴──────┴────────┴──────┘
```

### Swarm Model
- **No orchestrator.** All agents launch simultaneously with predefined attack chains.
- **Browser agents** (4): Chrome DevTools MCP + Siege tools. No Bash access.
- **Terminal agents** (6): Bash (curl/python3/jq) + Siege tools. No browser.
- Coordination via Supermemory: agents `write_memory` discoveries and `read_memory` to learn from each other.
- Agent IDs: `browser-1..4`, `terminal-1..6`

---

## Structure

```
siege/
  CLAUDE.md              # This file
  spec.md                # Hackathon product spec
  backend/
    pyproject.toml       # Python deps (uv)
    siege/
      __init__.py
      main.py            # FastAPI app, WebSocket, routes, static serving
      config.py          # Pydantic Settings (env vars)
      run_manager.py     # Full lifecycle coordinator (phases, cleanup)
      attack_agent.py    # Dual-mode agent: browser or terminal (×10 parallel)
      attack_chains.py   # Predefined BROWSER_CHAINS (4) + TERMINAL_CHAINS (6)
      browser_pool.py    # Launch/shutdown Chromium subprocesses, CDP readiness
      screenshot_service.py  # Playwright CDP → poll → base64 → broadcast
      memory.py          # AsyncSupermemory wrapper (init, add, search, cleanup)
      memory_tools.py    # @tool + create_sdk_mcp_server for agents
      prompts.py         # BROWSER_AGENT_PROMPT + TERMINAL_AGENT_PROMPT
      events.py          # SiegeEvent dataclass + EventType enum
      findings.py        # Severity enum + Finding dataclass
      ws_manager.py      # Flat WebSocket manager (broadcast to all)
      utils.py           # Shared: OAuth token, env builder, truncation, stderr
  frontend/
    index.html
    package.json         # React 19, Tailwind v4, Lucide, Vite 7
    vite.config.ts       # Proxy /api→:8001, /ws→ws://:8001
    src/
      main.tsx           # Entry point
      App.tsx             # Root — wires hooks to Dashboard
      styles.css          # Tailwind v4 + CSS variables (dark cybersecurity theme)
      types.ts            # TS interfaces matching backend events
      hooks/
        useWebSocket.ts   # useReducer — dispatches all event types to SiegeState
        useSiegeRun.ts    # POST /api/run trigger with error handling
      components/
        Dashboard.tsx     # Layout: top bar, 2×2 grid + panel, event log
        TargetInput.tsx   # URL input + ATTACK button
        BrowserGrid.tsx   # 2×2 grid of BrowserCards (browser-1..4)
        BrowserCard.tsx   # Screenshot + label + status dot + vuln badge
        OrchestratorPanel.tsx  # Phase, agent status, findings, memory
        EventLog.tsx      # Auto-scrolling timestamped action log
```

---

## Package Managers
- Backend: `uv` (never pip/conda)
- Frontend: `pnpm` (never npm/yarn)

## Commands
- Backend: `cd siege/backend && uv run uvicorn siege.main:app --port 8001 --reload`
- Frontend dev: `cd siege/frontend && pnpm dev` (port 5174, proxied to backend)
- Frontend build: `cd siege/frontend && pnpm build` (output to `frontend/dist/`, served by FastAPI)
- Install Playwright browsers: `cd siege/backend && uv run playwright install chromium`

## Ports
- **8001** — FastAPI backend (REST + WebSocket)
- **5174** — Vite dev server (proxies to backend)
- **9300–9303** — Chrome CDP debugging ports (4 browsers, configurable via `base_debug_port`)

---

## Tech Stack

### Backend
- **Python 3.12** + **FastAPI** + **uvicorn**
- **Claude Agent SDK**: `ClaudeSDKClient`, `ClaudeAgentOptions`, `@tool`, `create_sdk_mcp_server`, `StreamEvent` (from `claude_agent_sdk.types`)
- **Supermemory**: `AsyncSupermemory` for shared agent memory (container tag: `siege:{run_id}`)
- **Playwright**: Chromium launch (executable path) + async CDP screenshot polling
- **Chrome DevTools MCP**: `npx @anthropic-ai/chrome-devtools-mcp@latest --browserUrl=http://localhost:{port}`

### Frontend
- **React 19** + **TypeScript 5** + **Vite 7**
- **Tailwind CSS v4** via `@tailwindcss/vite`
- **Lucide React** icons
- State: `useReducer` for WebSocket events, `useState` for API calls (no TanStack Query/Zustand)

---

## Key Patterns

### Authentication
OAuth token flow — no Anthropic API key. `OAUTH_TOKENS` env var → `get_oauth_token()` extracts first token → set as `CLAUDE_CODE_OAUTH_TOKEN` in env dict → passed to `ClaudeAgentOptions(env=env)`. Pattern matches `server/app/execution/fleet_engine.py`.

### Agent Environment
`build_agent_env()` in `utils.py`: strips `VIRTUAL_ENV` from PATH (so SDK subprocess uses system Python), sets `MAX_THINKING_TOKENS=31999`, sets `CLAUDE_CODE_OAUTH_TOKEN`. Used by all attack agents.

### Two Agent Types
```python
class AttackAgent:
    def __init__(self, agent_id, run_id, chain, target_url, debug_port=None):
        # debug_port=None → terminal agent (Bash allowed, no browser)
        # debug_port=int  → browser agent (Chrome DevTools MCP, Bash disallowed)
```

Browser agents get `mcp_servers={"browser": cdp_server, "siege": siege_tools}` with `disallowed_tools=[..., "Bash"]`.
Terminal agents get `mcp_servers={"siege": siege_tools}` — Bash is allowed by omission.

### Attack Chains
Predefined in `attack_chains.py`:
- **BROWSER_CHAINS** (4): Page Exploration, XSS & Injection, Auth Flow, Client-Side Audit
- **TERMINAL_CHAINS** (6): JS Bundle Analysis, RLS Testing, Auth API Exploitation, Edge Function Probing, Storage Bucket Attacks, IDOR & Rate Limiting

### Stream Handling
Text deltas: buffered, broadcast at 50ms throttle intervals.
Thinking deltas: accumulated per content block, broadcast once on `content_block_stop`.
Tool calls: broadcast immediately.

### WebSocket Event Types
10 event types flow from backend to frontend:
- `screenshot` — base64 JPEG per browser agent
- `tool_call` — agent tool invocations (browser, memory, bash, vuln reporting)
- `agent_text` — text deltas (throttled)
- `agent_thinking` — thinking deltas (accumulated per block, truncated to 2000 chars)
- `vulnerability_found` — confirmed vulnerability with severity
- `memory_write` — fact stored to Supermemory
- `memory_read` — fact search performed
- `plan_generated` — (unused in swarm model, kept for compatibility)
- `agent_status` — agent lifecycle (idle/running/complete/error)
- `run_status` — run phase changes

### MCP Tools (Per Agent)
Browser agents get two MCP servers:
1. **`browser`** — Chrome DevTools MCP (external process, `npx`)
2. **`siege`** — In-process MCP via `create_sdk_mcp_server` with 3 tools

Terminal agents get one MCP server:
1. **`siege`** — same 3 tools: `write_memory`, `read_memory`, `report_vulnerability`

Plus Bash access (not in disallowed list).

### Run Lifecycle
1. `POST /api/run` → `RunManager.start_run()` (rejects if run already active)
2. Launch 4 Chrome instances, wait for CDP readiness
3. Start screenshot polling for browser agents
4. **Attack phase**: All 10 agents launch simultaneously (`asyncio.gather`, `return_exceptions=True`)
5. **Complete**: Cleanup — stop screenshots, shutdown browsers, delete Supermemory container
6. Error/cancel: Proper cleanup in `finally` block, per-agent error status broadcast

### Frontend State
Single `useReducer` with `SiegeState`:
- `agents: Record<string, AgentState>` — dynamically created on first event per agent
- `findings: Finding[]` — accumulated vulnerabilities
- `memoryFacts: MemoryFact[]` — accumulated memory writes
- `eventLog: EventLogEntry[]` — capped at 200 entries
- `phase: RunPhase` — current run phase

Agent IDs: `browser-1..4`, `terminal-1..6` — consistent across backend and frontend.

---

## Environment Variables

Set in `siege/backend/.env` (or inherited from parent `.env`):

| Variable | Required | Description |
|----------|----------|-------------|
| `OAUTH_TOKENS` | Yes | Claude Code OAuth token (comma-separated for round-robin, first used) |
| `SUPERMEMORY_API_KEY` | No | Supermemory API key (gracefully degrades if missing) |

---

## Working Expectations
- This is a hackathon product. Optimize for demo-ability over production robustness.
- Only one run at a time (concurrent run guard in RunManager).
- No auth, no database, no Docker — everything in-memory and local.
- Backend serves frontend static files in production (`frontend/dist/` mounted at `/`).
