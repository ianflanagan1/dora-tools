"""Syncing a repository into the store, from a fake git host and the tracker's failures."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import final, override

import msgspec
import pytest
from repo_tools.git_host_api import Commit, Deployment, GitHostApi, PullRequest, Status

from dora.memory_sites import SETTINGS
from dora.project import Project, Ref
from dora.store import Store
from dora.sync import sync
from dora.tracker import Cause, Failure

NOW = datetime(2026, 10, 1, 12, tzinfo=UTC)
PROJECT = Project(Ref("bitbucket.org", "team/app"), "main", SETTINGS)


def ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


@final
class FakeGitHostApi(GitHostApi):
    """A git host whose history is a line of commits, oldest first: c1, c2, c3, …"""

    name = "Fake"

    def __init__(self) -> None:
        self.history = [f"c{n}" for n in range(1, 10)]
        self.deployed: list[Deployment] = []
        self.pulls: list[PullRequest] = []
        self.asked_since: list[datetime] = []

    def deploy(
        self, number: int, commit: str, days_ago: float, status: Status = Status.SUCCEEDED
    ) -> None:
        start = ago(days_ago)
        finish = None if status == Status.IN_PROGRESS else start + timedelta(minutes=5)
        self.deployed.append(
            Deployment(f"d{number}", "Production", commit, status, start, finish, "https://x")
        )

    @override
    def full_name(self, repo: str) -> str:
        return repo

    @override
    def url(self, repo: str) -> str:
        return f"git@fake.example:{repo}.git"

    @override
    def main_branch(self, repo: str) -> str:
        return "main"

    @override
    def file(self, repo: str, revision: str, path: str) -> str | None:
        return None

    @override
    def environments(self, repo: str) -> list[str]:
        return ["Production"]

    @override
    def deployments(self, repo: str, environment: str, since: datetime) -> list[Deployment]:
        assert environment == "production"
        self.asked_since.append(since)
        return [d for d in self.deployed if d.started_at >= since]

    @override
    def merged_pull_requests(
        self, repo: str, since: datetime, base: str | None = None
    ) -> list[PullRequest]:
        return [p for p in self.pulls if p.merged_at >= since]

    @override
    def commits_between(self, repo: str, base: str, head: str) -> list[Commit]:
        """The commits after base up to head, newest first: none when head isn't after base."""
        start, end = self.history.index(base), self.history.index(head)
        return [
            Commit(sha, ago(30 - n), f"Change {sha}", merge=False)
            for n, sha in enumerate(self.history)
            if start < n <= end
        ][::-1]


@pytest.fixture
def store(tmp_path: Path) -> Iterator[Store]:
    store = Store(tmp_path / "dora" / "dora.sqlite")
    yield store
    store.close()


@pytest.fixture
def git_host() -> FakeGitHostApi:
    return FakeGitHostApi()


def rows(store: Store, query: str) -> list[tuple[object, ...]]:
    return msgspec.convert(store.db.execute(query).fetchall(), type=list[tuple[object, ...]])


def test_the_store_is_created_with_its_folder(tmp_path: Path):
    Store(tmp_path / "a" / "b" / "dora.sqlite").close()
    assert (tmp_path / "a" / "b" / "dora.sqlite").is_file()


def test_records_production_deployments(store: Store, git_host: FakeGitHostApi):
    git_host.deploy(1, "c2", 3)
    synced = sync(store, PROJECT, git_host, [], NOW)
    assert synced.deployments == 1
    assert rows(store, "SELECT id, commit_sha, status FROM deployments") == [
        ("d1", "c2", "succeeded")
    ]


def test_syncing_again_records_nothing_new(store: Store, git_host: FakeGitHostApi):
    git_host.deploy(1, "c2", 3)
    _ = sync(store, PROJECT, git_host, [], NOW)
    synced = sync(store, PROJECT, git_host, [], NOW + timedelta(hours=1))
    assert (synced.deployments, synced.updated, synced.lines()) == (0, 0, [])


def test_a_deployment_that_finished_since_is_updated(store: Store, git_host: FakeGitHostApi):
    git_host.deploy(1, "c2", 1, status=Status.IN_PROGRESS)
    _ = sync(store, PROJECT, git_host, [], NOW)
    git_host.deployed.clear()
    git_host.deploy(1, "c2", 1)
    assert sync(store, PROJECT, git_host, [], NOW + timedelta(hours=1)).updated == 1
    assert rows(store, "SELECT status FROM deployments") == [("succeeded",)]


def test_each_deployment_ships_the_commits_since_the_previous_one(
    store: Store, git_host: FakeGitHostApi
):
    git_host.deploy(1, "c2", 5)
    git_host.deploy(2, "c5", 3)
    _ = sync(store, PROJECT, git_host, [], NOW)
    assert rows(store, "SELECT sha FROM shipped WHERE deployment_id = 'd2' ORDER BY sha") == [
        ("c3",),
        ("c4",),
        ("c5",),
    ]
    assert rows(store, "SELECT shipped_from, rollback FROM deployments WHERE id = 'd2'") == [
        ("c2", 0)
    ]


def test_the_first_deployment_on_record_ships_nothing_known(store: Store, git_host: FakeGitHostApi):
    git_host.deploy(1, "c2", 5)
    _ = sync(store, PROJECT, git_host, [], NOW)
    assert rows(store, "SELECT first, shipped_from FROM deployments") == [(1, None)]
    assert rows(store, "SELECT count(*) FROM shipped") == [(0,)]


