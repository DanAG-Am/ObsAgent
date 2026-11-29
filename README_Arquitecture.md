# ObsAgent Architecture

ObsAgent combines a Streamlit frontend, local ChromaDB collections,
deterministic portfolio queries, and Ollama-backed agents. It is organized so
that user interface concerns, agent orchestration, model configuration, data
calculations, fraud classification, and report generation remain separate.

For setup and runnable commands, see [set_up.md](./set_up.md).

## Application entry points

`streamlit_app.py` creates five Streamlit tabs:

| Tab | Main responsibility |
|---|---|
| Inicio | Navigation and project overview |
| Cómo funciona | Registered tools, agent flow, guides, dictionary, and limits |
| Conversar con ObsAgent | Multi-agent chat and local file attachments |
| Panel de cartera | Deterministic dashboard queries and dashboard chat |
| Detección de fraude | C4.5 batch classification and downloadable results |

The sidebar accepts a custom ChromaDB directory. The app creates
`QueryService(chroma_path)`, cached by the Streamlit data-resource cache.
Dashboard snapshots and cohorts are cached separately for five minutes.

## Core components

```text
Streamlit
  ├── Chat ───────────────► QueryService ──► MultiAgentSystem
  ├── Dashboard ──────────► QueryService ──► precomputed_queries.py
  └── Fraud CSV tab ──────► fraud_detection.py + FraudDetectionAgent

MultiAgentSystem
  ├── Orchestrator ── decides whether evidence is needed
  ├── Researcher ──── bounded tool-calling loop
  ├── FraudDetector ─ C4.5 classification and Ollama explanation
  └── Builder ─────── Spanish answer and artifact request
```

### Streamlit frontend

`streamlit_app.py` owns tab navigation, widget state, conversation rendering,
file uploads, dashboard controls, charts, downloads, and report dispatch.

It uses `QueryService` for direct portfolio queries and for multi-agent chat.
Dashboard calculations run locally and do not call Ollama. Dashboard chat adds
the selected indicator, filters, ranking, comparison, evolution, and quality
summaries to the conversation request.

### QueryService

`multi_agent_framework/query_service.py` is the high-level integration API.
It:

- creates and switches the `MultiAgentSystem` for a ChromaDB source;
- sends chat queries to the agent workflow;
- executes portfolio KPIs, cohorts, dimensions, rankings, comparisons, and alerts;
- exposes registered agent tools;
- detects fraud through the fraud agent;
- requests PowerPoint generation.

The service is the bridge between Streamlit and the implementation modules.
Direct query methods call Python functions in `ChromaDB/precomputed_queries.py`.

## Multi-agent workflow

`multi_agent_framework/agent_manager.py` defines the agents and orchestration.

### Orchestrator

The Orchestrator receives the conversation request and returns a JSON boolean,
`needs_research`. It skips the Researcher for greetings or requests that can be
answered entirely from existing context. Ambiguous requests normally route to
research.

The Orchestrator can use a dedicated Ollama model.

### Researcher

The Researcher runs a tool-calling loop limited to `MAX_ITERATIONS = 8`.
The model chooses a tool and arguments, but the application executes a Python
handler with a JSON schema. Tool output is individually and cumulatively
bounded before it is included in the model context.

Registered tools are:

| Tool | Purpose |
|---|---|
| `portfolio_kpis` | Calculate portfolio measures and derived KPIs. |
| `cohort_curve` | Return deterministic results by vintage and MOB. |
| `kpis_by_dimension` | Group KPIs by a supported portfolio dimension. |
| `vintage_comparison` | Compare two vintages at the same MOB. |
| `segment_ranking` | Rank groups by a supported metric. |
| `anomaly_candidates` | Find IQR-based outliers for a dimension and metric. |
| `detectar_fraude` | Classify up to 20 transactions with C4.5 and an explanation. |
| `validar_csv_local` | Check source CSV structure and selected reconciliations. |
| `consultar_diccionario` | Read a complete variable definition. |
| `consultar_skill` | Read an allowlisted skill-guide section. |

Portfolio tool handlers call `ChromaDB/precomputed_queries.py`. The language
model never supplies SQL or unrestricted ChromaDB expressions. Numeric
calculations happen in Python.

The dictionary supplies short context by default and supports complete field
definitions on demand. It describes the source; it does not verify current
database records or query results.

Skill guides are read-only instructions in `SKILLS/`. `consultar_skill`
returns guide content but does not execute or verify a documented procedure.

### Fraud detector

`multi_agent_framework/fraud_detection.py` processes uploaded CSV files.
It validates the model's numeric columns, applies C4.5 in bounded batches, and
creates a complete CSV download and a prioritized preview.

`FraudDetectionAgent` combines C4.5 output with Ollama explanation text.
The C4.5 classifier remains the source of classification and score. The model
does not confirm fraud and does not replace the decision tree's result.

The full CSV flow accepts 10,000-row batches. It shows at most 20 fraudulent
transactions, sorted by descending score with stable input-order ties.

### Builder

The Builder receives the original request and Researcher response. It returns:

- a Spanish answer;
- whether clarification is required;
- an optional explicit artifact format: `pdf`, `xlsx`, `pptx`, or `csv`;
- an optional attached-file chart specification.

The Builder only selects an artifact when the user explicitly requests one.
Streamlit recognizes the request and generates the local file. The application
does not email or publish reports.

