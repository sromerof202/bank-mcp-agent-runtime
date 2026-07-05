# linqalpha-style-mcp-agent

A small, production-style **AI financial research agent** exposed as a FastAPI
backend. You send it a question over HTTP; it plans, calls **MCP-style tools**
over **public financial APIs** (SEC EDGAR + Yahoo Finance), computes metrics,
and returns a **source-linked research memo** written by a local **Ollama** LLM.
Every run is streamed over SSE and **traced** to SQLite for observability. The
agent never invents financial data — missing values become explicit limitations.

> It is an **HTTP API service, not a terminal app**. There is no UI: you call it
> with `curl`, Postman, a browser, or another program. A frontend would sit on
> top of these endpoints in production.

---

## What it does

You ask a question like *"Compare Microsoft and Apple using public fundamentals
and market data."* and get back a JSON memo. For each company the agent pulls
real filing + market data and computes:

| Output | Source | Example (MSFT) |
|---|---|---|
| Revenue trend (YoY %) | SEC EDGAR XBRL | +42.1% FY2022 → FY2025 |
| Asset / Liability ratio | SEC EDGAR XBRL | 2.25 |
| Net margin | SEC EDGAR XBRL | 36.15% |
| Latest price + 52-week range | Yahoo Finance | $390.49 |
| Most recent 10-K / 10-Q / 8-K | SEC submissions | 8-K, 2026-06-05 |

The LLM writes a 2–3 sentence natural-language **summary around those fixed
numbers** — it phrases the data, it does not produce the data.

---

## How one request works

```
POST /chat  {"question": "Compare Microsoft and Apple"}

1. PLAN      Extract entities  → ["MSFT", "AAPL"]   (deterministic keyword/ticker match)
2. GATHER    Per company, run a fixed tool pipeline:
             ├─ search_company       → CIK + ticker            (SEC ticker file)
             ├─ get_company_facts    → revenue/assets/etc.     (SEC EDGAR XBRL)
             ├─ get_recent_filings   → 10-K/10-Q/8-K + URLs    (SEC submissions)
             └─ get_market_snapshot  → price + 52-wk range     (Yahoo Finance)
3. COMPUTE   calculate_basic_metrics → trend, ratios, margins  (pure math, no LLM)
4. WRITE     Build a fact-grounded memo; gemma rewrites the SUMMARY prose only
5. VALIDATE  validate_answer → sources? limitations? disclaimer? no wild claims?
6. TRACE     Persist run + every tool call to SQLite (trace_id)
7. RETURN    { trace_id, answer, validation }
```

Each tool call is **retried once with exponential backoff** and fully traced
(inputs, output summary, error, retry count, latency).

---

## Architecture

```
User question
   │  HTTP
   ▼
FastAPI  ──►  /health  /tools  /chat  /chat/stream  /traces/{id}
   │
   ▼
Agent planner            (deterministic entity extraction → fixed pipeline)
   │
   ▼
MCP-style tool layer
   ├─ search_company        ─┐
   ├─ get_company_facts      │  SEC EDGAR (companyfacts / submissions)
   ├─ get_recent_filings     │  Yahoo Finance chart API (Stooq fallback)
   ├─ get_market_snapshot   ─┘
   ├─ calculate_basic_metrics   (pure computation)
   ├─ generate_research_memo    (grounded template + LLM prose)
   └─ validate_answer           (sources / limitations / disclaimer / claims)
   │
   ▼
Ollama (gemma3:4b, GPU-accelerated)  →  streaming SSE events
   │
   ▼
Trace logging (SQLite)  →  GET /traces/{id}
   │
   ▼
Final research memo + validation result
```

---

## Setup & running an analysis

Everything runs in Docker — one command brings up the LLM and the API together.
You do **not** need to "enter" any container: the API is published on
`localhost:8000`, so you send requests from your normal terminal.

> **Windows note:** in PowerShell, `curl` is an alias for `Invoke-WebRequest` and
> does not understand `-s`/`-X`. Use the PowerShell commands shown below (or call
> the real curl as `curl.exe`). The `bash` blocks are for macOS/Linux/WSL/Git Bash.

### 1. Start the stack

Run all commands from the project root (the folder with `docker-compose.yml`):

```bash
cp .env.example .env           # optional: set SEC_USER_AGENT to your email
docker compose up --build      # starts Ollama, pulls gemma3:4b (~3 GB), starts the API
```

First run downloads gemma3:4b (~3 GB) — wait until the log shows the model pull
finished and `linqalpha-api` is up. To stop later: `docker compose down`.

**GPU acceleration:** the Ollama service reserves an NVIDIA GPU in
`docker-compose.yml`. With the NVIDIA driver installed (and Docker Desktop's
WSL2 backend on Windows), gemma3:4b loads into VRAM automatically — verified on a
6 GB GTX 1660 Ti. The API still works if the LLM is unavailable: the memo is
produced deterministically from tool data and notes that the summary is not
LLM-written.