def test_deploying_an_older_commit_is_a_rollback(store: Store, git_host: FakeGitHostApi):
    git_host.deploy(1, "c3", 5)
    git_host.deploy(2, "c5", 3)
    git_host.deploy(3, "c3", 1)
    _ = sync(store, PROJECT, git_host, [], NOW)
    assert rows(store, "SELECT rollback FROM deployments WHERE id = 'd3'") == [(1,)]
    assert rows(store, "SELECT count(*) FROM shipped WHERE deployment_id = 'd3'") == [(0,)]


def test_redeploying_the_same_commit_ships_nothing_and_is_no_rollback(
    store: Store, git_host: FakeGitHostApi
):
    git_host.deploy(1, "c3", 5)
    git_host.deploy(2, "c3", 3)
    _ = sync(store, PROJECT, git_host, [], NOW)
    assert rows(store, "SELECT shipped_from, rollback FROM deployments WHERE id = 'd2'") == [
        ("c3", 0)
    ]


def test_failed_deployments_are_recorded_but_ship_nothing(store: Store, git_host: FakeGitHostApi):
    git_host.deploy(1, "c2", 5)
    git_host.deploy(2, "c4", 3, status=Status.FAILED)
    git_host.deploy(3, "c5", 1)
    _ = sync(store, PROJECT, git_host, [], NOW)
    assert rows(store, "SELECT shipped_from FROM deployments WHERE id = 'd2'") == [(None,)]
    assert rows(store, "SELECT shipped_from FROM deployments WHERE id = 'd3'") == [("c2",)]


def test_the_first_sync_reads_back_ninety_days(store: Store, git_host: FakeGitHostApi):
    _ = sync(store, PROJECT, git_host, [], NOW)
    assert git_host.asked_since == [ago(90)]


def test_since_overrides_how_far_back_it_reads(store: Store, git_host: FakeGitHostApi):
    _ = sync(store, PROJECT, git_host, [], NOW, since=ago(400))
    assert git_host.asked_since == [ago(400)]


def test_a_later_sync_reads_back_two_weeks_before_the_last(store: Store, git_host: FakeGitHostApi):
    _ = sync(store, PROJECT, git_host, [], NOW)
    _ = sync(store, PROJECT, git_host, [], NOW + timedelta(days=1))
    assert git_host.asked_since[1] == NOW - timedelta(days=14)


def test_a_gap_longer_than_bitbucket_lists_deployments_is_warned_of(
    store: Store, git_host: FakeGitHostApi
):
    _ = sync(store, PROJECT, git_host, [], NOW)
    synced = sync(store, PROJECT, git_host, [], NOW + timedelta(days=20))
    assert synced.warnings == [
        "The last sync was 20 days ago: deployments from before 2026-10-07 may no longer be"
        + " listed, and are lost."
    ]


def test_records_merged_pull_requests_once(store: Store, git_host: FakeGitHostApi):
    git_host.pulls.append(
        PullRequest(7, "KAN-20 Fix it", "me", "main", ago(3), ago(2), "c4", "https://x/7")
    )
    assert sync(store, PROJECT, git_host, [], NOW).pulls == 1
    assert sync(store, PROJECT, git_host, [], NOW + timedelta(hours=1)).pulls == 0
    assert rows(store, "SELECT number, title, merge_commit FROM pull_requests") == [
        (7, "KAN-20 Fix it", "c4")
    ]


def test_records_failures_with_their_causes_as_the_tracker_has_them_now(
    store: Store, git_host: FakeGitHostApi
):
    failure = Failure(
        "KAN-20",
        "Checkout fails",
        ago(2),
        done=False,
        causes=(Cause("link", "https://x/commits/c3"),),
    )
    assert sync(store, PROJECT, git_host, [failure], NOW).failures == 1
    fixed = Failure(
        "KAN-20", "Checkout fails", ago(2), done=True, causes=(Cause("issue", "KAN-7"),)
    )
    assert sync(store, PROJECT, git_host, [fixed], NOW + timedelta(hours=1)).failures == 0
    assert rows(store, "SELECT key, done FROM failures") == [("KAN-20", 1)]
    assert rows(store, "SELECT kind, target FROM causes") == [("issue", "KAN-7")]


def test_repositories_are_kept_apart_in_one_file(store: Store, git_host: FakeGitHostApi):
    git_host.deploy(1, "c2", 3)
    other = Project(Ref("bitbucket.org", "team/other"), "main", SETTINGS)
    _ = sync(store, PROJECT, git_host, [], NOW)
    _ = sync(store, other, git_host, [], NOW)
    assert rows(
        store,
        """SELECT r.name, count(*) FROM deployments d JOIN repos r ON r.id = d.repo_id
        GROUP BY r.name ORDER BY r.name""",
    ) == [("team/app", 1), ("team/other", 1)]


def test_a_sync_that_fails_records_nothing_and_isnt_counted_as_the_last(
    store: Store, git_host: FakeGitHostApi, monkeypatch: pytest.MonkeyPatch
):
    git_host.deploy(1, "c2", 3)

    def broken(_repo: str, _since: datetime, _base: str | None = None) -> list[PullRequest]:
        raise RuntimeError("git host went away")

    monkeypatch.setattr(git_host, "merged_pull_requests", broken)
    with pytest.raises(RuntimeError):
        _ = sync(store, PROJECT, git_host, [], NOW)
    assert rows(store, "SELECT count(*) FROM deployments") == [(0,)]
    assert rows(store, "SELECT error FROM syncs") == [("git host went away",)]
    assert store.last_synced(store.repo(PROJECT.ref)) is None
