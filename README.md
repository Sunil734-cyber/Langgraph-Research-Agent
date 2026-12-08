# LangGraph Research Agent

An end-to-end stateful **Research Agent** built with **LangGraph**, **FastAPI**, **DuckDuckGo Search (`ddgs`)**, and a real-time streaming **HTML/CSS/JS** frontend. It supports a local OpenAI-compatible LLM (`http://localhost:1235/v1`), OpenAI, Google Gemini, and a zero-key Demo Mode.

---

## Project Structure

```text
Agents using langraph/
├── backend/
│   ├── agents/
│   │   └── agent.py          # LangGraph StateGraph, nodes, conditional routing
│   ├── api/
│   │   └── routes.py         # FastAPI APIRouter (/api/health, /api/research, /api/research/stream)
│   ├── services/
│   │   └── tools.py          # LLM resolution (Local/OpenAI/Gemini/Demo) & DuckDuckGo search
│   ├── main.py               # FastAPI app entrypoint, CORS, router & static frontend mount
│   ├── requirements.txt      # Python dependencies
│   └── .env.example          # Environment variable template
│
├── frontend/
│   ├── index.html            # Single-page UI (controls, pipeline tracker, report & sources)
│   ├── app.js                # SSE stream consumer, live pipeline status updates, Markdown renderer
│   └── style.css             # Dark theme styling and responsive layout
│
├── docs/
│   └── architecture.md       # Layered architecture overview
│
├── .gitignore                # Git ignore rules (.env, __pycache__, venv, *.db)
└── README.md                 # Project overview, architecture, flow, and LangGraph concepts
```

---

## System Architecture

```mermaid
flowchart LR
    U["Browser UI (frontend/)"] -->|"GET / (static files)"| APP["FastAPI App (backend/main.py)"]
    APP -->|"Routes"| API["API Layer (backend/api/routes.py)"]
    API -->|"stream_research()"| LG["LangGraph Agent (backend/agents/agent.py)"]

    subgraph Graph["LangGraph Execution Loop"]
        S((START)) --> N1["1. plan_queries"]
        N1 --> N2["2. web_search"]
        N2 --> N3["3. evaluate_research"]
        N3 -->|"search_more (sources < 3 & iter < max)"| N2
        N3 -->|"synthesize"| N4["4. synthesize_report"]
        N4 --> E((END))
    end

    N1 -->|"resolve_llm()"| SVC["Services (backend/services/tools.py)"]
    N2 -->|"search_ddg()"| SVC
    N4 -->|"resolve_llm()"| SVC
    SVC --> LLM["Local :1235/v1 | OpenAI | Gemini | Demo"]
    SVC --> DDG["DuckDuckGo Web Search"]
```

---

## End-to-End Request Flow

1. **Startup & Health Check (`GET /api/health`)**
   - `frontend/app.js` calls `GET /api/health` on page load.
   - `backend/api/routes.py` calls `detect_local_llm()` (pings `http://localhost:1235/v1/models`) and checks `OPENAI_API_KEY` / `GOOGLE_API_KEY` to update the UI status badge.

2. **User Submits a Research Topic (`POST /api/research/stream`)**
   - `frontend/app.js` sends `{ topic, provider, base_url, api_key }` to `/api/research/stream` and reads the Server-Sent Events (SSE) stream.
   - `backend/api/routes.py` calls `stream_research(...)` in `backend/agents/agent.py`, which initializes `ResearchState` via `_initial_state(...)` and runs `research_graph.stream(initial, stream_mode="updates")`.

3. **Node 1 — `plan_queries`**
   - Calls `resolve_llm(provider, api_key, base_url, model)` from `backend/services/tools.py`:
     - `auto`: checks `http://localhost:1235/v1/models` first; if reachable, uses local `ChatOpenAI`; otherwise checks `OPENAI_API_KEY`, `GOOGLE_API_KEY`, or falls back to `demo`.
     - `local`: connects to `http://localhost:1235/v1` (or custom `base_url`) using `ChatOpenAI`.
     - `openai` / `google`: uses `gpt-4o-mini` or `gemini-2.5-flash`.
     - `demo`: deterministic fallback without an LLM.
   - Generates 3 focused search queries and emits a `node_update` SSE event to display query pills in the UI.

