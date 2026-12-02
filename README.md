# ObsAgent

ObsAgent is a Spanish-language Streamlit application for portfolio analysis.
It combines local ChromaDB data, deterministic Python calculations, and
Ollama-backed agents for evidence gathering, explanations, conversation, and
document generation.

## Main features

### Inicio

The home view provides direct entry points to the agent chat, portfolio
dashboard, fraud detector, and capability guide.

### Conversar con ObsAgent

The chat uses a multi-agent workflow:

1. The Orchestrator decides whether the request needs evidence.
2. The Researcher can call validated tools to inspect the portfolio, CSV files,
   the variable dictionary, and repository skill guides.
3. The Builder writes the Spanish response and can request a PDF, Excel workbook,
   PowerPoint presentation, or CSV.

The interface can also build charts from supported tool results. Users may
attach up to three CSV, XLSX, PDF, or TXT files, with a 10 MB limit per file.
Extracted text is limited to 6,000 characters and PDF extraction is limited to
20 text-extractable pages. Image-only PDFs are not processed with OCR.

Attachments are not sent to Ollama until the user authorizes each file. The
configured Ollama endpoint may be remote.

Each answer in the main, dashboard, and cohort chats includes an expandable
list of its Ollama calls, including any presentation-planning call. It shows
Ollama's input and output token counts, elapsed HTTP request time, and the used
space on the filesystem containing the app at the end of each call. Disk usage
is a host-wide snapshot, not disk I/O attributable to the call or usage on a
remote Ollama server. Missing measurements are marked unavailable. The
request-level scope shows the available source, included authorized files,
panel context, and tool filters; not every call processes every listed source.
Metrics are retained with the conversation for the current session.

### Panel de cartera

The dashboard reads the local aggregate collection and performs deterministic
calculations in Python. It does not require Ollama for KPI or ranking queries.

The panel includes:

- Portfolio KPIs and account observations.
- Cohort/evolution charts across MOB values.
- Vintage-to-vintage comparison at a common MOB.
- Ranking of products, channels, or strategies.
- Product, channel, and strategy filters that apply across the panel.
- Observed MOB-gap warnings and an optional minimum-population check.
- Exploratory delinquency alerts using IQR fences.
- A separate dashboard chat that receives the selected KPI, filters, ranking,
  comparison, and visible quality summaries.
- A local Excel download containing selected data and editable charts.

The first dashboard snapshot and cohort summaries are cached for five minutes.
Delinquency alerts are exploratory; they are not fraud alerts or regulatory
thresholds.

### Predicción de morosidad

The cohort tab uploads a CSV with the cohort decision-tree features and predicts
`delinquency_at_mob6` using `models/cohort_decision_tree_tuned.joblib`. The
target column is optional and is never used as an input feature. The download
contains every input row and its predicted class and probability. The interface
shows up to 20 cohorts ordered by predicted probability. These predictions are
about delinquency, not fraud, and the scores are not necessarily calibrated.

### Cómo funciona

The capabilities tab lists registered tools and explains agent roles,
dictionary use, repository guides, and current limitations.

Repository skill guides are read-only context. Reading a guide does not execute
its procedure. The variable dictionary describes source fields but does not
verify the current records or calculated results.

## Data collections

The application requires two ChromaDB collections:

- `base_cards_sintetica`: source records ingested from the portfolio CSV.
- `base_cards_sintetica_aggregates`: materialized records used by deterministic
  KPI and ranking queries.

The default store is `ChromaDB/chroma_data`. Set `OBSAGENT_CHROMA_PATH` or
enter another directory in the sidebar to use a different local store.

Provide the source CSV at:

```text
database/base_cards_sintetica.csv
```

Place the variable dictionary at:

```text
database/Base Cards para TEC - Diccionario de Variables.csv
```

CSV files are ignored by Git. If the dictionary is missing or invalid, the
chat remains available and displays a warning.

## Quick setup

1. Use Python 3.12 when possible.
2. Follow [set_up.md](./set_up.md) to create the environment, configure
   Ollama, ingest the CSV, and build the aggregate collection.
