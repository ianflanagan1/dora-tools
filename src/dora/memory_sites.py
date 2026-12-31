"""Bitbucket and Jira held in memory, for the checks' tests to stand in for the API clients that
repo_tools' api.connect and jira_tools' session.connect return: a repository that meets every
Bitbucket requirement and a site that meets every Jira one, until a test changes them. Only test
code builds them."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import final

from cli_kit.outcome import Precondition
from jira_tools.api import LinkType, User
from repo_tools.bitbucket import api as bitbucket

from dora.project import Settings

SETTINGS = Settings(
    production="production",
    failure_label="production-failure",
    production_branch="main",
    integration_branches=(),
    doc="docs/dora-metrics.md",
)
"""A project's settings, for a test to change with dataclasses.replace."""


@final
class FakeBitbucket:
    """A repo that meets every Bitbucket requirement until a test changes it."""

    def __init__(self) -> None:
        self.enabled: bool | None = True  # None: reading the setting is forbidden
        self.runs: list[dict[str, object]] = [{"uuid": "{1}"}]
        self.environment_names = ["Test", "Staging", "Production"]
        self.main_branch = "main"
        self.files = {("main", "bitbucket-pipelines.yml"): "      deployment: production\n"}
        self.pulls: list[dict[str, object]] = []
        self.by_hash: dict[str, dict[str, object]] = {}
        self.forbidden: set[str] = set()
        self.squashed: dict[str, str] = {}  # each source commit a merge didn't keep: its target

    def _guard(self, what: str) -> None:
        if what in self.forbidden:
            raise bitbucket.Forbidden("Bitbucket answered 403.")

    def pipelines_enabled(self, _repo: str) -> bool:
        if self.enabled is None:
            raise bitbucket.Forbidden("Bitbucket answered 403.")
        return self.enabled

    def pipelines(self, _repo: str) -> Iterator[dict[str, object]]:
        return iter(self.runs)

    def environments(self, _repo: str) -> list[dict[str, object]]:
        self._guard("environments")
        return [{"name": name} for name in self.environment_names]

    def file(self, _repo: str, revision: str, path: str) -> str | None:
        return self.files.get((revision, path))

    def repository(self, repo: str) -> dict[str, object] | None:
        self._guard("repository")
        return {"full_name": repo, "mainbranch": {"name": self.main_branch}}

    def deployments(self, _repo: str) -> Iterator[dict[str, object]]:
        return iter([])

    def merged_pull_requests(
        self, _repo: str, _updated_since: str, _base: str | None
    ) -> Iterator[dict[str, object]]:
        self._guard("pullrequests")
        return iter(self.pulls)

    def commit(self, _repo: str, revision: str) -> dict[str, object]:
        return self.by_hash[revision]

    def commits(self, _repo: str, include: str, exclude: str) -> Iterator[dict[str, object]]:
        """The commits in include and not exclude: a source's head squashed into exclude is
        one of them."""
        found: list[dict[str, object]] = []
        if self.squashed.get(include) == exclude:
            found.append({"hash": include})
        return iter(found)

    def merge(
        self,
        number: int,
        source: str,
        target: str,
        *,
        parents: int = 1,
        message: str | None = None,
        title: str | None = None,
        squashed: bool = False,
        opened: datetime,
        merged: datetime,
    ) -> None:
        """Records a merged pull request and its merge commit. squashed: the merge didn't keep
        the source's commits."""
        sha = f"{number:012d}".ljust(40, "0")  # unique in its first 12, as short hashes are
        self.pulls.append(
            {
                "id": number,
                "title": title or f"PR {number}",
                "source": {"branch": {"name": source}, "commit": {"hash": f"head{number}"}},
                "destination": {"branch": {"name": target}},
                "created_on": opened.isoformat(),
                "merge_commit": {"hash": sha[:12]},
            }
        )
        if squashed:
            self.squashed[f"head{number}"] = target
        self.by_hash[sha[:12]] = {
            "hash": sha,
            "date": merged.isoformat(),
            "parents": [{"hash": "p"}] * parents,
            "message": message or f"Merged in {source} (pull request #{number})\n\nPR {number}",
        }


@final
@dataclass
class FakeIssue:
    """An issue on the fake Jira site, given to the checks as Jira's JSON gives it."""

    key: str
    created: str
    """When it was created, as Jira writes it."""
    label: str
    done: bool
    caused_by: str | None
    """The key of the issue linked to it as its cause."""

    def json(self) -> dict[str, object]:
        links: list[dict[str, object]] = []
        if self.caused_by:
            links.append(
                {
                    "type": {"name": "Causes", "inward": "is caused by", "outward": "causes"},
                    "inwardIssue": {"key": self.caused_by},
                }
            )
        return {
            "key": self.key,
            "fields": {
                "summary": f"Failure {self.key}",
                "created": self.created,
                "labels": [self.label],
                "status": {"statusCategory": {"key": "done" if self.done else "new"}},
                "issuelinks": links,
            },
        }


@final
class FakeJira:
    """A Jira site that meets every Jira requirement until a test changes it."""

    def __init__(self) -> None:
        self.spaces = {"KAN": "Kanban"}
        self.types = [
            LinkType("1", "Relates", "relates to", "relates to"),
            LinkType("2", "Causes", "is caused by", "causes"),
        ]
        self.fields = ["Summary", "Detected"]
        self.issues: list[FakeIssue] = []
        self.links: dict[str, list[dict[str, object]]] = {}
        self.signed_in = True

    def space_name(self, space: str) -> str | None:
        return self.spaces.get(space)

    def link_types(self) -> list[LinkType]:
        return self.types

    def field_names(self) -> list[str]:
        return self.fields

    def myself(self) -> User:
        if not self.signed_in:
            raise Precondition("No Jira API token is stored.", "Create one at …")
        return User("1", "Ian Flanagan")

    def with_label(self, _space: str, label: str) -> list[dict[str, object]]:
        return [i.json() for i in self.issues if i.label == label]

    def web_links(self, key: str) -> list[dict[str, object]] | None:
        return self.links.get(key, [])

    def failure(
        self,
        key: str,
        created: datetime,
        *,
        done: bool = False,
        caused_by: str | None = None,
        label: str = "production-failure",
    ) -> None:
        """Records a production failure issue."""
        self.issues.append(FakeIssue(key, created.isoformat(), label, done, caused_by))
