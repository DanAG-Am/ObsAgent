# ObsAgent architecture

ObsAgent combines a Streamlit frontend, local ChromaDB collections, and an
Ollama-backed agent with deterministic analytical tools. For installation and
end-to-end startup, see [set_up.md](./set_up.md).

## Application flow

```text
Streamlit chat / dashboard question ──► MultiAgentSystem
                                        ├─ Orchestrator ──► research routing
                                        ├─ Researcher ──► tools and ChromaDB
                                        └─ Builder ──► final answer
Researcher ──► FraudDetectionAgent ──► C4.5 predictions + Ollama explanation
Streamlit dashboard ──► deterministic KPI functions
```

The Orchestrator uses a small model to decide whether research is needed and
can skip the Researcher for requests that need no portfolio or file evidence.
Researcher, Builder, FraudDetectionAgent, and Orchestrator can each use a
separately configured Ollama model. Fraud predictions remain C4.5 outputs; its
Ollama model only explains them. There is no translation stage. Custom
workflows can replace agents. The `SKILLS/` documents are not loaded or
executed automatically. The model may call `consultar_skill` to read an
allowlisted guide or one of its sections. The guides are instructions, not
data evidence or implementations; using one does not mean its procedure was
completed. Selected guide content is sent to the configured Ollama endpoint,
which may be remote. Tool results stay within the request workflow and are
omitted from responses and report downloads.
Reports are downloaded locally; there is no email or external distribution.

### Researcher

`ResearcherAgent` runs a bounded tool-calling loop. The model chooses among
registered tools, but Python runs their handlers. The handlers call the
validated analytical functions in `ChromaDB/precomputed_queries.py`; model
output is not used as a KPI calculation or arbitrary database query.

The registered tools are:

| Tool | Purpose |
|---|---|
| `consultar_diccionario` | Read a complete source-variable definition. |
| `validar_csv_local` | Screen the local CSV structure and selected reconciliations without verifying the database aggregates. |
| `consultar_skill` | Read a skill guide or section; does not execute its procedure. |
| `portfolio_kpis` | Portfolio measures and derived KPIs, with optional filters. |
| `cohort_curve` | KPI results grouped by vintage and month-on-book. |
| `kpis_by_dimension` | KPI results grouped by a supported dimension. |
| `vintage_comparison` | Compare two vintages at the same MOB. |
| `segment_ranking` | Rank groups by a supported metric. |
| `anomaly_candidates` | Find IQR-based outliers for a metric and dimension. |
| `detectar_fraude` | Score up to 20 transactions with the C4.5 classifier and explain its predictions with the FraudDetectionAgent. |

`MAX_ITERATIONS` limits the tool-call loop. Individual and cumulative tool
results are bounded to control how much data is sent back to the model.
Every research request includes short dictionary definitions for vintage, MOB,
accounts, revenue and total expenses. The full source definitions can be
retrieved individually. Missing or invalid dictionary files produce a visible
warning; the dictionary is context, not verification of the database.

`ResearcherAgent` returns research and tool results to the Builder, which writes
the final answer in Spanish. When a tool returns grouped results or a
comparison, the chat can render those values as a chart alongside the answer.
Tool results are used internally by the Builder but are not shown in the chat.

## Data flow and responsibilities

Two persistent collections are required in `ChromaDB/chroma_data/`:

- `base_cards_sintetica`: source records ingested from the CSV.
- `base_cards_sintetica_aggregates`: records materialized for deterministic
  KPI and analytical queries.

The source ingestion and aggregation logic is in `ChromaDB/ingest_csv.py` and
`ChromaDB/precomputed_queries.py`. The language model selects tools and
summarizes evidence; Python validates filters and calculates metrics.

The Streamlit app has two paths:

- **Ask ObsAgent** sends the current prompt and previous user/assistant exchange
  to the multi-agent workflow. Complete role-associated turns are retained in
  session state and bounded before each request; when older context is omitted,
  the model receives an omission flag and the interface notifies the user.
  Conversations are segregated by ChromaDB path, panel context, and authorized
  attachments. The agent chooses whether to create a PDF, PPTX, XLSX, or CSV
  only when the user explicitly requests one. Up to three CSV, XLSX, PDF, or
  TXT files can be analyzed after explicit per-file consent to send extracted
  text to the configured Ollama endpoint. Combined attachment context is
  limited to 6,000 characters; PDF extraction is limited to 20 text-extractable
  pages and does not apply OCR.
