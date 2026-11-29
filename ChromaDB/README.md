# ObsAgent ChromaDB Guide

ObsAgent uses a persistent local ChromaDB store containing the portfolio source
records and a materialized aggregate collection used by KPI and dashboard
queries.

## Collections

| Collection | Contents |
|---|---|
| `base_cards_sintetica` | Source rows ingested from `database/base_cards_sintetica.csv` |
| `base_cards_sintetica_aggregates` | One row per vintage, MOB, product, channel, strategy, segment, age band, and score band |

The application requires both collections. The default store is
`ChromaDB/chroma_data/`. Set `OBSAGENT_CHROMA_PATH` or enter a directory in the
Streamlit sidebar to use another store.

## Create the environment

Run commands from the repository root.

### macOS/Linux

```bash
python3.12 -m venv ChromaDB/.venv
ChromaDB/.venv/bin/python -m pip install --upgrade pip
ChromaDB/.venv/bin/python -m pip install -r ChromaDB/requirements.txt
```

Reuse `ChromaDB/.venv` if it already exists.

### Windows PowerShell

Use standard x64 CPython, not MSYS2 Python.

```powershell
py -3.12 -m venv .\ChromaDB\.venv
& ".\ChromaDB\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\ChromaDB\.venv\Scripts\python.exe" -m pip install -r ".\ChromaDB\requirements.txt"
```

## Prepare the source CSV

Place the source data at:

```text
database/base_cards_sintetica.csv
```

`ChromaDB/ingest_csv.py` requires these headers:

```text
VINTAGE, STRATEGY, STRATEGY_SEGMENT, PRODUCT, CHANNEL, AGE_TAG, SCORE_TAG,
MOB, ACCOUNTS, CREDITLINESAMTS, ENRACCTS, OVER30ACCTS, OVER30AMTS, GCLAMTS,
NCLAMTS, RECOVERYAMTS, ENRAMTS, REVENUE, EXPENSES_ACQ, EXPENSES_ECM_VAR,
EXPENSES_ECM_FIX, EXPENSES_TOTAL
```

The script validates the header names, integer columns, finite floating-point
values, row field counts, and duplicate headers before writing to ChromaDB.

## Ingest source rows

### macOS/Linux

```bash
ChromaDB/.venv/bin/python ChromaDB/ingest_csv.py
```

### Windows PowerShell

```powershell
& ".\ChromaDB\.venv\Scripts\python.exe" ".\ChromaDB\ingest_csv.py"
```

The ingestion script:

- reads 5,000 rows per batch;
- creates stable IDs in the form `row-0`, `row-1`, and so on;
- upserts the source collection;
- stores stable hashed embeddings and source metadata;
- prints a validation count, collection count, and sample similarity query.

Running ingestion again updates existing source IDs. It does not delete source
rows that are no longer present if the CSV shrinks; rebuild the store or
remove the old collection if exact source synchronization is required.

The first full ingestion may take several minutes and can require several
gigabytes of disk space.

## Build the aggregate collection

Rebuild aggregates after ingestion or whenever the source CSV changes.

### macOS/Linux

```bash
ChromaDB/.venv/bin/python - <<'PY'
from ChromaDB.precomputed_queries import (
    build_aggregate_collection,
    open_collections,
)

source, aggregates = open_collections()
print("Aggregate rows:", build_aggregate_collection(source, aggregates))
PY
```

### Windows PowerShell

```powershell
& ".\ChromaDB\.venv\Scripts\python.exe" -c "from ChromaDB.precomputed_queries import build_aggregate_collection, open_collections; source, aggregates = open_collections(); print('Aggregate rows:', build_aggregate_collection(source, aggregates))"
```

The aggregate builder deletes all existing aggregate IDs and materializes the
current business-grain totals from the source collection. It does not modify
the source collection.

The app must have a non-empty aggregate collection; otherwise dashboard
results cannot be calculated.

## Verify the store

Check the ChromaDB version and both collections from the repository root:

