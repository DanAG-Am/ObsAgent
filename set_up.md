# ObsAgent Setup Guide

This guide prepares the data, configures Ollama, and starts Streamlit.

## 1. Prerequisites

- Python 3.12 (recommended).
- Ollama installed and running.
- `database/base_cards_sintetica.csv`.
- `database/Base Cards para TEC - Diccionario de Variables.csv` (optional).
- Enough disk space for ChromaDB; the source collection may require several gigabytes.

The source CSV is required for ingestion and must include these headers:

```text
VINTAGE, STRATEGY, STRATEGY_SEGMENT, PRODUCT, CHANNEL, AGE_TAG, SCORE_TAG,
MOB, ACCOUNTS, CREDITLINESAMTS, ENRACCTS, OVER30ACCTS, OVER30AMTS, GCLAMTS,
NCLAMTS, RECOVERYAMTS, ENRAMTS, REVENUE, EXPENSES_ACQ, EXPENSES_ECM_VAR,
EXPENSES_ECM_FIX, EXPENSES_TOTAL
```

The dictionary CSV is ignored by Git. Obtain it separately and place it at the
path above. Without it, the app shows a warning and dictionary definitions are
unavailable.

## 2. Create the Python environment

Run from the project root.

### macOS/Linux

```bash
python3.12 -m venv ChromaDB/.venv
ChromaDB/.venv/bin/python -m pip install --upgrade pip
ChromaDB/.venv/bin/python -m pip install -r ChromaDB/requirements.txt
source ChromaDB/.venv/bin/activate
```

Reuse `ChromaDB/.venv` if it already exists. For another Python 3 release,
replace `python3.12` and `-3.12` with the installed version.

### Windows PowerShell

Use standard x64 CPython, not the Python bundled with MSYS2.

```powershell
py -0p
py -3.12 -m venv .\ChromaDB\.venv
& ".\ChromaDB\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\ChromaDB\.venv\Scripts\python.exe" -m pip install -r ".\ChromaDB\requirements.txt"
.\ChromaDB\.venv\Scripts\Activate.ps1
```

## 3. Configure Ollama

Start Ollama and download the models:

```bash
ollama pull qwen3.5:0.8b
ollama pull qwen3.5:4b
ollama pull qwen3.5:9b
ollama pull qwen3.5:2b
```

Create `.env` in the project root:

```dotenv
CHAT_MODEL=ollama:qwen3.5:9b
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL_ORCHESTRATOR=qwen3.5:0.8b
OLLAMA_MODEL_RESEARCHER=qwen3.5:4b
OLLAMA_MODEL_BUILDER=qwen3.5:9b
OLLAMA_MODEL_FRAUD=qwen3.5:2b
```

- `CHAT_MODEL` is the fallback model.
- Each `OLLAMA_MODEL_*` setting assigns a model to one agent.
- The Researcher model should support tool calling.
- All models must be available on the configured Ollama host.
- The cohort predictor explains tuned-tree delinquency predictions; it does not
  detect fraud or change the model's results.
- `.env` is ignored by Git. Do not commit private configuration or credentials.

For Ollama on another machine:

```dotenv
OLLAMA_BASE_URL=http://192.0.2.10:11434
```

Use the reachable host and port. The app accepts `http://` URLs, not `https://`.
If `OLLAMA_DESTINO` is set, it takes precedence over `OLLAMA_BASE_URL`.
Provide `OLLAMA_URL_<DESTINO>` (for example, `OLLAMA_URL_TEC`) or remove
`OLLAMA_DESTINO`.

## 4. Ingest the source CSV

### macOS/Linux

```bash
ChromaDB/.venv/bin/python ChromaDB/ingest_csv.py
```

### Windows PowerShell

```powershell
& ".\ChromaDB\.venv\Scripts\python.exe" ".\ChromaDB\ingest_csv.py"
```

This creates or updates `base_cards_sintetica` in `ChromaDB/chroma_data/`.
The script reads `database/base_cards_sintetica.csv` and may take several
minutes on the first run. To change the input path, update `CSV_PATH` in
`ChromaDB/ingest_csv.py`.

## 5. Build the aggregate collection

This rebuild is required after ingestion or after changing the source CSV.

### macOS/Linux

```bash
ChromaDB/.venv/bin/python - <<'PY'
from ChromaDB.precomputed_queries import build_aggregate_collection, open_collections

source, aggregates = open_collections()
print("Aggregate rows:", build_aggregate_collection(source, aggregates))
PY
```

### Windows PowerShell

```powershell
& ".\ChromaDB\.venv\Scripts\python.exe" -c "from ChromaDB.precomputed_queries import build_aggregate_collection, open_collections; source, aggregates = open_collections(); print('Aggregate rows:', build_aggregate_collection(source, aggregates))"
```

The app requires both collections:

- `base_cards_sintetica`
- `base_cards_sintetica_aggregates`

The aggregate step clears and rebuilds only the aggregate collection.

## 6. Start Streamlit

### macOS/Linux

```bash
source ChromaDB/.venv/bin/activate
streamlit run streamlit_app.py
```

Or run Streamlit from the environment directly:

```bash
ChromaDB/.venv/bin/streamlit run streamlit_app.py
```

### Windows PowerShell

```powershell
.\ChromaDB\.venv\Scripts\Activate.ps1
streamlit run streamlit_app.py
```

Open the local URL printed by Streamlit.

## 7. App overview

