# Local ChromaDB CSV example

This project ingests `../database/base_cards_sintetica.csv` into a local,
persistent Chroma collection. 

## Setup

Run these commands from the repository root. Meaning, 
try to always cd into ChromaDB folder before running.
Python 3.12 is recommended:

```bash
python3.12 -m venv ChromaDB/.venv
ChromaDB/.venv/bin/python -m pip install --upgrade pip
ChromaDB/.venv/bin/python -m pip install -r ChromaDB/requirements.txt
```

If `ChromaDB/.venv` already exists, skip the first command.
If your terminal prompt ends in `ChromaDB %`, first run `cd ..`, or use
`.venv/bin/python` and paths relative to the current directory instead. 

## Ingest the CSV

```bash
ChromaDB/.venv/bin/python ChromaDB/ingest_csv.py
```

The script reads the CSV in batches, upserts every row into the
`base_cards_sintetica` collection, and runs a sample similarity query. It
prints the number of ingested rows, collection count, query, and results.
The first full ingestion can take several minutes and requires several
gigabytes of local disk space.

The local database is stored in `ChromaDB/chroma_data/`. Running the script
again is safe: the same row IDs are upserted, so records are preserved rather
than deleted.

## Confirm the database and data

Check the installed Chroma version:

```bash
ChromaDB/.venv/bin/python -c "import chromadb; print(chromadb.__version__)"
```

Confirm that the collection exists and contains the expected rows:

```bash
ChromaDB/.venv/bin/python - <<'PY'
import chromadb

client = chromadb.PersistentClient(path="ChromaDB/chroma_data")
collection = client.get_collection("base_cards_sintetica")
print("collection:", collection.name)
print("row count:", collection.count())
print("sample IDs:", collection.peek(3)["ids"])
PY
```

The command above must be run from the repository root. If you are already
inside `ChromaDB`, use this equivalent command instead:

```bash
.venv/bin/python - <<'PY'
import chromadb

client = chromadb.PersistentClient(path="chroma_data")
collection = client.get_collection("base_cards_sintetica")
print("collection:", collection.name)
print("row count:", collection.count())
print("sample IDs:", collection.peek(3)["ids"])
PY
```

When copying a command from this README, copy only the contents of the code
block; do not copy the ``` markers.

The current CSV contains 1,089,833 rows, so a successful import should report
that count. You can also confirm that the persisted files exist:

```bash
du -sh ChromaDB/chroma_data
```

## Back up and restore

The complete persistent store is `ChromaDB/chroma_data/`. It contains both the
source and aggregate collections. Git ignores this directory; that prevents
accidental commits but does not encrypt or back up the data. Back up the entire
directory, not an individual SQLite or vector file. If the app uses
`OBSAGENT_CHROMA_PATH` or a different directory entered in the sidebar, back up
that actual directory instead.

### Create a backup

1. Stop Streamlit and any ingestion or aggregation process that could write to
   the store. A filesystem copy while ChromaDB is being written may be
   inconsistent.
2. From the repository root, create an archive on an access-controlled,
   encrypted backup volume. This example is for macOS/Linux:

   ```bash
   mkdir -p /secure/backups
   tar -czf /secure/backups/obsagent-chroma-YYYYMMDD.tar.gz ChromaDB/chroma_data
   tar -tzf /secure/backups/obsagent-chroma-YYYYMMDD.tar.gz >/dev/null
   shasum -a 256 /secure/backups/obsagent-chroma-YYYYMMDD.tar.gz \
     > /secure/backups/obsagent-chroma-YYYYMMDD.tar.gz.sha256
   ```

   Keep the archive and checksum outside the repository, preferably in
   separate protected storage. On Windows, use an equivalent archive and
   checksum tool while following the same stop, access, and verification
   requirements.
3. Record the backup date, `chromadb` version, and the counts of both
   collections. Keep the source CSV at `database/base_cards_sintetica.csv`
   backed up separately if it may be needed to rebuild the store. Do not rely
   on Git for either data file.

The repository does not schedule backups or define a retention period. Set
backup frequency, retention, and recovery objectives according to the data
owner's requirements, and periodically test a restore in an isolated location.

### Restore a backup

1. Stop Streamlit and all processes that use or write to the target store.
2. Verify the archive against its recorded checksum:

   ```bash
   shasum -a 256 -c /secure/backups/obsagent-chroma-YYYYMMDD.tar.gz.sha256
   ```

   If the target directory already exists, rename it to a separate dated path
   and keep it until the restored data has been validated; do not merge the
   archive into it.
3. From the repository root, extract the archive so that it restores
   `ChromaDB/chroma_data/`:

   ```bash
   tar -xzf /secure/backups/obsagent-chroma-YYYYMMDD.tar.gz -C .
   ```

   For a custom `OBSAGENT_CHROMA_PATH`, extract or copy the restored directory
   to that configured path instead. Restrict its filesystem permissions to
   the application operator and authorized maintainers.
4. Use the same ChromaDB version recorded with the backup. Confirm that both
   collections exist and contain data before restarting the app:

   ```bash
   ChromaDB/.venv/bin/python - <<'PY'
   import chromadb

   client = chromadb.PersistentClient(path="ChromaDB/chroma_data")
   for name in ("base_cards_sintetica", "base_cards_sintetica_aggregates"):
       collection = client.get_collection(name)
       print(name, collection.count())
   PY
   ```

   For a custom data directory, use its configured path in this check as well.
   Compare the counts with the recorded values, then verify representative
   queries and dashboard results. `get_collection` is intentional here: it
   fails if a collection is missing instead of creating an empty one.
5. If no valid store backup is available, restore the separately backed-up
   source CSV, rerun the ingestion command above, and rebuild the aggregate
   collection using the steps in **Precomputed analytical queries** below.

## Precomputed analytical queries

`precomputed_queries.py` materializes the source collection into
`base_cards_sintetica_aggregates`, grouped by vintage, MOB, product, channel,
strategy, strategy segment, age band, and score band. The query functions then
apply validated ChromaDB metadata filters and calculate KPIs deterministically.

Run this from the repository root after ingestion:

```bash
ChromaDB/.venv/bin/python - <<'PY'
from ChromaDB.precomputed_queries import (
    build_aggregate_collection,
    open_collections,
)

source, aggregates = open_collections()
print("aggregate rows:", build_aggregate_collection(source, aggregates))
PY
```

The language model should call `portfolio_kpis`, `cohort_curve`,
`vintage_comparison`, `kpis_by_dimension`, `segment_ranking`, or
`anomaly_candidates` with validated parameters. It must not construct
arbitrary ChromaDB filters or SQL.

To confirm retrieval as well as storage, rerun the ingestion command and check
that its output includes `Collection count: 1,089,833` and a `Results:` section.
