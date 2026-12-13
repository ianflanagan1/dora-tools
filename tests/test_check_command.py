"""dora check's report and how it ends."""

import shutil
import subprocess
from datetime import UTC, datetime

import pytest
from cli_kit.outcome import NothingToDo, Precondition

from dora.checks import Context
from dora.commands.check import check
from dora.memory_sites import FakeBitbucket, FakeJira

SINCE = datetime(2026, 7, 1, tzinfo=UTC)  # as the ctx fixture's


@pytest.fixture(autouse=True)
def tools_and_job(monkeypatch: pytest.MonkeyPatch) -> None:
    """bitbucket and jira on the PATH, and the daily job in the crontab."""

    def which(tool: str) -> str:
        return f"/bin/{tool}"

    def run(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        assert args == ["crontab", "-l"]
        return subprocess.CompletedProcess(args, 0, "0 9 * * * dora sync\n", "")

    monkeypatch.setattr(shutil, "which", which)
    monkeypatch.setattr(subprocess, "run", run)


def test_a_project_meeting_everything_ends_with_nothing_to_do(
    ctx: Context, capsys: pytest.CaptureFixture[str]
):
    result = check(None, SINCE, ctx)
    assert isinstance(result, NothingToDo)
    assert result.summary == "Every checked requirement is met."
    out = capsys.readouterr().out
    assert "✔ C1  CI is on" in out
    assert "\N{EN DASH} H4  Production deployed only by CI: a deploy made elsewhere" in out


def test_a_missed_requirement_ends_with_how_many(
    ctx: Context, jira_fake: FakeJira, capsys: pytest.CaptureFixture[str]
):
    jira_fake.spaces.clear()
    with pytest.raises(Precondition) as stopped:
        _ = check(None, SINCE, ctx)
    assert stopped.value.message == "1 of 17 requirements aren't met."
    assert "✘ T1" in capsys.readouterr().out


def test_unchecked_and_for_review_requirements_are_counted_in_the_status(
    ctx: Context, bitbucket_fake: FakeBitbucket
):
    bitbucket_fake.enabled, bitbucket_fake.runs = None, []
    assert check(None, SINCE, ctx).summary == ("Every checked requirement is met; 1 not checked.")


def test_details_are_indented_under_their_requirement(
    ctx: Context, bitbucket_fake: FakeBitbucket, capsys: pytest.CaptureFixture[str]
):
    bitbucket_fake.environment_names = ["Test"]
    with pytest.raises(Precondition):
        _ = check(None, SINCE, ctx)
    lines = capsys.readouterr().out.splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("✘ C2"))
    assert lines[index + 1] == "      It has: Test."


def test_how_to_fix_follows_a_missed_requirements_details(
    ctx: Context, bitbucket_fake: FakeBitbucket, capsys: pytest.CaptureFixture[str]
):
    bitbucket_fake.environment_names = ["Test"]
    with pytest.raises(Precondition):
        _ = check(None, SINCE, ctx)
    lines = capsys.readouterr().out.splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("✘ C2"))
    assert lines[index + 1] == "      It has: Test."
    assert lines[index + 2].startswith("      → A repository admin adds production")
    assert lines[index + 3].startswith("        Or, if production is one of those")
