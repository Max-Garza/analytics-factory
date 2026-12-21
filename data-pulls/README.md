# Data pulls

SQL for custom data requests that involve no analysis, one folder per request under its domain.
A pull reads published marts, never the warehouse, and writes to `data/pulls/`. Its figures
should match Cube's where Cube defines them.
