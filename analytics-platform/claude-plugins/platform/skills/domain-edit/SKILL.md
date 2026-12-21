---
name: domain-edit
description: Update what this analytics monorepo records about a business domain, including its owners, current process, source documents and decision logs. Use when someone reports a change to a domain, and also when requested work contradicts a domain's documentation.
---

# Edit a domain

Work from the repository root. If `analytics-platform/scripts/manage.py` is not there, say
that this skill only works in the analytics monorepo, and stop.

## Contradicted documentation

If you noticed yourself that a request disagrees with the documentation, state what the
document says and what the request assumes, and ask which is right. Edit nothing until the
requester answers.

## 1. Find where the fact lives

Each fact has one home. Change it there and link to it from elsewhere.

| Fact | Home |
|---|---|
| Name, description, owners | `domains/registry.yml` |
| Current process, data source documentation links | `domains/<slug>/README.md` |
| Procedures the domain depends on | `source_documents` in `domains/registry.yml` |
| Why the process is this way | `domains/<slug>/process-decisions.md` |
| Technical choices | `domains/<slug>/architecture-decisions.md` |
| Other domains that depend on a piece of work | `ownership.yml` in that work's folder |

A file marked "Generated" must not be edited by hand. Change the source that its comment names,
then run the command it gives.

Each business owner has a role title, a name and an email address, all required. A retitled
role, a new person or a new address is an edit to those fields only. When a role changes hands,
ask for the new person's name and email. Never invent either.

The identifier cannot be changed. Renaming a domain's identifier is not supported; say so.

## 2. Edit

If you are on `main`, create a branch: `git switch -c domain-<slug>-update`.

- Make the change and keep the rest of the document as it was.
- When a process or architecture decision changed, add an entry to the matching decision log,
  newest first, headed with the date of the decision, or today's date if none is given:
  what changed and why. Ask why if you were not told.
- When the display name changed, search for the old name and update the headings that use it.
- `master` must stay `reserved: true`.

After changing the registry or an `ownership.yml`, regenerate the code owners:

```sh
uv run python analytics-platform/scripts/manage.py codeowners
```

## 3. Verify

```sh
uv run python analytics-platform/scripts/manage.py validate
uv run python analytics-platform/scripts/check.py
```

Report what changed and the result of both. If either fails, the edit is not complete. Leave
the changes on the branch for the requester to review; commit only if asked.
