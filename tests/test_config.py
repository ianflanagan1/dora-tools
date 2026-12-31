"""The collecting machine's own settings."""

from pathlib import Path

import pytest
from cli_kit.outcome import Precondition

from dora import config

DATABASE = 'database = "~/dora.sqlite"\n'


def test_without_a_file_it_says_to_copy_the_example(tmp_path: Path):
    path = tmp_path / "config.toml"
    with pytest.raises(Precondition) as raised:
        _ = config.load(path)
    assert (raised.value.message, *raised.value.details) == (
        f"No {path}.",
        "Copy config.example.toml there and edit it.",
    )


@pytest.mark.parametrize(
    ("text", "missing"),
    [(DATABASE, "repos"), ("repos = []\n", "database"), ("", "repos or database")],
)
def test_a_setting_left_out_is_named(tmp_path: Path, text: str, missing: str):
    path = tmp_path / "config.toml"
    _ = path.write_text(text)
    with pytest.raises(Precondition) as raised:
        _ = config.load(path)
    assert raised.value.message == f"No {missing} set in {path}."


def test_reads_the_repos_and_a_database_with_home_expanded(tmp_path: Path):
    path = tmp_path / "config.toml"
    _ = path.write_text('repos = ["bitbucket.org/team/app"]\ndatabase = "~/dora.sqlite"\n')
    settings = config.load(path)
    assert settings.repos == ("bitbucket.org/team/app",)
    assert settings.database == Path.home() / "dora.sqlite"


@pytest.mark.parametrize(
    "text",
    [
        'repos = "bitbucket.org/team/app"\n' + DATABASE,
        "repos = []\ndatabase = 1\n",
        'repos = []\ndatabase = ""\n',
        "repos = []\nrpos = []\n" + DATABASE,
        "repos = [\n",
    ],
)
def test_wrong_settings_stop_it(tmp_path: Path, text: str):
    path = tmp_path / "config.toml"
    _ = path.write_text(text)
    with pytest.raises(Precondition):
        _ = config.load(path)


def test_the_example_is_valid():
    example = Path(config.CONFIG).with_name("config.example.toml")
    assert config.load(example).repos == ("bitbucket.org/your-workspace/your-repo",)
