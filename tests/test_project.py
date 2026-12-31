"""Which repository is measured, and what it says about itself on its git host."""

import subprocess
from pathlib import Path
from typing import final

import msgspec
import pytest
from cli_kit.outcome import Precondition

from dora import project
from dora.project import Project, Ref, Settings

TRACKER = 'version = 1\nspace = "KAN"\n'


@final
class FakeGitHostApi:
    """A git host with one repository, team/app, whose main branch is trunk, committing the
    files given by path."""

    def __init__(self, files: dict[str, str]) -> None:
        self.files = files

    def main_branch(self, _repo: str) -> str:
        return "trunk"

    def file(self, repo: str, revision: str, path: str) -> str | None:
        assert (repo, revision) == ("team/app", "trunk")
        return self.files.get(path)


def load(dora: str | None, tracker: str | None) -> Project:
    files = {".config/ianf-dora.toml": dora, ".config/ianf-tracker.toml": tracker}
    present = {path: text for path, text in files.items() if text is not None}
    return project.load(Ref("bitbucket.org", "team/app"), FakeGitHostApi(present))


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    _ = subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    _ = subprocess.run(
        ["git", "-C", str(tmp_path), "remote", "add", "origin", "git@bitbucket.org:Team/App.git"],
        check=True,
    )
    return tmp_path


def test_a_repository_is_named_by_host_and_name_in_lower_case():
    assert project.parse("bitbucket.org/Team/App") == Ref("bitbucket.org", "team/app")
    assert str(Ref("bitbucket.org", "team/app")) == "bitbucket.org/team/app"


@pytest.mark.parametrize("text", ["gitlab.com/team/app", "bitbucket.org/app", "team/app"])
def test_a_name_not_on_a_supported_host_is_refused(text: str):
    with pytest.raises(Precondition):
        _ = project.parse(text)


def test_a_clone_names_its_repository_by_origin(clone: Path):
    assert project.from_clone(clone) == Ref("bitbucket.org", "team/app")


def test_a_folder_inside_a_clone_names_the_clones_repository(clone: Path):
    (clone / "src").mkdir()
    assert project.resolve(str(clone / "src")) == Ref("bitbucket.org", "team/app")


def test_without_a_name_the_current_folders_clone_is_meant(
    clone: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(clone)
    assert project.resolve(None) == Ref("bitbucket.org", "team/app")


def test_outside_a_repository_it_stops(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(Precondition, match="not in a git repository"):
        _ = project.resolve(None)


def test_a_clone_not_on_bitbucket_stops(clone: Path):
    _ = subprocess.run(
        ["git", "-C", str(clone), "remote", "set-url", "origin", "git@github.com:me/app.git"],
        check=True,
    )
    with pytest.raises(Precondition) as stopped:
        _ = project.from_clone(clone)
    assert "Bitbucket" in stopped.value.details[0]


DORA = """\
version = 2
production-deployment-environment = "prod"
production-failure-issue-label = "outage"
production-deploys-from-branch = "release"
branches-gathering-changes-before-production = ["develop", "next"]
team-metrics-document = "docs/dora.md"
"""


def without(setting: str) -> str:
    return "".join(f"{line}\n" for line in DORA.splitlines() if not line.startswith(f"{setting} ="))


def test_the_settings_are_read_from_the_main_branch():
    loaded = load(DORA, TRACKER)
    assert loaded.main_branch == "trunk"
    assert loaded.settings == Settings(
        production="prod",
        failure_label="outage",
        production_branch="release",
        integration_branches=("develop", "next"),
        doc="docs/dora.md",
    )
    assert loaded.production_branch == "release"


def test_version_1_with_its_shorter_names_is_still_read():
    old = """\
version = 1
production = "prod"
failure_label = "outage"
production_branch = "release"
integration_branches = ["develop", "next"]
doc = "docs/dora.md"
"""
    assert load(old, TRACKER).settings == load(DORA, TRACKER).settings


@pytest.mark.parametrize(
    ("version", "setting"), [(1, "production-deployment-environment"), (2, "production")]
)
def test_one_versions_name_is_unknown_in_the_other(version: int, setting: str):
    loaded = load(f'version = {version}\n{setting} = "prod"\n', TRACKER)
    assert loaded.problem == (f"Unknown setting {setting} in .config/ianf-dora.toml.",)


@pytest.mark.parametrize("setting", [*project.TEXT, *project.LISTS])
def test_a_setting_left_out_is_named(setting: str):
    loaded = load(without(setting), TRACKER)
    assert loaded.settings is None
    assert loaded.problem == (
        f".config/ianf-dora.toml doesn't set {setting}: every setting is required.",
    )


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (None, "No .config/ianf-dora.toml on trunk"),
        (without("version"), "No version in .config/ianf-dora.toml"),
        (DORA.replace("version = 2", "version = 9"), "is version 9, which this tool doesn't read"),
        (DORA + 'prod = "x"\n', "Unknown setting prod"),
        (
            DORA.replace('"prod"', "1"),
            "production-deployment-environment in .config/ianf-dora.toml must be text",
        ),
        (DORA.replace('["develop", "next"]', '"develop"'), "must be a list"),
        ("version = \n", "isn't valid TOML"),
    ],
)
def test_a_missing_or_wrong_dora_file_is_the_projects_problem(text: str | None, problem: str):
    loaded = load(text, TRACKER)
    assert loaded.settings is None
    assert problem in loaded.problem[0]


def test_a_dora_file_committed_both_in_config_and_at_the_root_is_the_projects_problem():
    files = {
        ".config/ianf-dora.toml": DORA,
        "ianf-dora.toml": DORA,
    }
    loaded = project.load(Ref("bitbucket.org", "team/app"), FakeGitHostApi(files))
    assert loaded.settings is None
    assert "There are settings in both .config/ianf-dora.toml" in loaded.problem[0]


def test_a_dora_file_committed_at_the_root_is_read():
    files = {"ianf-dora.toml": DORA}
    loaded = project.load(Ref("bitbucket.org", "team/app"), FakeGitHostApi(files))
    assert loaded.settings == load(DORA, TRACKER).settings


def test_the_committed_tracker_file_is_kept_for_the_tracker_checks():
    assert load(DORA, TRACKER).tracker == TRACKER
    assert load(DORA, None).tracker is None


def test_the_schema_has_the_settings_dora_reads():
    schema = msgspec.json.decode(
        (Path(__file__).parent.parent / "schema" / "ianf-dora.v2.json").read_bytes(),
        type=dict[str, object],
    )
    properties = msgspec.convert(schema["properties"], type=dict[str, object])
    assert set(properties) == {"version", *project.TEXT, *project.LISTS}
