"""Production failures as the tracker records them: issues marked with the failure label (T2),
each with its causes (H5), as plain records whichever tracker it is. Jira is the only tracker so
far; another would read its own issues into the same records.
"""

import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, final

from cli_kit.outcome import Precondition
from jira_tools import config as jira_config
from jira_tools import session as jira_session
from jira_tools.api import Jira
from jira_tools.json_values import at, mapping, mappings, text
from repo_settings import Invalid

from dora.project import Project

CAUSED_BY = "is caused by"


class Issues(Protocol):
    """What the tracker's failures are read through: Jira's API client, jira_tools.api.Jira."""

    def with_label(self, space: str, label: str, /) -> list[dict[str, object]]: ...

    def web_links(self, key: str, /) -> list[dict[str, object]] | None: ...


@final
@dataclass(frozen=True)
class Cause:
    kind: str
    """"issue", the key of the issue whose work introduced the failure, or "link", a web link
    to the commit or pull request that did."""
    target: str


@final
@dataclass(frozen=True)
class Failure:
    key: str
    summary: str
    created_at: datetime
    """When it was recorded, taken as when it was detected."""
    done: bool
    causes: tuple[Cause, ...] = ()


@final
@dataclass(frozen=True)
class Issue:
    """A production failure as the tracker lists it, before its web links are read."""

    key: str
    summary: str
    created_at: datetime
    """When it was recorded, taken as when it was detected, in UTC."""
    done: bool
    caused_by: tuple[str, ...]
    """The keys of the issues linked to it as its cause."""


def settings(project: Project) -> jira_config.Config:
    """The settings in the project's committed .config/ianf-tracker.toml."""
    if project.tracker is None:
        raise Precondition(f"No {jira_config.FILE} on {project.main_branch}.")
    if isinstance(project.tracker, Invalid):
        raise Precondition(project.tracker.message, *project.tracker.details)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "ianf-tracker.toml"
        _ = path.write_text(project.tracker)
        return jira_config.load(path)


def connect(tracker: jira_config.Config) -> Jira:
    return jira_session.connect(tracker)


def issues(jira: Issues, space: str, label: str) -> list[Issue]:
    """Every issue in space with label, newest first, with the issues linked as its causes."""
    return [_issue(issue) for issue in jira.with_label(space, label)]


def web_causes(jira: Issues, key: str) -> list[str]:
    """The URLs of the issue's web links titled as its cause."""
    return [
        text(at(web_link, "object", "url"))
        for web_link in jira.web_links(key) or []
        if text(at(web_link, "object", "title")).casefold().startswith("caused by")
    ]


def failures(jira: Issues, space: str, label: str) -> list[Failure]:
    """Every issue in space with label, as a failure with its causes, newest first."""
    return [
        Failure(
            key=issue.key,
            summary=issue.summary,
            created_at=issue.created_at,
            done=issue.done,
            causes=(
                *(Cause("issue", key) for key in issue.caused_by),
                *(Cause("link", url) for url in web_causes(jira, issue.key)),
            ),
        )
        for issue in issues(jira, space, label)
    ]


def _issue(issue: dict[str, object]) -> Issue:
    fields = mapping(issue.get("fields"))
    return Issue(
        key=text(issue.get("key")),
        summary=text(fields.get("summary")),
        created_at=datetime.fromisoformat(text(fields.get("created"))).astimezone(UTC),
        done=at(fields, "status", "statusCategory", "key") == "done",
        caused_by=tuple(
            text(at(link, "inwardIssue", "key"))
            for link in mappings(fields.get("issuelinks"))
            if "inwardIssue" in link and text(at(link, "type", "inward")).casefold() == CAUSED_BY
        ),
    )
