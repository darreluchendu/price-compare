# oh-my-pi plugins for this project and the dev workspace

Status: resolved
Type: research

## Question

Which oh-my-pi (omp) plugins, extensions, hooks or skills would help build and operate price-compare, and which would generally improve the owner's dev workspace? The owner runs omp on Windows with a local llama-swap/strata backend and keeps extension sources in the ai-workspace repo (deployed via install.ps1 to ~/.omp/agent/extensions/).

Investigate: the local omp docs first (C:/Users/darre/Documents/Projects/omp-guide, then C:/Users/darre/Documents/Projects/oh-my-pi/docs — search "extensions", "plugins", "hooks", "skills"), then community/shared plugin sources on the web if the local docs point to them. Filter for things that help this effort (web/scraping work, structured LLM output, task/workflow management, Windows process handling) or workspace quality broadly (navigation, review, debugging).

Deliverable: a shortlist with what each does, where it lives, install/enable steps, and value/effort notes — cited to primary sources.

## Answer

Shortlist with value/effort per item: `research/06-omp-plugins.md`.

Bottom line: the workspace is already well-equipped — ai-workspace skills (wayfinder, grilling, research, tdd, code-review, diagnosing-bugs, …), managed skills (task-workflow, windows-process-ops-from-bash, skill-validator), the task-guard extension, and omp built-ins (browser/computer, web_search, eval/dsm/lsp/github, task subagents) cover the ticket's filter criteria. No marketplace installs needed now.

- **At build time (when UI/observability work starts):** install `playwright` (Microsoft browser-automation/E2E MCP — direct UI debugging of the tracker) and optionally `logfire` (Pydantic observability auto-instrumenting FastAPI/httpx/SQLAlchemy — exact match for the ticket-01 stack) from the official catalog: `/marketplace add anthropics/claude-plugins-official` → `/marketplace install <name>@claude-plugins-official` → restart session.
- **Paid scraping SaaS** (`brightdata-plugin`, `firecrawl`, `zyte-web-data`, `nimble`): skip for now — fallback only on a source wall, and bot-detection-bypass collides with ticket 03's ToS-respecting stance; check vendor ToS first.
- **Skipped with reasons:** `browser-use` (covered by built-in browser/relay), `codspeed` (not perf-sensitive yet), `agent-sdk-dev` (stack is Python + Pydantic AI), `amd-skills` (RX 7800 XT + llama.cpp/strata, not Ryzen AI/Instinct; covered by stack-triage/strata-idle-bench skills).
- **Workspace-general, zero install:** `omp stats` (per-folder/model usage dashboard); `omp browser-relay install` only if driving the owner's real Chrome is wanted.
- **Custom extensions/hooks: defer** — a tracker-state tool extension duplicates bash+sqlite; hooks are legacy (extensions are the supported path); authoring refs listed in the findings if ever needed.

Runtime model verified against local docs: extensions = supported custom-behaviour path (`docs/extensions.md`); hooks legacy (`docs/hooks.md`); marketplace = Claude Code registry compatible, user/project scopes, npm sources rejected (`docs/marketplace.md`); skills provider priority incl. managed (`docs/skills.md`).