```bash
ChromaDB/.venv/bin/python - <<'PY'
import chromadb

client = chromadb.PersistentClient(path="ChromaDB/chroma_data")
for name in (
    "base_cards_sintetica",
    "base_cards_sintetica_aggregates",
):
    collection = client.get_collection(name)
    print(name, collection.count())
PY
```

For Windows PowerShell:

```powershell
& ".\ChromaDB\.venv\Scripts\python.exe" -c "import chromadb; client=chromadb.PersistentClient(path='ChromaDB/chroma_data'); [print(name, client.get_collection(name).count()) for name in ('base_cards_sintetica','base_cards_sintetica_aggregates')]"
```

`get_collection` fails if a collection is missing. A successful setup should
list both collection names and non-zero counts.

For a custom store, replace `ChromaDB/chroma_data` with the exact
`OBSAGENT_CHROMA_PATH` or sidebar directory.

## Deterministic queries

`precomputed_queries.py` applies validated metadata filters and calculates
portfolio measures and KPIs. The supported tool handlers include:

- `portfolio_kpis`
- `cohort_curve`
- `kpis_by_dimension`
- `vintage_comparison`
- `segment_ranking`
- `anomaly_candidates`

Python must own all SQL-like filters and numeric calculations. The language
model does not construct arbitrary ChromaDB expressions.

## Custom store paths

For ingestion, `ingest_csv.py` always writes to
`ChromaDB/chroma_data/`. For a custom store, back up or copy the data through
ChromaDB and set `OBSAGENT_CHROMA_PATH` when starting Streamlit.

To open or rebuild a custom store, pass its path to `open_collections`:

```bash
ChromaDB/.venv/bin/python - <<'PY'
from ChromaDB.precomputed_queries import (
    build_aggregate_collection,
    open_collections,
)

source, aggregates = open_collections("/secure/obsagent-chroma")
print("Aggregate rows:", build_aggregate_collection(source, aggregates))
PY
```

Stop all processes that use the store before changing or copying it.

## Backup

The complete persistent store is the directory selected for ChromaDB. It
contains the SQLite and collection data. Back up the whole directory, not a
single database or vector file.

Do not use filesystem copies while ingestion, aggregate rebuilding, or
Streamlit queries are writing to the store.

macOS/Linux example:

```bash
mkdir -p /secure/backups
tar -czf /secure/backups/obsagent-chroma-YYYYMMDD.tar.gz \
  ChromaDB/chroma_data
tar -tzf /secure/backups/obsagent-chroma-YYYYMMDD.tar.gz >/dev/null
shasum -a 256 /secure/backups/obsagent-chroma-YYYYMMDD.tar.gz \
  > /secure/backups/obsagent-chroma-YYYYMMDD.tar.gz.sha256
```

On Windows, use an equivalent archive and checksum tool for the same selected
directory. Store the backup and source CSV in access-controlled storage.
ChromaDB data and CSV files are ignored by Git and are not encrypted or backed
up automatically.

Record:

- backup date;
- ChromaDB version;
- source and aggregate collection counts;
- source CSV checksum;
- exact store path.

## Restore

1. Stop Streamlit and all ingestion or rebuild processes.
2. Verify the backup checksum.
3. Rename an existing target directory instead of merging backup files into it.
4. Extract or copy the complete store to the original or configured path.
5. Start the app with the same ChromaDB version used for the backup.
6. Verify both collection names and counts.

If no valid backup exists:

1. Restore `database/base_cards_sintetica.csv`.
2. Run ingestion for `base_cards_sintetica`.
3. Rebuild `base_cards_sintetica_aggregates`.
4. Verify representative KPIs and dashboard results.

## Security and maintenance

- ChromaDB persists data without application-level encryption or row-level access
  control.
- Restrict store permissions and backup access to authorized operators.
- Back up the source CSV separately if the store must be rebuildable.
- Test restores periodically in an isolated location.
- Rebuild aggregates after source updates; do not assume existing aggregates
  remain synchronized automatically.
- Check logs and collection counts after ingestion or restore.