4. **Node 2 — `web_search`**
   - Calls `search_ddg(query, max_results=3)` from `backend/services/tools.py` for each planned query (or a broader follow-up query if `iteration > 0`).
   - Deduplicates results by `url`, appends them to `search_results`, increments `iteration`, and streams sources to the UI's **Sources** panel.

5. **Node 3 — `evaluate_research` & Conditional Edge (`should_continue`)**
   - Counts valid sources with URLs.
   - If `len(valid_sources) < 3` and `iteration < max_iterations` (default `2`), `should_continue` returns `"search_more"` and loops back to `web_search`.
   - Otherwise, `should_continue` returns `"synthesize"` and advances to `synthesize_report`.

6. **Node 4 — `synthesize_report`**
   - Formats up to 10 deduplicated sources as numbered context (`[1]`, `[2]`, ...) and prompts the LLM to write a cited Markdown report (Executive Summary, Key Findings, Practical Takeaways, Sources).
   - Streams `report` and `provider_used` to `frontend/app.js`, which renders the Markdown into HTML and marks all pipeline nodes complete.

---

## API Reference

| Method & Path | Description | Request / Response |
| :--- | :--- | :--- |
| `GET /` | Serves `frontend/index.html` and static assets | HTML/CSS/JS |
| `GET /api/health` | Checks local LLM (`:1235/v1`) and cloud env keys | `{ status, local_model, configured_providers }` |
| `POST /api/research` | Runs the LangGraph agent synchronously | Body: `ResearchRequest` → Returns `{ topic, provider_used, queries, sources, report }` |
| `POST /api/research/stream` | Streams node-by-node LangGraph state updates via SSE | Body: `ResearchRequest` → `data: {"type": "node_update", "node": "...", "data": {...}}` |

`ResearchRequest` fields:
- `topic` (`str`, required, 2–500 chars)
- `provider` (`"auto" | "local" | "openai" | "google" | "demo"`, default `"auto"`)
- `base_url` (`str`, default `"http://localhost:1235/v1"`)
- `api_key` (`str`, optional per-request key)
- `model` (`str`, optional model override)

---

## Setup & Run

1. **Install backend dependencies:**
   ```powershell
   cd backend
   pip install -r requirements.txt
   ```

2. **Configure your LLM (optional):**
   - **Local LLM (auto-detected):** Start your OpenAI-compatible server (e.g., LM Studio) at `http://localhost:1235/v1`.
   - **Cloud LLM:** Copy `backend/.env.example` to `backend/.env` and set `OPENAI_API_KEY` or `GOOGLE_API_KEY` (or paste a session-only key in the UI).
   - **Demo Mode:** Works with live DuckDuckGo search without any LLM key.

3. **Start the server (must be run from `backend/`, not `frontend/`):**
   ```powershell
   cd backend
   uvicorn main:app --reload
   ```
   Or from the repository root:
   ```powershell
   uvicorn main:app --app-dir backend --reload
   ```
   Open **http://127.0.0.1:8000** in your browser. *(No `npm install` is needed—the frontend has zero build dependencies.)*

For deeper technical details on the layered design, `ResearchState`, SSE event format, and database options, see [docs/architecture.md](docs/architecture.md).

---

## Core Concepts Explained (Mapped to This Codebase)

### 1. Agent Lifecycle (`LLM → Tool Selection → Tool Execution → State Update → Response`)

1. **LLM (Reasoning / Planning):** `plan_queries` in `backend/agents/agent.py` sends `state["topic"]` to the LLM (`resolve_llm`) and produces 3 search queries.
2. **Tool Selection:** `web_search` is wired after `plan_queries` and re-selected by `should_continue` if more sources are needed.
3. **Tool Execution:** `web_search` invokes `search_ddg(q, max_results=3)` from `backend/services/tools.py` to retrieve live titles, URLs, and snippets.
4. **State Update:** Each node returns a partial dict (e.g., `{"queries": queries}` or `{"search_results": existing, "iteration": iteration + 1}`), which LangGraph merges into `ResearchState`.
5. **Response:** `synthesize_report` generates `state["report"]`, streamed via SSE to `frontend/app.js`.

