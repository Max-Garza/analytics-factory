# Engineering standards

These apply to all code in the repository. Tools enforce what they can; run
`uv run python analytics-platform/scripts/check.py`. This file covers what they cannot.

## Functional core, imperative shell

- Put decisions and transformations in pure functions: inputs in, values out, no files,
  network, database, clock or environment.
- Keep input and output in a thin outer layer that calls the core.
- Pass outside dependencies (connections, command runners, the current date) as arguments, so
  tests can substitute them.

## Docstrings

Google style. Every module, class and public function has one.

- Start with a one-line summary of what it does.
- Add `Args:`, `Returns:` and `Raises:` when the signature does not already say it all.
- Explain why, and any constraint a caller would miss. Do not restate the code.

## Testing

- Test the functional core directly, without mocks.
- Test the shell with a substituted dependency or a temporary directory.
- Cover the failure and empty cases, not only the success path.
- Tests go in a `tests/` folder beside the code they test.

<!-- tasks:begin -->
## Work folders

A piece of work in a task folder, such as a pull, an analysis or a report, lives in
`<task>/<domain>/<work>/`, below the task's sub-type folder where it has one. Task folders with
rules of their own, such as Streamlit apps, say so in their `README.md`. Otherwise it holds:

- `README.md`: what it delivers, how to run it from the repository root, and the definitions it
  uses. The planner's catalog lists its title and first paragraph as finished work, so make those
  say what it answers.
- Its decisions, in a module of pure functions or a SQL file, and a thin script that reads and
  writes, each named after the work, such as `headcount_rules.py`, `headcount.sql` and
  `headcount_pull.py`. Names must be unique across the repository: the tests import every work
  folder's modules into one process.
- `tests/conftest.py`, which puts the folder on the import path, as running its script does; copy
  an existing one. Beside it, tests of the core, and `test_<work>_build.py` for checks that need a
  built pipeline. Those use the `build_dir` and `cube_query` fixtures of the root `conftest.py` and
  are skipped without a build. The check command runs them on its own pipeline run, but finds them
  only in the folders [`verify.py`](../scripts/verify.py) lists.

<!-- tasks:end -->
## Reuse

- Code used by one task stays in its folder. When a second task needs it, move it to
  `analytics-platform/libs/`.
- Document a thing in one place and link to it from elsewhere.

## Determinism

If a script can do a job, write the script. Use AI only where judgment is needed.
