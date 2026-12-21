# Semantic modeling

The Cube semantic layer: shared metric and dimension definitions, documented for people and AI.

## Layout

| Path | Holds |
|---|---|
| `model/cubes/<domain>/` | Cubes: one per mart, with its joins, dimensions and metrics |
| `model/views/<domain>/` | Views: what consumers query |
| `cube.js`, `localhost.js` | Configuration, which names no domain |

Each metric is defined once, in its cube, and its `description` says how it is calculated. Every
cube and view names `meta.primary_domain`, and everything a consumer can see has a description.
Cubes read the published marts with `read_parquet('<mart>.parquet')`, never the warehouse, so
the pipeline can rebuild while Cube is running.

Mark a member that shows pay or identifies one person with `meta.sensitivity`, using the same values
as the [models](../data-modeling/README.md#conventions).

## Run it

Cube needs [Node.js](https://nodejs.org/) 20 or later. No container runtime is used. From the
repository root, after [running the pipeline](../README.md#setup):

```sh
npm ci --prefix semantic-modeling
uv run python analytics-platform/scripts/pipeline.py serve
```

Then query the REST interface, for example:

```sh
curl -G http://127.0.0.1:4000/cubejs-api/v1/load \
  --data-urlencode 'query={"measures":["workforce_overview.hires"]}'
```

`http://127.0.0.1:4000/cubejs-api/v1/meta` lists every view, cube and member with its
description. A reply of `Continue wait` means ask again.

**For local use only.** Requests are not authenticated; the server listens on this machine
alone. Add authentication before serving it to anyone else.

## Checks

Comparisons of metrics with the marts live in `tests/` folders beside the cubes. The
[check command](../README.md#workflow) runs them against a small build.
