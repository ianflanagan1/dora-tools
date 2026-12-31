"""dora sync's choice of repositories and how it reports each."""

from datetime import datetime
from pathlib import Path

import pytest
from cli_kit import outcome
from cli_kit.outcome import Done, Failure, NothingToDo, Precondition

from dora import config
from dora.commands import sync as command
from dora.project import Ref
from dora.store import Store
from dora.sync import Synced


@pytest.fixture
def synced(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Synced]:
    """What each repository's sync records, by name; one named "broken" stops."""
    results: dict[str, Synced] = {}

    def sync_one(_store: Store, ref: Ref, _now: datetime, _since: datetime | None) -> Synced:
        if ref.name.endswith("broken"):
            raise Precondition("No .config/ianf-dora.toml on main.")
        return results.get(ref.name, Synced())

    def load() -> config.Config:
        return config.Config(("bitbucket.org/team/app",), tmp_path / "d.sqlite")

    monkeypatch.setattr(command, "sync_one", sync_one)
    monkeypatch.setattr(config, "load", load)
    outcome.reset()
    return results


def test_with_no_repositories_named_or_configured_it_says_where_to_list_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    def load() -> config.Config:
        return config.Config((), tmp_path / "d.sqlite")

    monkeypatch.setattr(config, "load", load)
    with pytest.raises(Precondition, match="No repositories to sync"):
        _ = command.run([])


def test_with_none_named_it_syncs_the_configured_ones(
    synced: dict[str, Synced], capsys: pytest.CaptureFixture[str]
):
    synced["team/app"] = Synced(deployments=2)
    result = command.run([])
    assert isinstance(result, Done)
    assert "bitbucket.org/team/app: 2 new deployments" in capsys.readouterr().out


@pytest.mark.usefixtures("synced")
def test_with_nothing_new_it_has_nothing_to_do(capsys: pytest.CaptureFixture[str]):
    assert isinstance(command.run(["bitbucket.org/team/app"]), NothingToDo)
    assert "bitbucket.org/team/app: up to date" in capsys.readouterr().out


def test_warnings_are_shown_even_when_nothing_is_new(
    synced: dict[str, Synced], capsys: pytest.CaptureFixture[str]
):
    synced["team/app"] = Synced(warnings=["The last sync was 20 days ago: …"])
    _ = command.run(["bitbucket.org/team/app"])
    assert "  The last sync was 20 days ago: …" in capsys.readouterr().out


def test_a_repository_that_fails_doesnt_stop_the_others(
    synced: dict[str, Synced], capsys: pytest.CaptureFixture[str]
):
    synced["team/app"] = Synced(pulls=1)
    with pytest.raises(Failure) as failed:
        _ = command.run(["bitbucket.org/team/broken", "bitbucket.org/team/app"])
    assert failed.value.message == "1 of 2 didn't sync."
    assert failed.value.details == (
        "bitbucket.org/team/broken: No .config/ianf-dora.toml on main.",
    )
    assert "bitbucket.org/team/app: 1 merged pull request" in capsys.readouterr().out