3. From the project root, start the app:

```bash
source ChromaDB/.venv/bin/activate
streamlit run streamlit_app.py
```

On Windows PowerShell:

```powershell
.\ChromaDB\.venv\Scripts\Activate.ps1
streamlit run streamlit_app.py
```

Open the local URL printed by Streamlit.

## Agent responsibilities

| Agent | Responsibility | Implementation |
|---|---|---|
| Orchestrator | Decides whether a request needs research. | `OrchestratorAgent` |
| Researcher | Selects validated tools and gathers evidence. | `ResearcherAgent` |
| Cohort predictor | Uses the tuned decision tree to predict delinquency at MOB 6. | `FraudDetectionAgent` |
| Builder | Writes the final Spanish response and artifact decision. | `BuilderAgent` |

The main implementation is in
[`multi_agent_framework/agent_manager.py`](./multi_agent_framework/agent_manager.py).

The Researcher provides these tools:

- `portfolio_kpis`
- `cohort_curve`
- `kpis_by_dimension`
- `vintage_comparison`
- `segment_ranking`
- `anomaly_candidates`
- `predecir_morosidad`
- `validar_csv_local`
- `consultar_diccionario`
- `consultar_skill`

Python validates arguments and calculates results. The model cannot create SQL,
arbitrary ChromaDB filters, or numeric results. The tool loop is limited by
`MAX_ITERATIONS`, currently `8`.

## Session and privacy behavior

Chats, attachments, pending clarifications, and generated files are retained
only in the active Streamlit session. They are removed when the conversation is
cleared or expire when the session ends or the server restarts.

When the data source or panel context changes, follow-up context is isolated.
Recent role-associated turns are bounded to 3,000 history characters within a
12,000-character request.

The app does not provide login or per-user authorization. ChromaDB has no
application-level encryption or data access control. Ollama communication uses
HTTP and does not add endpoint authentication. Keep it local or on a trusted,
access-restricted network, and verify the endpoint before sending sensitive
attachments or portfolio context.

## Tests

Run the project tests with pytest from the repository root:

```bash
ChromaDB/.venv/bin/python -m pytest tests
ChromaDB/.venv/bin/python -m pytest fraud_detection/tests
```

On Windows PowerShell:

```powershell
& ".\ChromaDB\.venv\Scripts\python.exe" -m pytest tests
& ".\ChromaDB\.venv\Scripts\python.exe" -m pytest fraud_detection/tests
```

The application tests use mocks and do not call Ollama.

## Frontend appearance

The interface and agent responses are in Spanish. The Streamlit theme uses the
ObsAgent palette and Banamex brand accents. Theme configuration is in
[`.streamlit/config.toml`](./.streamlit/config.toml). Brand and typography
guidelines are in
[visual-identity/VISUAL_IDENTITY.md](./visual-identity/VISUAL_IDENTITY.md).

## Changing the implementation

### Agent behavior

Edit the agent classes and prompts in
`multi_agent_framework/agent_manager.py`.

To make the Researcher clarify missing input:

1. Identify required fields in the system prompt.
2. Ask one concise question for missing information.
3. Do not call an analytical tool until the user answers.
4. Update the Builder prompt to preserve the clarification.

### Analytical tools

To add a data capability:

1. Implement deterministic calculations and validation in
   `ChromaDB/precomputed_queries.py`.
2. Add an `AgentTool` with a JSON argument schema and Python handler in
   `ResearcherAgent._build_tools`.
3. Describe the tool in the Researcher prompt.
4. Add it to `QueryService` or `streamlit_app.py` if it also needs direct API or
   dashboard access.

Do not expose unrestricted SQL or ChromaDB access to the language model.

## Documentation

- [set_up.md](./set_up.md): installation, Ollama configuration, ingestion,
  startup, customization, and troubleshooting.
- [README_Arquitecture.md](./README_Arquitecture.md): application flow and
  implementation responsibilities.
- [ChromaDB/README.md](./ChromaDB/README.md): ChromaDB verification, backup,
  restore, and aggregate rebuilding.
