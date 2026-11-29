# ObsAgent

ObsAgent is a local portfolio analytics app with a Streamlit frontend, a
ChromaDB data store, and an Ollama-backed multi-agent system. The app combines
natural-language analysis with deterministic KPI calculations over precomputed
aggregates.

## What the app does

- **Ask ObsAgent:** submit questions in Spanish. The Orchestrator routes the
  request, the Researcher selects validated analysis tools when evidence is
  needed, and the Builder writes a response. The app displays
  a chart when results contain a useful grouped series or comparison. When
  explicitly requested, the agent chooses and creates a PDF report, PPTX
  presentation, XLSX workbook, or CSV data file; no export controls appear
  before the agent requests an artifact. XLSX can include source rows and
  supported charts. Users can attach up to three CSV, XLSX, PDF, or TXT files
  (10 MB each); extracted text is sent to Ollama only after per-file consent.
  Combined attachment context is limited to 6,000 characters; PDFs are limited
  to 20 text-extractable pages, and image-only PDFs are not OCR-processed.
- **Portfolio dashboard:** view a selected KPI and rank cosechas using the
  local aggregate collection. These dashboard queries use deterministic Python
  calculations; they do not call Ollama. Filters show the available cosechas
  and MOB values (including MOB 0). The first load reads the aggregates; the
  resulting cohort summaries are cached for five minutes. Two charts show the
  selected metric and account observations by MOB and cosecha, across all MOBs
  of the selected cosecha; the MOB filter only affects the KPI cards. Account
  observations summed across MOBs are not necessarily unique accounts.
  Product, channel and strategy filters are always visible, default to all
  segments, and apply to all panel results when selected.
  The comparator shows selected vintages at a common MOB and their curves. A
  user-defined minimum warns about small populations only at a selected MOB;
  internal MOB gaps are identified from observed data.
  Optional exploratory delinquency alerts compare products, channels or
  strategies within one selected vintage and MOB using all eligible segments
  and a user-defined minimum account count. They show the numerator, relevant
  denominator, IQR fences, exclusions and data-quality limitations. At least
  four segments and a nonzero IQR are required. These are not fraud alerts or
  regulatory thresholds.
  The local Excel download contains editable charts of both evolution series
  and the top-ten ranking, plus their data and selected KPI. Their different
  filter scopes are noted in the workbook; the interactive comparison is not
  included.
  Ask questions directly below the KPI cards: the selected KPI, filters,
  comparison, ranking and visible quality summaries are sent to the configured
  Ollama endpoint. Evolution points are queried
  through tools when needed. The panel conversation is separate from the chat.
- **C4.5 fraud detection:** upload a CSV with the model's numeric features;
  an optional `Class` column is ignored. All rows are classified in batches
  when the analysis button is pressed. Up to 20 transactions classified as
  fraudulent are shown with explanations, ordered by descending model score;
  ties follow input order. A downloadable CSV contains the classification and score for every
  transaction, numbered in input order starting at 1. There is no row-count
  limit, but Streamlit's configured upload-size limit still applies (200 MB by
  default). The first analysis trains the model using `database/creditcard.csv`;
  the model is reused until the server restarts. For more than 20 rows, no
  automatic Ollama interpretation is requested; the separate chat sends the
  aggregate counts, selected transaction numbers, scores, amounts, decision-path
  feature frequencies and question to the configured Ollama endpoint, which
  may be remote. Scores are not necessarily calibrated probabilities, and
  feature frequencies do not establish causes. These model signals do not
  confirm fraud or replace review.
- **Local CSV screening:** `validar_csv_local` checks the repository's source
  CSV for structural errors, selected reconciliation rules, exact duplicate
  rows and internal MOB gaps. It does not check business-key duplicates,
  expected coverage, category catalogs, population thresholds, or whether the
  CSV matches the database aggregates. CSV validation is manual and can be slow.
- **Capabilities and evidence:** the model may consult the repository's skill
  guides using `consultar_skill`; reading a guide does not execute its
  procedure. KPI calculations and supported filters are handled by validated
  Python functions. Selected guide content is sent to the configured Ollama
  endpoint, which may not be local.
- **Variable dictionary:** the agent receives short definitions for key
  portfolio fields and can request a full definition with
  `consultar_diccionario`. The definitions describe the source; they do not
  verify the current records or calculated results. Dictionary text is sent to
  the configured Ollama endpoint, which may be remote.
- **Validated analysis:** the model can call only the analytics tools exposed
  by the Researcher. KPI calculations and supported filters are handled by
  `ChromaDB/precomputed_queries.py`, not invented by the model. Scalar vintage
  and MOB filters also accept digit-only strings, converted to integers for the
  query.

## Quick setup

1. Follow [set_up.md](./set_up.md) for the full setup and run instructions.
2. Provide `database/base_cards_sintetica.csv`, install the dependencies, and
   create the source and aggregate ChromaDB collections.
3. Configure and start Ollama with a model that supports tool calling.
4. From the project root, activate the environment and run:

   ```bash
   source ChromaDB/.venv/bin/activate
   streamlit run streamlit_app.py
   ```

