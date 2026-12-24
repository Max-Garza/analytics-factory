# Analytics monorepo

A demonstration of how to structure and scale an analytics monorepo, and of an **analytics
factory** that runs in it. The demo is deliberately small: the structure and the flow are the point,
and your warehouse and tools will probably differ.

The repository shows two things:

- **A structure** for analytics work: one folder per kind of work, organized by business domain,
  with owners, one set of standards and one check command. The rest of this page covers it.
- **A flow** that takes a business user's request to finished, verified work: request, issue, plan,
  approval, one sub-issue per piece of work, one pull request per sub-issue, review. Claude does the
  steps that need judgment, scripts do the rest, and people approve. See
  [the analytics factory](#the-analytics-factory).

<!-- tasks:begin -->
It follows made-up HR data from source files to shared metrics, then to the work built on them:
a dashboard, a write tool, an analysis, a data pull, a rule-based risk flag and a spreadsheet
report.

<!-- tasks:end -->
Registries list the domains and tasks, scripts add and remove them, and Claude skills guide the
same work.

## Conventions and example tools

The conventions are what to copy:

- One top-level folder per task type, organized by business domain where that fits.
- Every piece of work has one primary owning domain and may declare others that depend on it.
- Shared code and cross-team items live in `analytics-platform/`.
- One set of quality standards and one check command for every folder.
- Changes reach `main` only through a pull request with passing checks.
- Scripts do anything that can be done deterministically; AI is used only at the edges.

The tools are replaceable examples: DuckDB, dbt, Cube and Streamlit for the data work; `uv`,
Ruff, SQLFluff, yamllint, pytest, pre-commit and GitHub Actions for development.

## Layout

| Folder | Work that belongs there |
|---|---|
| [`analytics-platform/`](analytics-platform/README.md) | Shared libraries, scripts, standards |
| [`domains/`](domains/registry.yml) | Which business domains exist, who owns them, how they work |
| [`tasks/`](tasks/registry.yml) | Which task folders exist and how each is organized |
| [`data-ingestion/`](data-ingestion/README.md) | Source-to-warehouse pipelines |
| [`data-modeling/`](data-modeling/README.md) | dbt models |
| [`semantic-modeling/`](semantic-modeling/README.md) | Cube semantic layer |
| [`business-intelligence/`](business-intelligence/README.md) | Dashboards and write tools |
| [`data-analysis/`](data-analysis/README.md) | One-off analyses |
| [`data-pulls/`](data-pulls/README.md) | Custom data requests |
| [`predictive-modeling/`](predictive-modeling/README.md) | Rule engines and machine learning |
| [`reverse-etl/`](reverse-etl/README.md) | Deliverables produced from warehouse data |
| [`_data-generation/`](_data-generation/README.md) | Synthetic source data |
| `_example-requests/` | Made-up requests that test the planner, part of the demo |
| `_example-sops/` | Made-up procedures and standards, part of the demo |

## Setup

You need [git](https://git-scm.com/) and [`uv`](https://docs.astral.sh/uv/), which installs the
right Python version itself. No container runtime is needed.

```sh
git clone https://github.com/Max-Garza/analytics-factory.git
cd analytics-factory
uv sync
uv run pre-commit install
```

<!-- tasks:begin -->
Cube also needs [Node.js](https://nodejs.org/) 20 or later and its own packages:

```sh
npm ci --prefix semantic-modeling
```

<!-- tasks:end -->
Check that everything works, then generate the [source data](_data-generation/README.md):

```sh
uv run python analytics-platform/scripts/check.py
uv run python -m data_generation generate
```

<!-- tasks:begin -->
Then run the pipeline:

```sh
uv run python analytics-platform/scripts/pipeline.py run
```

It [loads the sources](data-ingestion/README.md), [builds and tests the
models](data-modeling/README.md) and, only if all of that succeeds, publishes each mart to
`data/published/` as Parquet. To query the metrics, [start Cube](semantic-modeling/README.md#run-it):

```sh
uv run python analytics-platform/scripts/pipeline.py serve
```

[Dashboards and write tools](business-intelligence/README.md) are Streamlit apps, run on this
machine only. For example:

```sh
uv run python -m streamlit run business-intelligence/templates/dashboard/app.py
```

<!-- tasks:end -->
## Workflow

1. Create a feature branch: `git switch -c <name>`.
2. Make the change. Follow the
   [engineering standards](analytics-platform/docs/engineering-standards.md).
3. Run the check command. It changes no source files; `uv run ruff format .` and
   `uv run ruff check --fix .` fix much of what it reports for Python.
4. Commit and open a pull request. CI runs the same check command.

This applies to every change. A pull request that builds a request's sub-issue also follows
[the analytics factory](#the-analytics-factory): it serves exactly one sub-issue, says so in its
body, and uses no closing keyword.

<!-- tasks:begin -->
The check command also runs the whole pipeline on a small temporary data set, leaving `data/`
alone.

<!-- tasks:end -->
The local hooks refuse commits on `main` and run the checks, but they can be skipped. What
actually protects `main` is a GitHub ruleset, applied once by a repository administrator
with the [`gh`](https://cli.github.com/) CLI:

```sh
uv run python analytics-platform/scripts/protect_main.py
```

It requires one approving review. If you are the only maintainer, add `--approvals 0`.
GitHub does not offer rulesets for private repositories on every plan.

## The analytics factory

Request work follows one flow, from a business user's words to merged and verified work. Each step
leaves a record on GitHub that the next one starts from:

1. **Request.** [An interview](analytics-platform/README.md#requests) with Claude
   (`/platform:request-interview`) turns what a business user wants into a brief.
2. **Issue.** A script turns the brief into a GitHub issue. A request too vague to plan is labeled
   `needs-clarification` and raised to the code owners of its domain.
3. **Plan.** Claude (`/platform:request-plan`) matches the request to what the repository already
   has, and scripts check the result and work out the order. [The plan](analytics-platform/README.md#plans)
   is a comment on the issue: what is reused, what to build and in which order. If no source has
   the data, it asks instead.
4. **Approval.** A code owner [approves the plan](analytics-platform/README.md#approval) by
   commenting the line it shows. Only a person does this.
5. **Sub-issues.** A workflow turns each piece of work into a sub-issue of the request, blocked by
   the work it waits for.
6. **Pull requests.** Claude (`/platform:work-build`) [builds each sub-issue](analytics-platform/README.md#building-a-sub-issue)
   into one pull request, with a `Work for #<sub-issue>` line.
7. **Review.** A person reviews and merges each pull request. A workflow then runs the remaining
   [stages](analytics-platform/README.md#work), closes the sub-issue, and tells the request once all
   of its work is done. A person closes the request once the requester agrees.

People steer a request in its comments: they clarify a vague one, ask for a change or answer a
question, and a new version of the brief or the plan takes it in.
[The analytics factory](analytics-platform/docs/analytics-factory.md) explains each step, who acts,
and how to run a request from start to end.

Each step starts only when someone runs it: nothing plans or builds a request by itself, and
publishing and monitoring are simulated. The [limitations](analytics-platform/docs/limitations.md) say
what a real factory would still have to solve. All requests here are made up.
`_example-requests/` holds made-up requests that test the planner, and says how to walk each path a
request can take on GitHub. Tests follow the same paths against a simulated GitHub.

### Trying it in your own copy

The workflows act on your copy's own issues, so a fork or a copy made with **Use this template**
needs a few things first. Without them, issues cannot be created, every approval is refused or no
pull request can merge.

1. Turn on **Issues** under **Settings**, **General**, **Features**, if it is off. A fork starts
   with it off.
2. On the **Actions** tab, allow workflows to run, if GitHub asks. A fork asks before running any.
3. Make yourself the owner. In `domains/registry.yml`, replace every handle under
   `platform_owners` and `code_owners` with your own GitHub handle, then regenerate the code
   owners:

   ```sh
   uv run python analytics-platform/scripts/manage.py codeowners
   uv run python analytics-platform/scripts/manage.py validate
   ```

   Commit both files to the default branch, through a pull request as in [Workflow](#workflow).
   Approvals are checked against the registry there, so a change left on a branch does not count.
4. Install the [`gh`](https://cli.github.com) CLI, version 2.108.0 or later, and sign in with
   `gh auth login`. Older versions cannot create sub-issues. If the checkout has more than one
   GitHub remote, such as a copy that also tracks the original, choose the one requests belong to
   with `gh repo set-default <owner/name>`: the scripts refuse until it is chosen, because `gh`
   would otherwise pick one itself.
5. Protect `main` with the ruleset, as in [Workflow](#workflow). It makes the `check` and `work`
   checks required.
6. Allow the work check to run. It uses `pull_request_target`, which GitHub blocks on public
   repositories by default, so until it is allowed no pull request can merge, and its runs end in
   `startup_failure`. [The platform README](analytics-platform/README.md#work) says how.

Then follow a request through by hand. Until the demo is cleared, the walk in
`_example-requests/README.md` takes you through each path a request can take.

## Domains and ownership

A domain is a distinct part of the business. The demo ships with one, `hr`. Every repository
also has `master`, which is reserved for master data and shared concepts. [`domains/registry.yml`](domains/registry.yml)
names each domain's owners, and [`tasks/registry.yml`](tasks/registry.yml) says where in each
task folder the domain folders belong.

Work lives in `<task>/<domain>/<work>/` (some tasks add a sub-type above the domain), and that
domain is its primary owner. When another domain depends on it, add an `ownership.yml` to the
work folder:

```yaml
secondary_domains:
  - master
```

It applies to everything beneath that folder, unless a deeper `ownership.yml` replaces it.

### Folders organized by source

Some work is organized by source system instead of by domain, such as ingestion. The task
registry names those locations under `source_folders`. The path does not say who owns each
folder inside them, so its `ownership.yml` must:

```yaml
primary_domain: master
secondary_domains:  # optional
  - hr
```

Only a source folder may name a `primary_domain`. Folders beneath it inherit that primary and
may declare their own `secondary_domains`.

### Source documents

A domain or task can depend on documents, such as a procedure or an engineering standard. Its
registry entry lists them, each a file or a folder inside the repository:

```yaml
source_documents:
  - _example-sops/hr   # a folder or a file
```

`reviewed.yml`, beside the entry's documentation, records each document as someone last
reviewed it. A script compares the two, without AI. When something differs, look at the change,
update what it affects and record the review in the same pull request. The `domain-sync` and
`task-sync` [Claude skills](analytics-platform/README.md#claude-skills) guide you through that;
by hand:

```sh
uv run python analytics-platform/scripts/source_documents.py status
uv run python analytics-platform/scripts/source_documents.py diff domains/<slug>
uv run python analytics-platform/scripts/source_documents.py record domains/<slug>
```

`record` also takes paths, to record only some documents. A document awaiting review never
fails the check command.

Every Monday the [source documents workflow](.github/workflows/source-documents.yml) keeps one
GitHub issue, labeled `source-documents`, listing what awaits review and mentioning its code
owners. It closes the issue once nothing is left, needs no API key, and never records a review.
On a pull request that changes the workflow, the scripts, the registries or the documents, it
only shows what it would do, in the run's summary. To run it by hand:

```sh
gh workflow run source-documents.yml
```

GitHub pauses scheduled workflows in a public repository after 60 days without activity; turn
it back on from the Actions tab.

### Commands

[Claude skills](analytics-platform/README.md#claude-skills) can guide you through adding,
editing, deleting and syncing domains and tasks. To run the commands yourself, use
`uv run python analytics-platform/scripts/manage.py <command>`:

| Command | What it does |
|---|---|
| `validate` | Lists every inconsistency. The check command runs the same validation |
| `sync` | Creates missing domain folders and regenerates code owners and the [request skills' references](analytics-platform/README.md#requests) |
| `codeowners` | Regenerates `.github/CODEOWNERS`; run it after changing an `ownership.yml` |
| `domain onboard <slug> --name <name> --description <text> --business-owner <role> <name> <email> --code-owner <@handle>` | Adds a domain and its folders |
| `domain delete <slug>` | Lists what would be removed; add `--yes` to remove it |
| `task onboard <slug> --description <text> --track <persistent\|ad_hoc>` | Adds a task; see `--domain-folders` in its `--help` |
| `task delete <slug>` | Lists what would be removed; add `--yes` to remove it |
| `demo clear` | Lists what [clearing the demo](#clearing-the-demo) would change; add `--yes` to apply |
| `demo clear --tasks` | The same, and [every task goes too](#clearing-the-tasks-too) |

Deleting is refused while work elsewhere declares the domain as secondary, a source folder
declares it as primary, or a file elsewhere mentions one of its paths; the message names each
line to change first. Only full paths are
recognised, so a relative link such as `../<domain>/` is not caught. `master` cannot be deleted.

Deleting a task also removes it from the workspace in `pyproject.toml`, and is refused while
another project depends on its package. Run `uv lock` afterwards.

### Clearing the demo

To start your own repository from this one, choose **Use this template** on GitHub, clone the
result and follow the [setup](#setup) from `uv sync`. On a feature branch, clear the demo:

```sh
uv run python analytics-platform/scripts/manage.py demo clear
uv run python analytics-platform/scripts/manage.py demo clear --yes
```

The first lists the changes; the second applies them. It removes the `hr` domain with its
documentation and work, resets `master` to what a newly added domain has, deletes the source
folders either of them owns, deletes `data/`, `_example-requests/` and `_example-sops/`, and stops
other entries listing anything it removed. It also deletes the `cleared-demo.yml` workflow, which
tries these steps on every pull request here and would have nothing left to clear.
The structure, the platform and the data generator are untouched, so you can still generate the
demo data. It refuses once `hr` is gone, and while anything it would keep depends on what it
would remove.

#### Clearing the tasks too

To bring your own tools and kinds of work, add `--tasks`:

```sh
uv run python analytics-platform/scripts/manage.py demo clear --tasks
uv run python analytics-platform/scripts/manage.py demo clear --tasks --yes
uv lock
uv sync
```

This also removes every registered task, including any you added, and the scripts, libraries,
settings and instructions that only serve them. The registries, ownership, checks, Claude skills
and data generator stay, ready for your first `domain onboard` and `task onboard`. It is for
starting out: use it instead of `demo clear`, not after it. It refuses while any domain besides
`hr` and `master` is registered.

### Copying this structure

A copy gets the files but none of the GitHub settings, so `main` starts unprotected: apply the
ruleset as described under [Workflow](#workflow).

Replace the handles in `domains/registry.yml` with your own and run `codeowners`: GitHub
ignores owners who have no access to the repository, and approvals of plans would all be refused.
[Trying it in your own copy](#trying-it-in-your-own-copy) lists the other settings a copy needs.

Replace the business owners too; the demo's are made up. Whatever you put there is public in a
public repository and stays in its history, even after you change it.

Code owners are listed but their review is not required, because a single maintainer cannot
approve their own pull request. With more than one maintainer, set `require_code_owner_review`
to `True` in `analytics-platform/scripts/protect_main.py` and run that script again.

<!-- tasks:begin -->
## Using the semantic model (suggested, not enforced)

- Prefer Cube for business metrics, so the same number matches everywhere.
- Reading marts directly is reasonable for row-level work, such as record lists, model
  training data and bulk extracts.
- Avoid reading raw or staging tables downstream, except for work like data quality analysis.
- If Cube controls access to sensitive data, remember that direct reads bypass it.

<!-- tasks:end -->
## License

[MIT](LICENSE)