### 2. Confirm it's up — `GET /health`

**bash**
```bash
curl -s http://localhost:8000/health
```
**PowerShell**
```powershell
Invoke-RestMethod http://localhost:8000/health
```
**What you'll see** (`ollama_available: True` means the model is loaded):
```
status ollama_model ollama_available
------ ------------ ----------------
ok     gemma3:4b                True
```

### 3. See what tools the agent can call — `GET /tools`

**bash**
```bash
curl -s http://localhost:8000/tools
```
**PowerShell**
```powershell
Invoke-RestMethod http://localhost:8000/tools | ConvertTo-Json -Depth 6
```
Returns each tool's name, description, and JSON input schema — the MCP-style
contract the agent uses to pick and call tools (`search_company`,
`get_company_facts`, `get_recent_filings`, `get_market_snapshot`,
`calculate_basic_metrics`, `generate_research_memo`, `validate_answer`).

### 4. Run an analysis — `POST /chat`

This is the main call. `/chat` needs **POST** with a JSON body — typing the URL
plain returns `Method Not Allowed`.

**bash**
```bash
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"question":"Compare Microsoft and Apple using public fundamentals and market data. Return a short research memo with source limitations."}'
```
**PowerShell**
```powershell
$body = @{ question = "Compare Microsoft and Apple using public fundamentals and market data. Return a short research memo with source limitations." } | ConvertTo-Json
$r = Invoke-RestMethod http://localhost:8000/chat -Method Post -Body $body -ContentType "application/json"

$r.answer        # the full Markdown research memo
$r.validation    # the pass/fail guardrail checks
$r.trace_id      # save this for step 6
```

**What happens:** the agent resolves the companies (MSFT, AAPL), calls SEC EDGAR
for fundamentals + recent filings and Yahoo Finance for prices, computes revenue
trend / asset-liability ratio / net margin, has gemma write the summary, and
validates the memo before returning. Takes a few seconds. Response shape:
`{ trace_id, answer, validation }` (see **Sample response** below for the full
memo).

### 5. Watch the agent work live (streaming) — `POST /chat/stream`

Same analysis, streamed as Server-Sent Events so you see each step arrive:
`plan` → `tool` → `tool_result` → `memo_draft` → `final` → `done`.

**bash**
```bash
curl -N -X POST http://localhost:8000/chat/stream \
  -H "Content-Type: application/json" \
  -d '{"question":"Give me a snapshot of NVDA"}'
```
**PowerShell** (use `curl.exe` so events stream as they arrive)
```powershell
'{"question":"Give me a snapshot of NVDA"}' | Out-File -Encoding ascii q.json
curl.exe -s -N -X POST http://localhost:8000/chat/stream -H "Content-Type: application/json" --data "@q.json"
```
**What you'll see** (one `event:`/`data:` pair per step):
```
event: plan
data: {"trace_id": "…", "entities": ["NVDA"]}

event: tool_result
data: {"entity": "NVDA", "facts": true, "filings": 5, "price": 194.83}

event: final
data: {"trace_id": "…", "answer": "## Research Memo …", "validation": {"passed": true, …}}

event: done
data: {"trace_id": "…"}
```

### 6. Inspect the trace — `GET /traces/{trace_id}`

Every run is logged. Use the `trace_id` from step 4 to replay which tools ran,
their inputs, output summaries, errors, retry counts, and latency.

**bash**
```bash
curl -s http://localhost:8000/traces/PASTE_TRACE_ID_HERE
```
**PowerShell** (uses the `$r` from step 4)
```powershell
Invoke-RestMethod "http://localhost:8000/traces/$($r.trace_id)" | ConvertTo-Json -Depth 6
```

### Stopping

```bash
docker compose down        # stop the stack
docker compose down -v     # also delete the downloaded model volume
```

---

## Endpoints

| Method | Path                  | Purpose                                       |
|--------|-----------------------|-----------------------------------------------|
| GET    | `/health`             | Service status + configured Ollama model      |
| GET    | `/tools`              | Available tools and their JSON input schemas  |
| POST   | `/chat`               | Run the agent, return `trace_id` + memo       |
| POST   | `/chat/stream`        | Same, streamed as Server-Sent Events (SSE)    |
| GET    | `/traces/{trace_id}`  | Full trace: tools, inputs, errors, latency…   |

---

## Sample response (`POST /chat`)

Real output, LLM summary generated by gemma3:4b (numbers come only from the tools):

