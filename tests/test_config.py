"""The collecting machine's own settings."""

from pathlib import Path

import pytest
from cli_kit.outcome import Precondition

from dora import config

DATABASE = 'database-file = "~/dora.sqlite"\n'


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
    [
        (DATABASE, "repositories-synced-by-default"),
        ("repositories-synced-by-default = []\n", "database-file"),
        ("", "repositories-synced-by-default or database-file"),
    ],
)
def test_a_setting_left_out_is_named(tmp_path: Path, text: str, missing: str):
    path = tmp_path / "config.toml"
    _ = path.write_text(text)
    with pytest.raises(Precondition) as raised:
        _ = config.load(path)
    assert raised.value.message == f"No {missing} set in {path}."


def test_reads_the_repos_and_a_database_with_home_expanded(tmp_path: Path):
    path = tmp_path / "config.toml"
    _ = path.write_text('repositories-synced-by-default = ["bitbucket.org/team/app"]\n' + DATABASE)
    settings = config.load(path)
    assert settings.repos == ("bitbucket.org/team/app",)
    assert settings.database == Path.home() / "dora.sqlite"


@pytest.mark.parametrize(
    "text",
    [
        'repositories-synced-by-default = "bitbucket.org/team/app"\n' + DATABASE,
        "repositories-synced-by-default = []\ndatabase-file = 1\n",
        'repositories-synced-by-default = []\ndatabase-file = ""\n',
        "repositories-synced-by-default = []\nrepos = []\n" + DATABASE,
        "repositories-synced-by-default = [\n",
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
