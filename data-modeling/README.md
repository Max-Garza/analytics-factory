# Data modeling

The dbt project: staging, intermediate and mart models, with their tests and documentation.

## Layout

| Path | Holds | Owner comes from |
|---|---|---|
| `models/staging/<source>/` | One view per source table, renamed and typed only | `ownership.yml` |
| `models/intermediate/<domain>/` | Logic shared by marts | The domain folder |
| `models/marts/<domain>/` | Tables for people and tools to read | The domain folder |
| `seeds/<domain>/` | Small reference tables kept in git, such as mappings people maintain | The domain folder |
| `macros/` | SQL shared by every domain | Platform owners |

## Conventions

- Each model and seed has a properties entry with its `group` and `meta.primary_domain`, matching its
  folder. A domain's group is declared in `models/marts/<domain>/_groups.yml`.
- Describe every mart and mart column, and test each key and each reference between marts.
- A seed is for master data no source system holds. Give its column types, and tests that stop
  a build on a bad row.
- Take the end of the data from `dim_date`, never from the clock.
- `dbt_project.yml` names no domain, so adding or deleting one never edits it.
- Checks that need a finished build go in a `tests/` folder beside the models. They run when
  `ANALYTICS_BUILD` names a data folder.
- No dbt packages are used, so there is nothing to download.
- Published files have no access control, so think before adding a sensitive column to a mart.
  The demo publishes synthetic salaries.
- Mark sensitive columns, or a whole model, with `sensitivity` under `config.meta`: `pay` for salary
  amounts and pay bands, `personal` for anything that identifies one person, identifiers included.
  Plans for new work are flagged from these marks. No mark means nobody marked it, not that it is
  safe.

## Run dbt by hand

After `uv run python -m ingestion`, from this folder:

```sh
uv run python -m dbt.cli.main build --profiles-dir .
```

Use `python -m dbt.cli.main` rather than `dbt`: Windows Application Control can block the
`dbt.exe` launcher.