The app's default ChromaDB directory is `ChromaDB/chroma_data`. To use another
directory, set `OBSAGENT_CHROMA_PATH` or change the directory in the sidebar.
Place the variable dictionary at
`database/Base Cards para TEC - Diccionario de Variables.csv` on each machine.
CSV files are ignored by Git, so deploy it separately through an authorized
channel. If it is missing or invalid, chat remains available but displays a
warning and the dictionary tool reports the error.

Questions are passed directly to the agents without a translation stage.
Conversations and uploaded-file context live only in the active Streamlit
session. The app does not persist chats or uploads to its database or to
application-managed files. The user can clear the conversation, which also
clears its attachments, pending clarifications, and generated artifacts; state
is otherwise lost when the session ends or the server restarts. Follow-up turns
retain their user/assistant roles and are bounded by context limits. When the
source or panel filters change, the new context is isolated; older context is
not sent and the interface indicates when context has been omitted. The
request is capped at 12,000 characters, including up to 3,000 characters of
history. Before
authorizing an attachment, verify the configured Ollama endpoint because it
may be remote.

## Tests

From the project root, run the tests using the existing environment:

```bash
ChromaDB/.venv/bin/python -m tests.test_agent_manager &&
ChromaDB/.venv/bin/python -m tests.test_conversation_context &&
ChromaDB/.venv/bin/python -m tests.test_csv_validation &&
ChromaDB/.venv/bin/python -m tests.test_csv_report &&
ChromaDB/.venv/bin/python -m tests.test_file_context &&
ChromaDB/.venv/bin/python -m tests.test_pdf_report &&
ChromaDB/.venv/bin/python -m tests.test_excel_report &&
ChromaDB/.venv/bin/python -m tests.test_powerpoint_report &&
ChromaDB/.venv/bin/python -m tests.test_local_validation &&
ChromaDB/.venv/bin/python -m tests.test_precomputed_queries &&
ChromaDB/.venv/bin/python -m tests.test_response_charts &&
ChromaDB/.venv/bin/python -m tests.test_streamlit_app
```

The agent and Streamlit tests use mocks and do not call Ollama.

## Frontend appearance

The Streamlit interface and agent responses are in Spanish. Its header combines
the ObsAgent palette from `visual-identity/VISUAL_IDENTITY.md` with Banamex
brand accents; the full hero appears on the home view while the sidebar keeps
the identity visible throughout the app. The blue and red theme, typography,
and chart palette are configured in `.streamlit/config.toml` without external
font downloads.

## Agent responsibilities

| Agent | Responsibility | Main code |
|---|---|---|
| Orchestrator | Uses its own Ollama model to route requests and skip research when evidence is unnecessary. | `OrchestratorAgent` in `multi_agent_framework/agent_manager.py` |
| Researcher | Selects analytical tools, gathers evidence, and summarizes results in Spanish without inventing numbers. | `ResearcherAgent` in `multi_agent_framework/agent_manager.py` |
| Fraud | Keeps C4.5 as the classifier and uses its assigned Ollama model to explain predictions. | `FraudDetectionAgent` in `multi_agent_framework/agent_manager.py` |
| Builder | Writes the final Spanish response from the question and research evidence. | `BuilderAgent` in `multi_agent_framework/agent_manager.py` |

The app sends each request to the Orchestrator, then to the Researcher when
evidence is needed, and finally to the Builder. Fraud analysis uses both C4.5
and its explanation model. The extra routing call can add latency to research
requests; model-specific settings are documented in `set_up.md`. The Streamlit
chat keeps role-associated turns in the current session and sends recent context
with each request, subject to the model context budget. It does not merge
history from a different ChromaDB path, panel state, or authorized attachment
set.

## Changing agent behavior or follow-up questions

To make the Researcher ask for clarification instead of guessing when a query
is ambiguous, edit its system prompt in `ResearcherAgent.execute`. For example,
add a rule to ask one concise question when a required vintage, MOB, metric, or
comparison is unclear, and not to call a tool until the user answers. If using
the Builder, update its prompt to preserve that clarification as a
question rather than presenting it as a final analysis.

The Streamlit chat carries recent user/assistant turns into the next request,
so the user can answer a follow-up without resending the full history. It
explicitly reports when older context is omitted because of a source change or
the context limit. History and attachment content are session-only and are not
persisted as a database conversation.

## Adding or changing analytical capabilities

The Researcher's callable tools are defined together in
`ResearcherAgent._build_tools`:

1. Implement or update deterministic calculations and input validation in
   `ChromaDB/precomputed_queries.py`.
2. Import the function in `multi_agent_framework/agent_manager.py`.
3. Add an `AgentTool` with a JSON parameter schema and a callable handler in
   `_build_tools`.
4. Describe when the Researcher should use it in the system prompt.
5. If users also need the capability outside chat, add a method to
   `multi_agent_framework/query_service.py`. If it needs dashboard controls,
   wire those controls into `streamlit_app.py` as well.

Keep metric and filter validation in Python. Do not let the model create SQL,
arbitrary ChromaDB filters, or numeric results. `MAX_ITERATIONS` limits the
Researcher's tool-call rounds; it is not a limit on how many questions a user
can ask.

For complete installation, data preparation, configuration, and troubleshooting
steps, see [set_up.md](./set_up.md). See
[README_Arquitecture.md](./README_Arquitecture.md) for the workflow and
implementation details.
