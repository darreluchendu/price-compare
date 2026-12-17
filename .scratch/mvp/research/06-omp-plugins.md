# 06 — oh-my-pi plugins for this project and the dev workspace

Research for `.scratch/mvp/issues/06-omp-plugins.md`, 2026-12-17. Question: which omp plugins/extensions/hooks/skills help build + operate price-compare and improve the workspace generally. Method: local docs first (`oh-my-pi/docs/`), then the official Claude-compatible plugin catalog, then the already-deployed ai-workspace inventory. No web scraping of plugin content beyond catalog metadata.

## Runtime model (what "plugin" can mean here)

- **Skills** — markdown packs, file-based, discovered from providers with priority (native 100 → skillshare 95 → omp-plugins 90 → claude 80 → … → managed 5). Managed skills live in `~/.omp/agent/managed-skills` and are written via the `manage_skill` tool; authored skills anywhere in the workspace. Source: `oh-my-pi/docs/skills.md`.
- **Extensions** — TS/JS modules (default-exported factory) that subscribe to `pi.on(...)` events and can `registerTool`, `registerCommand`, `registerShortcut`, register providers; import from `@oh-my-pi/pi-coding-agent`. This is the supported path for new custom behaviour. Source: `oh-my-pi/docs/extensions.md`.
- **Hooks** — legacy subsystem (`tool_call` blocking/replacement etc.); `--hook` is an alias for `--extension`; discovery at `<cwd>/.omp/hooks/pre|post/` and `~/.omp/agent/hooks/pre|post/`. Docs steer new work to extensions. Source: `oh-my-pi/docs/hooks.md`.
- **Marketplace** — Claude Code registry-compatible. Catalog = `.omp-plugin/marketplace.json` or `.claude-plugin/marketplace.json` in a repo; `/marketplace add owner/repo`, `/marketplace install <name>@<marketplace>`; scopes user (`~/.omp/plugins`) or project (`<repo>/.omp/plugins`); npm sources rejected. Plugins can bundle skills/commands/agents/rules/hooks/tools/MCP servers/LSP/DAP; restart the session after installing non-MCP components. Source: `oh-my-pi/docs/marketplace.md`.
- **Packaged CLIs** — `omp stats` (local usage dashboard, `:3847`), `omp browser-relay install` (drive the owner's real Chrome tabs from omp), robomp (GitHub-triage service), mnemopi CLI. Source: `oh-my-pi/docs/user-facing-packages.md`.

## A. Already in place — no action needed

Deployed from `ai-workspace` (`install.ps1`) and live in this session:

- Skills: `wayfinder`, `grilling`, `research`, `tdd`, `code-review`, `diagnosing-bugs`, `domain-modeling`, `to-tickets`, `handoff`, `triage`, `teach`, `wizard`, `find-skills`, plus local-AI ones (`stack-triage`, `strata-idle-bench`, `hf-cli`).
- Managed skills: `task-workflow`, `windows-process-ops-from-bash`, `skill-validator`.
- Extension: `task-guard` (blocks mangled `taskkill` from bash, audit-logs tool calls).
- Built-ins covering most plugin-shaped needs: `browser`/`computer` (real Chrome via relay), `web_search` (Parallel fallback), `eval`/`dsm`/`lsp`/`github`, `task` subagents (scout/reviewer/security-reviewer/task/sonic), `manage_skill`/`learn` memory.

## B. Marketplace shortlist (official catalog: `anthropics/claude-plugins-official`)

Install path for all: `/marketplace add anthropics/claude-plugins-official`, then `/marketplace install <name>@claude-plugins-official`, then restart the session. Catalog metadata verified 2026-12-17 from the repo's `marketplace.json`.

| Plugin | What it does | Fit for price-compare / workspace | Value | Effort | Verdict |
|---|---|---|---|---|---|
| `playwright` | Microsoft's browser-automation/E2E MCP server (screenshots, forms, clicks) | Direct UI debugging of the tracker web app; overlaps built-in `browser` but is an independent MCP surface useful when the built-in session isn't enough | Medium | Low | **Install at build time** (when UI work starts) |
| `logfire` | Pydantic's observability plugin: auto-instrumentation for FastAPI, httpx, SQLAlchemy | Exact match for the ticket-01 stack; scraper-job traces, query timing | Medium-high during build | Low (needs Logfire account/free tier) | **Install at build time**, optional |
| `plugin-dev` | Anthropic toolkit for authoring plugins: hooks, MCP, commands, agents, validation | Only if the owner starts building custom extensions/plugins | Low-medium | Low | Optional |
| `brightdata-plugin`, `firecrawl`, `zyte-web-data`, `nimble` | Paid scraping SaaS (bot-detection bypass, LLM-ready markdown, Scrapy spiders, web data APIs) | Fallback only if Crawlee/idealo-MCP paths fail. **Caution:** bot-detection bypass collides with ticket 03's ToS-respecting stance (Amazon/Which? avoided for exactly this) | Low now | Low install, real $ cost | **Skip for now**; revisit only on a source wall, and check each vendor's ToS against the project's rules first |
| `browser-use` | Real-browser control (own Chrome or cloud) | Fully covered by built-in `browser` + relay | Low | — | Skip |
| `codspeed` | Perf benchmarking/flamegraphs | Not a perf-sensitive codebase at MVP stage | Low | — | Skip |
| `agent-sdk-dev` | Claude Agent SDK dev kit | Stack is Python + Pydantic AI, not the Claude Agent SDK | Low | — | Skip |
| `amd-skills` | Local-AI skills for Ryzen AI NPU / vLLM on Instinct datacenter GPUs | Box is RX 7800 XT + llama.cpp/strata/Vulkan; already covered by `stack-triage`/`strata-idle-bench` skills | Low | — | Skip |

## C. Workspace-general, no marketplace needed

- `omp stats` — built-in; shows per-folder/model/tool usage from session logs. Useful to see where effort goes across price-compare vs local-ai work. Zero install.
- `omp browser-relay install` — built-in command; lets omp drive the owner's real Chrome (e.g. checking logged-in PriceSpy/idealo pages). Install only if relay usage is wanted; loopback-only, per-call opt-in via `app: "relay"`.
- robomp — self-hosted GitHub triage service; overkill for a solo personal project. Skip.

## D. Custom extension/hook candidates — defer

- A `tracker` tool extension (query offers/watchlist/next-poll from SQLite) — bash + the sqlite CLI already cover this; only worth it if friction appears during builds.
- A llama-swap/strata health tool extension — covered by existing skills + curl; belongs to local-ai workspace anyway.
- Hooks: not recommended — legacy subsystem; extensions are the supported path.
- Authoring references if ever needed: `oh-my-pi/docs/authoring-extensions.md`, `authoring-hooks.md`, `authoring-marketplaces.md`, examples under `oh-my-pi/docs/skills/examples/` (`hello-extension`, `mini-marketplace/my-plugin`, `safety-hook`).

## Bottom line

The workspace is already well-equipped (skills + task-guard + built-ins). Recommended actions: **none now**; when the build phase starts, install `playwright` (+ optionally `logfire`) from the official marketplace; treat scraping-SaaS plugins as paid fallbacks behind a ToS check; skip custom extensions/hooks until concrete friction shows up.