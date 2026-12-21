---
name: domain-onboard
description: Add a new business domain to this analytics monorepo. Use when someone wants to onboard, add, create or register a domain or business area. Interviews them, runs the management script and writes the domain's documentation.
---

# Onboard a domain

Work from the repository root. If `analytics-platform/scripts/manage.py` is not there, say
that this skill only works in the analytics monorepo, and stop.

## 1. Interview

Read `domains/registry.yml` first, so you do not add a domain that already exists under another
name. Then ask for:

| Needed | Notes |
|---|---|
| Identifier | Lowercase words joined by hyphens; it becomes folder names |
| Name | Display name |
| Description | What the domain covers, in a sentence or two |
| Business owners | For each: role title, person's name and email address |
| Code owners | GitHub handles with access to the repository, such as `@org/team` |
| Current process | How the work happens today, step by step |
| Source documents | Links to procedures, contracts and source systems |
| Decisions so far | Process or architecture decisions worth recording |

The first five are required by the script. Never invent a value, least of all an owner: if the
requester cannot give a required one, stop and say what is missing.

## 2. Onboard

If you are on `main`, create a branch: `git switch -c domain-<slug>`.

```sh
uv run python analytics-platform/scripts/manage.py domain onboard "<slug>" \
  --name "<name>" \
  --description "<description>" \
  --business-owner "<role>" "<name>" "<email>" \
  --code-owner "<@handle>"
```

Repeat `--business-owner` and `--code-owner` for each one. If the script refuses, report every
reason it gives and fix the cause with the requester. Do not create the folders by hand.

## 3. Document

In `domains/<slug>/`, record what the requester said:

- `README.md`: the current process and links to source documents.
- `process-decisions.md` and `architecture-decisions.md`: one entry per decision, newest first,
  headed with the date of the decision, or today's date if none is given.

Leave "Nothing recorded yet." wherever you were told nothing. Do not repeat the description or
owners; the registry holds them.

## 4. Verify

```sh
uv run python analytics-platform/scripts/manage.py validate
uv run python analytics-platform/scripts/check.py
```

Report what was created and the result of both. If either fails, the onboarding is not
complete. Leave the changes on the branch for the requester to review; commit only if asked.