### 2. LangGraph Concepts: State, Nodes, Edges, and Conditional Routing

| Concept | Role in LangGraph | Implementation in `backend/agents/agent.py` |
| :--- | :--- | :--- |
| **State** | Typed schema (`TypedDict`) shared across the graph. | `ResearchState` (`topic`, `provider`, `api_key`, `base_url`, `model`, `queries`, `search_results`, `iteration`, `max_iterations`, `needs_more_research`, `report`, `provider_used`). |
| **Nodes** | Python functions performing one step and returning state updates. | `plan_queries`, `web_search`, `evaluate_research`, `synthesize_report`. |
| **Edges** | Deterministic transitions between nodes. | `START → plan_queries`, `plan_queries → web_search`, `web_search → evaluate_research`, `synthesize_report → END`. |
| **Conditional Routing** | Router inspects `State` and returns the next branch key. | `builder.add_conditional_edges("evaluate_research", should_continue, {"search_more": "web_search", "synthesize": "synthesize_report"})`. |

### 3. State vs. Memory vs. Conversation History

- **State (Per-Run Working Scratchpad):** Exists for a single graph run (`_initial_state(...)` → `END`), holding `queries`, `search_results`, `iteration`, and `report`.
- **Conversation History (Turn-by-Turn Messages):** A list of `HumanMessage`, `AIMessage`, and `ToolMessage` objects (usually with `add_messages` reducer in chat agents). This single-run research pipeline passes fresh `[SystemMessage, HumanMessage]` prompts per LLM node.
- **Memory (Persistent Context Across Runs):**
  - *Short-term thread memory:* Persisted `State` under a `thread_id` via a checkpointer.
  - *Long-term memory:* Cross-session knowledge stored in a database or vector store.

### 4. ReAct (`Reason → Act → Observe`) Workflow

1. **Reason:** `plan_queries` decomposes the topic; `evaluate_research` checks if enough evidence was gathered.
2. **Act:** `web_search` executes `search_ddg(...)`.
3. **Observe:** `web_search` deduplicates results into `search_results`, and `evaluate_research` inspects `len(valid_sources)` to either loop (`search_more`) or finish (`synthesize`).

### 5. Agent Architecture Design and Workflow Planning

- **Explicit stages (`plan_queries → web_search → evaluate_research → synthesize_report`):** Easier to debug, test, and stream step-by-step to the UI than an unconstrained single-node loop.
- **Bounded cycles (`max_iterations = 2`):** Prevents infinite search loops.
- **Layered separation (`api/` → `agents/` → `services/`):** Keeps FastAPI routing, LangGraph orchestration, and external tool integrations cleanly decoupled.

### 6. Memory, Checkpointing, and Human-in-the-Loop (HITL)

Currently `build_research_graph()` compiles with `builder.compile()` (stateless per request). To add persistence and human approval:

1. **Checkpointing:** Pass a checkpointer (`MemorySaver`, `SqliteSaver`, or `PostgresSaver`) and invoke with a `thread_id`:
   ```python
   from langgraph.checkpoint.memory import MemorySaver

   checkpointer = MemorySaver()
   research_graph = builder.compile(
       checkpointer=checkpointer,
       interrupt_before=["web_search"],  # Optional HITL pause
   )
   config = {"configurable": {"thread_id": "research-session-1"}}
   ```
2. **Human-in-the-Loop (HITL):**
   - Execution pauses before `web_search` so a user can review or edit `state["queries"]`.
   - Resume from the saved checkpoint after updating state:
     ```python
     research_graph.update_state(config, {"queries": approved_queries})
     for event in research_graph.stream(None, config, stream_mode="updates"):
         ...
     ```
