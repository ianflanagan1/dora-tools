"""A fake Bitbucket and Jira for the checks, and a project made from them."""

from datetime import UTC, datetime

import pytest
from repo_tools.bitbucket.git_host_api import Bitbucket

from dora.checks import Context
from dora.memory_sites import FakeBitbucket, FakeJira
from dora.project import Project, Ref, Settings

SINCE = datetime(2026, 7, 1, tzinfo=UTC)


@pytest.fixture
def bitbucket_fake() -> FakeBitbucket:
    return FakeBitbucket()


@pytest.fixture
def jira_fake() -> FakeJira:
    return FakeJira()


TRACKER = 'version = 1\nsite = "me.atlassian.net"\nspace = "KAN"\n'
DORA = 'version = 1\nproduction = "production"\n'


@pytest.fixture
def ctx(bitbucket_fake: FakeBitbucket, jira_fake: FakeJira) -> Context:
    """A project on the fake Bitbucket, committing the team's document and its settings."""
    bitbucket_fake.files[("main", "docs/dora-metrics.md")] = "# DORA metrics\n"
    bitbucket_fake.files[("main", ".config/ianf-tracker.toml")] = TRACKER
    bitbucket_fake.files[("main", ".config/ianf-dora.toml")] = DORA
    project = Project(
        Ref("bitbucket.org", "team/app"), "main", Settings(production="production"), (), TRACKER
    )
    git_host = Bitbucket(bitbucket_fake)
    return Context(project, SINCE, git_host, bitbucket_client=bitbucket_fake, jira_client=jira_fake)
