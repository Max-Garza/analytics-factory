# Business intelligence

Streamlit apps: analytics dashboards and write tools for master data management. Both are
organized by domain, under `dashboards/` and `write-tools/`.

Start a new app from [`templates/`](templates/), following the [app rules](CLAUDE.md). Run one
from the repository root:

```sh
uv run python -m streamlit run business-intelligence/templates/dashboard/app.py
uv run python -m streamlit run business-intelligence/templates/write_tool/app.py
```

Apps have no authentication and accept connections from this machine only.
