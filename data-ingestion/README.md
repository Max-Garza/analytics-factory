# Data ingestion

Python pipelines that move data from source systems into the warehouse, with shared connection code and configurable pipeline templates.

## Layout

| Path | Holds |
|---|---|
| `sources/<source>/` | One source system: what to load and who owns it |
| `src/ingestion/` | The loader every source shares |

Load every configured source into `data/warehouse.duckdb` with:

```sh
uv run python -m ingestion
```

Each table is replaced with the content of its file, in schema `raw_<source>`, without
corrections or filtering. If any file is missing or unreadable, nothing changes.

## Add a source

1. Create `sources/<source>/`, named in lowercase words joined by hyphens.
2. Add `source.yml`. `path` is a folder under `data/landing/` holding one Parquet file per table:

   ```yaml
   path: landing/<source>
   tables:
     - <table>
   ```

3. Add `ownership.yml` naming the owning domain (see
   [ownership](../README.md#folders-organized-by-source)), and a `README.md` that links the
   system's source document.
4. Run `uv run python analytics-platform/scripts/manage.py codeowners`.

Only Parquet files are supported. Another kind of source needs a change to the loader.