```json
{
  "trace_id": "17ae8c6b93c74ecabdc22e3a8ee2eafd",
  "answer": "## Research Memo\n\n### Summary\nMicrosoft has experienced significant revenue growth, increasing by approximately 42.1% between fiscal years 2022 and 2025. Apple also demonstrates revenue growth, though at a lower rate of roughly 5.5% over the same period. Both companies exhibit strong net margins around 36.15% and 26.92% respectively, based on their latest filings and current market prices.\n\n### Key Observations\n- MICROSOFT CORP: Revenue up +42.1% from FY2022 (198,270,000,000) to FY2025 (281,724,000,000).\n- MICROSOFT CORP: Assets/Liabilities ratio is 2.25.\n- MICROSOFT CORP: Net margin approx 36.15%.\n- MICROSOFT CORP: Latest price 390.49 USD (source yahoo-finance).\n- Apple Inc.: Revenue up +5.5% from FY2022 to FY2025.\n- Apple Inc.: Net margin approx 26.92%.\n\n### Source Data Used\n- SEC EDGAR companyfacts (XBRL fundamentals)\n- SEC EDGAR submissions (recent filings)\n- yahoo-finance data (delayed prices)\n\n### Limitations\n- Prices are delayed and fundamentals may lag latest filings.\n\n### Disclaimer\nThis is not investment advice. Data is sourced from public APIs and may be incomplete, delayed or inaccurate.",
  "validation": {
    "passed": true,
    "mentions_sources": true,
    "mentions_limitations": true,
    "has_disclaimer": true,
    "avoids_unsupported_claims": true,
    "issues": []
  }
}
```

---

## Trace example (`GET /traces/{trace_id}`)

```json
{
  "trace_id": "17ae8c6b93c74ecabdc22e3a8ee2eafd",
  "question": "Give me a snapshot of NVDA",
  "selected_tools": ["search_company", "get_company_facts", "get_recent_filings",
                     "get_market_snapshot", "calculate_basic_metrics", "validate_answer"],
  "total_latency_ms": 4686,
  "final_answer": "## Research Memo ...",
  "validation": {"passed": true, "issues": []},
  "tool_calls": [
    {"tool_name": "search_company", "tool_input": {"company_name": "NVDA"},
     "output_summary": "NVDA / CIK 0001045810 / NVIDIA CORP", "error": null,
     "retry_count": 0, "latency_ms": 0.4},
    {"tool_name": "get_company_facts", "output_summary": "5 concepts, 0 warnings",
     "error": null, "retry_count": 0, "latency_ms": 912.1},
    {"tool_name": "get_market_snapshot", "output_summary": "price=194.83 USD",
     "error": null, "retry_count": 0, "latency_ms": 636.0}
  ]
}
```

---

## Tests

```bash
pip install -r requirements.txt
pytest -q          # 26 tests, no network or LLM required
```

Tests are hermetic — external APIs and Ollama are faked — and cover behavior, not
just math:

- **Agent loop** — memo is grounded strictly in tool data (exact margin/trend/ratio asserted)
- **Retry / backoff** — fail-once-then-succeed records `retry_count`; exhausted retries record the error
- **Graceful degradation** — when all data tools fail, a memo still returns, states limitations, and the validator flags it
- **XBRL extraction** — excludes quarters mislabeled as annual, picks the consolidated (not a segment) figure
- **Validation guardrail** — catches missing disclaimer, missing sources, unsupported claims
- **HTTP layer** — `/chat` → `/traces/{id}` round-trip and `/chat/stream` SSE events

---

## Limitations

- **This is a fundamentals snapshot, not deep equity research.** The finance is a
  realistic demo payload on top of production-style agent plumbing.
- **SEC XBRL coverage varies.** Concept names differ across filers; missing fields
  become warnings, never estimates. Annual figures are selected by fiscal-year
  period length to avoid mixing quarterly and annual values. Metrics may misfire
  on financial firms or unusual fiscal calendars.
- **Prices are delayed** and sourced from a free endpoint (Yahoo, Stooq fallback).
- **Deterministic planner.** Entity extraction is keyword/ticker based and
  intentionally simple rather than a full LLM planner.
- **Not investment advice.** Output is a demo of tooling, not research guidance.

---

## Why this matters for production AI agents

- **MCP-style tool access.** Capabilities are declared with typed JSON input
  schemas (`GET /tools`) and invoked through a uniform layer — the contract that
  lets a model discover and call tools without bespoke glue per data source.
- **Safe API boundaries.** Every external call sits behind a typed client with
  timeouts and a descriptive SEC User-Agent; tools return Pydantic models, so bad
  or missing upstream data can't silently corrupt the agent's reasoning.
- **Retries & failure handling.** Each tool call retries once with backoff and
  degrades gracefully — a failed price lookup yields a limitation, not a crash.
- **Streaming.** SSE emits plan → tool → result → memo → final events so a UI can
  show progress instead of a spinner.
- **Observability.** Every run and tool call is persisted (inputs, output summary,
  errors, retries, latency) and replayable via `/traces/{id}` — the foundation for
  evals, regression testing and cost/latency debugging.
- **Validation & no hallucinated data.** The memo is built from tool outputs; the
  LLM only rewrites prose around fixed facts. A deterministic validator asserts
  the memo cites sources, states limitations, carries a disclaimer, and avoids
  absolute claims before it is returned.