## Conversation and source context

`multi_agent_framework/conversation_context.py` builds source-bounded requests
for Ollama.

It preserves user/assistant role pairs, isolates history by ChromaDB source,
panel context, and authorized attachment set, and applies:

- 12,000-character maximum agent request;
- 4,000-character maximum current question;
- 3,000-character maximum history;
- 2,000-character maximum panel context;
- 6,000-character maximum attachment context.

When content is omitted or compacted, it marks the omission in the request.
The UI can then tell the user that older context was excluded.

Chats and uploads remain only in Streamlit session state. They are not written
to ChromaDB or an application database. Clearing the conversation removes
session chat state, attachments, clarifications, and generated artifacts.

## File attachments and reports

`file_context.py` parses in-memory CSV, XLSX, PDF, and TXT uploads. Each file
is limited to 10 MB and the chat accepts at most three files. PDFs are limited
to 20 text-extractable pages; image-only PDFs do not use OCR.

`response_charts.py` can build charts from validated portfolio tool results or
authorized attachment tables.

Report modules generate artifacts locally:

| Module | Output |
|---|---|
| `pdf_report.py` | In-memory PDF report |
| `excel_report.py` | Chat or dashboard XLSX workbook |
| `csv_report.py` | Tabular CSV export |
| `powerpoint_report.py` | PPTX presentation from a validated slide plan |

`artifact_intent.py` provides a fallback for explicit PDF, PPTX, XLSX, and CSV
generation requests. The Builder remains responsible for substantive format
selection, while the UI executes the export.

## Data and ChromaDB

Two persistent collections are required:

- `base_cards_sintetica`: source rows ingested from
  `database/base_cards_sintetica.csv`;
- `base_cards_sintetica_aggregates`: business-grain aggregates used by KPI
  functions and the dashboard.

`ChromaDB/ingest_csv.py` upserts source rows and uses stable row IDs.
`ChromaDB/precomputed_queries.py` rebuilds aggregates and implements:

- filter validation;
- vintage and MOB handling;
- KPI and measure calculations;
- cohort curves;
- dimension grouping;
- vintage comparisons;
- segment rankings;
- IQR anomaly and portfolio-alert calculations;
- dashboard snapshots and cache-friendly summary helpers.

The language model can select tools but cannot perform calculations or alter
the collection directly.

## Ollama configuration

`multi_agent_framework/agentlib/ollama.py` resolves the Ollama endpoint and
agent models.

Endpoint precedence is:

1. `OLLAMA_DESTINO` plus `OLLAMA_URL_<DESTINO>`;
2. `OLLAMA_BASE_URL` from the environment;
3. `OLLAMA_BASE_URL` from `.env`;
4. `http://localhost:11434`.

If `OLLAMA_DESTINO=TEC`, the app uses `OLLAMA_URL_TEC`.

Model resolution supports dedicated variables:

- `OLLAMA_MODEL_ORCHESTRATOR`
- `OLLAMA_MODEL_RESEARCHER`
- `OLLAMA_MODEL_FRAUD`
- `OLLAMA_MODEL_BUILDER`

Each dedicated setting falls back to the Ollama model selected by `CHAT_MODEL`,
then legacy `OLLAMA_MODEL`.

The Ollama client sends prompts and authorized attachment excerpts over HTTP.
It does not add endpoint authentication or HTTPS support.

## Main implementation files

| File | Responsibility |
|---|---|
| `streamlit_app.py` | Streamlit tabs, state, widgets, dashboard, chat, and downloads |
| `multi_agent_framework/query_service.py` | Public integration API |
| `multi_agent_framework/agent_manager.py` | Agent roles, prompts, tools, and orchestration |
| `multi_agent_framework/conversation_context.py` | Source isolation and bounded chat context |
| `multi_agent_framework/fraud_detection.py` | Batch C4.5 CSV classification |
| `multi_agent_framework/file_context.py` | In-memory attachment extraction |
| `multi_agent_framework/local_validation.py` | Source CSV validation |
| `multi_agent_framework/variable_dictionary.py` | Source-variable dictionary |
| `multi_agent_framework/skill_guides.py` | Allowlisted read-only skill access |
| `multi_agent_framework/display_labels.py` | Spanish labels for UI and evidence |
| `multi_agent_framework/response_charts.py` | Chat and attachment charts |
| `multi_agent_framework/agentlib/ollama.py` | Model and endpoint resolution |
| `ChromaDB/ingest_csv.py` | Source collection ingestion |
| `ChromaDB/precomputed_queries.py` | Aggregate creation and deterministic analysis |

## Extending the architecture

### Add an agent

1. Add or implement the agent class and role.
2. Register it in `setup_multi_agent_system`.
3. Update the orchestration path in `MultiAgentSystem`.
4. Rebuild direct or UI-facing behavior in `QueryService` if needed.

### Add a portfolio capability

1. Implement filter validation and deterministic calculation in
   `ChromaDB/precomputed_queries.py`.
2. Add an `AgentTool` and handler in `ResearcherAgent._build_tools`.
3. Add prompt guidance for when and how to use the tool.
4. Expose a direct method in `QueryService` or controls in `streamlit_app.py`
   only if outside the chat workflow is required.

Keep SQL, arbitrary database expressions, metric formulas, and numeric evidence
out of model-generated outputs.
