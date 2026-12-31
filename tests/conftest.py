"""A fake Bitbucket and Jira for the checks, and a project made from them. And no test's git
sees the variables a git hook sets."""

from datetime import UTC, datetime

import pytest
from repo_tools.bitbucket.git_host_api import Bitbucket

from dora.checks import Context
from dora.memory_sites import SETTINGS, FakeBitbucket, FakeJira
from dora.project import Project, Ref

SINCE = datetime(2026, 7, 1, tzinfo=UTC)

GIT_HOOK_VARIABLES = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_PREFIX",
    "GIT_EDITOR",
    "GIT_AUTHOR_NAME",
    "GIT_AUTHOR_EMAIL",
    "GIT_AUTHOR_DATE",
    "GIT_COMMITTER_NAME",
    "GIT_COMMITTER_EMAIL",
    "GIT_COMMITTER_DATE",
)


@pytest.fixture(autouse=True)
def no_git_hook_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    """A git hook runs with variables that point git at the repository being committed, and fix
    the commit's author and date. Inside the hook they would reach the tests' own repositories."""
    for name in GIT_HOOK_VARIABLES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def bitbucket_fake() -> FakeBitbucket:
    return FakeBitbucket()


@pytest.fixture
def jira_fake() -> FakeJira:
    return FakeJira()


TRACKER = """\
version = 1
kind = "jira"
site = "me.atlassian.net"
space = "KAN"
issue_type = "Task"
labels = []
stages = {}
"""
DORA = """\
version = 2
production-deployment-environment = "production"
production-failure-issue-label = "production-failure"
production-deploys-from-branch = "main"
branches-gathering-changes-before-production = []
team-metrics-document = "docs/dora-metrics.md"
"""


@pytest.fixture
def ctx(bitbucket_fake: FakeBitbucket, jira_fake: FakeJira) -> Context:
    """A project on the fake Bitbucket, committing the team's document and its settings."""
    bitbucket_fake.files[("main", "docs/dora-metrics.md")] = "# DORA metrics\n"
    bitbucket_fake.files[("main", ".config/ianf-tracker.toml")] = TRACKER
    bitbucket_fake.files[("main", ".config/ianf-dora.toml")] = DORA
    project = Project(Ref("bitbucket.org", "team/app"), "main", SETTINGS, (), TRACKER)
    git_host = Bitbucket(bitbucket_fake)
    return Context(project, SINCE, git_host, bitbucket_client=bitbucket_fake, jira_client=jira_fake)
