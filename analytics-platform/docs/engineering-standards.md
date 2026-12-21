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

## Reuse

- Code used by one task stays in its folder. When a second task needs it, move it to
  `analytics-platform/libs/`.
- Document a thing in one place and link to it from elsewhere.

## Determinism

If a script can do a job, write the script. Use AI only where judgment is needed.