- **Portfolio dashboard** calls `QueryService` for KPIs and vintage rankings.
  Those deterministic calls do not require Ollama and only run when the
  dashboard tab is selected. Questions submitted there also send the selected
  KPI, filters and displayed ranking to Ollama; evolution points are requested
  through tools. Follow-ups include only context for the same view, filters,
  and data source. Visible segment filters default to all segments and affect all panel
  results. The comparator aligns vintages on a common MOB; the quality check
  flags observed internal gaps and applies a user-specified minimum only to
  a selected MOB.
  Optional delinquency alerts require a vintage, MOB and user-specified
  minimum accounts. They compare all eligible product, channel or strategy
  groups using split-median IQR, preserving the rate numerator and denominator;
  fewer than four peers or a zero IQR produces no classification. The alerts
  are exploratory, not fraud detection.
- **Fraude (demo)** displays fixed synthetic channel counts and IQR outliers
  without querying the portfolio for the analysis. Its separate chat sends
  that synthetic view and the question to the configured Ollama endpoint.
  This is not a validated detector or evidence of real fraud.

Chats, attachments, pending clarifications, and generated files are held only
in the active Streamlit session, not in ChromaDB or another persistent
conversation store. Clearing the conversation removes those session values;
otherwise they expire when the session ends or the server restarts. Uploaded
files are parsed in memory, and their extracted text is withheld from Ollama
until the user authorizes each file. The configured endpoint may be remote.

## Main implementation files

| File | Responsibility |
|---|---|
| `streamlit_app.py` | Chat UI, dashboard controls, and Streamlit session history. |
| `multi_agent_framework/agent_manager.py` | Agent roles, prompts, tool schemas, handlers, and orchestration. |
| `multi_agent_framework/query_service.py` | Direct async access to KPI, ranking, comparison, and semantic query methods. |
| `multi_agent_framework/skill_guides.py` | Allowlisted, read-only access to skill guide sections. |
| `multi_agent_framework/variable_dictionary.py` | Reads and validates the local source-variable dictionary. |
| `multi_agent_framework/display_labels.py` | Spanish labels for tools and evidence without changing stored identifiers. |
| `multi_agent_framework/local_validation.py` | Read-only CSV schema and selected reconciliation checks. |
| `multi_agent_framework/fraud_demo.py` | Fixed synthetic incident rates and IQR demonstration. |
| `multi_agent_framework/pdf_report.py` | In-memory PDF reports from chat questions and answers. |
| `multi_agent_framework/excel_report.py` | In-memory chat and dashboard Excel workbooks. |
| `multi_agent_framework/csv_report.py` | CSV exports from structured query and attachment rows. |
| `multi_agent_framework/file_context.py` | Bounded in-memory extraction for CSV, XLSX, PDF, and TXT attachments. |
| `multi_agent_framework/conversation_context.py` | Role-preserving history, source isolation, and model-context limits. |
| `multi_agent_framework/powerpoint_report.py` | PPTX generation from agent-authored slide plans and available charts. |
| `multi_agent_framework/response_charts.py` | Builds chat charts from validated tool results or authorized tables. |
| `multi_agent_framework/agentlib/ollama.py` | Ollama HTTP client and model/endpoint configuration. |
| `ChromaDB/ingest_csv.py` | CSV ingestion into the source collection. |
| `ChromaDB/precomputed_queries.py` | Aggregates, filter validation, and deterministic analysis functions. |

## Extending the system

To change how an agent reasons or communicates, edit its system prompt in
`multi_agent_framework/agent_manager.py`. In particular, to ask the user a
clarifying question instead of assuming missing input:

1. Add a Researcher instruction that identifies required details, asks one
   concise question when they are unclear, and avoids making tool calls until
   the user answers.
2. Update the Builder instruction to preserve the clarification question.
3. Keep the Streamlit context limits large enough for the user response and
   prior clarification to fit; the interface must surface any omitted context.

To add data-analysis capability, first implement a validated Python function
in `ChromaDB/precomputed_queries.py`. Then import and register it in
`ResearcherAgent._build_tools` with a JSON schema, handler, and prompt guidance.
Expose it in `QueryService` or `streamlit_app.py` only if direct API or dashboard
access is also needed. Do not give the model arbitrary SQL or direct
unrestricted ChromaDB access.

For runnable commands, requirements, data expectations, Ollama setup, and
custom agent registration, see [set_up.md](./set_up.md).