- **Ask ObsAgent:** routes questions through the Orchestrator, Researcher, and
  Builder. It can return charts or generate a local PDF, PPTX, XLSX, or CSV
  when requested.
- **Portfolio dashboard:** calculates KPIs and rankings from the aggregate
  collection without Ollama. Filters apply across panels.
- **Predicción de morosidad:** predicts `delinquency_at_mob6` from an uploaded
  cohort CSV using `models/cohort_decision_tree_tuned.joblib`. The optional
  target column is ignored as an input and retained in the downloaded results.
- **Cómo funciona:** lists available tools and current limitations.

### Files and history

- Attach up to three CSV, XLSX, PDF, or TXT files, 10 MB each.
- PDF attachments require extractable text; OCR is not performed.
- Attachment text is limited to 6,000 characters and sent only after
  authorization.
- Recent chat history is limited to 3,000 characters inside a
  12,000-character request.
- Chats and generated files remain in the active Streamlit session and expire
  when the session ends or the server restarts.
- Use **Borrar conversación** to clear session chat state.
- Model context and attachments are sent to the configured Ollama endpoint.

### Privacy and security

- The app has no login, roles, or per-user authorization.
- Clearing chat state does not guarantee deletion from Ollama or model-service logs.
- ChromaDB data is stored without encryption at rest or data-level access control.
  Restrict access to the host and directory.
- Use a trusted private network for Ollama. The chat client sends prompts over
  HTTP and does not support endpoint authentication or an HTTPS Ollama URL.
- The `.env` file is readable regular configuration. Restrict its permissions
  and verify the Ollama endpoint before sending sensitive context.
- For shared deployment, put Streamlit behind authenticated, TLS-protected
  access and restrict access to both Streamlit and Ollama.
- Raw exception messages are displayed. Do not expose the app to untrusted
  users until error handling is sanitized.

By default, Streamlit reads `ChromaDB/chroma_data`. Set
`OBSAGENT_CHROMA_PATH` or enter another directory in the sidebar before use.
The directory must contain both required collections.

For backup and recovery, see
[ChromaDB/README.md](./ChromaDB/README.md#back-up-and-restore).

## 8. How the agents work

The role definitions and prompts are in
`multi_agent_framework/agent_manager.py`.

| Stage | Agent | Purpose |
|---|---|---|
| 1 | Orchestrator | Routes the request and skips unnecessary research. |
| 2 | Researcher | Uses tools to gather evidence. |
| 3 | Cohort predictor | Uses the tuned decision tree to predict delinquency at MOB 6. |
| 4 | Builder | Writes the Spanish answer from the question and evidence. |

There is no translation stage.

Available Researcher tools:

- `portfolio_kpis`
- `cohort_curve`
- `kpis_by_dimension`
- `vintage_comparison`
- `segment_ranking`
- `anomaly_candidates`
- `analizar_fraude_simulado`

Each tool calls validated functions in `ChromaDB/precomputed_queries.py`.
Python performs the calculations. The tool loop is capped by `MAX_ITERATIONS`
(default `8`), and tool output is bounded to limit context.

Do not pass `translate` to `query` or `execute`; `TranslatorAgent` is no longer
exported.

## 9. Configure clarifying questions

Edit `ResearcherAgent.execute` and specify:

1. Required details, such as metric, vintage, MOB, baseline, or grouping dimension.
2. Which missing values require clarification.
3. That the agent should ask one concise question before calling an analytical tool.
4. That the agent must not guess when required information is missing.

Update `BuilderAgent.execute` so a clarification is passed through clearly.

To add a data operation:

1. Implement it as a validated Python function.
2. Expose it through `AgentTool` in `ResearcherAgent._build_tools`.
3. Add its JSON argument schema and instructions to the Researcher prompt.
4. Do not give the model arbitrary SQL or unrestricted ChromaDB access.

## 10. Customize or register agents

Edit the relevant class and prompt in
`multi_agent_framework/agent_manager.py`:

- `ResearcherAgent.execute`
- `ResearcherAgent._build_tools`
- `BuilderAgent.execute`

Register custom agents with `MultiAgentSystem`:

```python
from multi_agent_framework.agent_manager import AgentRole, setup_multi_agent_system

system = setup_multi_agent_system()
# system.register_agent(AgentRole.RESEARCHER, your_researcher)
# result = await system.execute("Your question")
```

`QueryService` and Streamlit initialize the default agents. If an agent is
replaced, update the construction path in `streamlit_app.py` and
`multi_agent_framework/query_service.py`.

## Troubleshooting

- **Unsupported platform or no matching distribution:** use standard x64
  Python 3.12 on Windows, as shown in section 2.
- **Missing collection:** complete ingestion and aggregate building.
- **CSV not found:** place the file at `database/base_cards_sintetica.csv`.
- **Missing columns or parse errors:** compare the headers and values with
  `ChromaDB/ingest_csv.py`.
- **Ollama connection error:** check that Ollama is running and that
  `OLLAMA_BASE_URL` or `OLLAMA_DESTINO` is reachable.
- **Model not found:** pull the model on the configured host and use
  `ollama:<model>` in `CHAT_MODEL`.
- **Incorrect analysis:** inspect the Researcher tool schema, prompt, and
  deterministic query implementation.

More details:

- [ChromaDB/README.md](./ChromaDB/README.md)
- [README_Arquitecture.md](./README_Arquitecture.md)
