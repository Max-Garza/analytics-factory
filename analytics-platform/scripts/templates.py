"""Starting content for the files that onboarding creates."""

import posixpath

DOMAIN_DOCUMENTS = ("README.md", "process-decisions.md", "architecture-decisions.md")

_NOTHING = "Nothing recorded yet."


def domain_documents(slug: str, name: str) -> dict[str, str]:
    """Build a new domain's documentation, keyed by repository path.

    The description and owners are left out on purpose: the registry is their one home.
    """
    contents = (
        f"# {name}\n\n"
        "Description and owners are in the [domain registry](../registry.yml).\n\n"
        f"## Current process\n\n{_NOTHING}\n\n"
        f"## Source documents\n\n{_NOTHING}\n\n"
        "## Decisions\n\n"
        "- [Process decision log](process-decisions.md)\n"
        "- [Architecture decision log](architecture-decisions.md)\n",
        f"# {name}: process decisions\n\n{_NOTHING} Add the newest entry first, with its date.\n",
        f"# {name}: architecture decisions\n\n"
        f"{_NOTHING} Add the newest entry first, with its date.\n",
    )
    return {
        f"domains/{slug}/{file}": text
        for file, text in zip(DOMAIN_DOCUMENTS, contents, strict=True)
    }


def domain_folder_readme(folder: str, slug: str, name: str) -> str:
    """Build the README that describes, and keeps in git, one domain's folder in a task."""
    link = posixpath.relpath(f"domains/{slug}/README.md", folder)
    return (
        f"# {name}\n\n"
        f"Work owned by this domain. See the [domain documentation]({link}).\n\n"
        "To share a piece of work with another domain, add an `ownership.yml` to its folder.\n"
    )


def task_folder_readme(title: str, description: str) -> str:
    """Build the README that says what belongs in a new task folder."""
    return f"# {title}\n\n{description}\n"


def task_document(slug: str, title: str) -> str:
    """Build a new task's documentation."""
    return (
        f"# {title}\n\n"
        f"What belongs in this task is described in [its folder](../../{slug}/README.md).\n\n"
        f"## Tools and architecture\n\n{_NOTHING}\n\n"
        "## Development and approval\n\n"
        "The repository-wide [workflow](../../README.md#workflow) applies.\n\n"
        f"## Source documents\n\n{_NOTHING}\n"
    )
