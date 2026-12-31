"""The collecting machine's own settings, from config.toml in dora-tools' folder, which git
ignores: which repositories it syncs, and where it keeps what it reads. They're personal, unlike
a repository's .config/ianf-dora.toml, which its team commits. config.example.toml shows them.
Every setting is required, so the file shows all that applies.
"""

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import final

import msgspec
from cli_kit.outcome import Precondition

# The project root: .venv's parent, as `uv sync` builds it there.
CONFIG = Path(sys.prefix).parent / "config.toml"
SETTINGS = ("repositories-synced-by-default", "database-file")
_EXAMPLE = "config.example.toml shows every setting."


@final
@dataclass(frozen=True)
class Config:
    repos: tuple[str, ...]
    """The repositories dora sync syncs when given none, as git-host/workspace/name."""
    database: Path
    """Where the data is kept."""


def load(path: Path | None = None) -> Config:
    """The settings in path, by default dora-tools' config.toml."""
    path = path or CONFIG
    try:
        settings = msgspec.toml.decode(path.read_text(), type=dict[str, object])
    except FileNotFoundError:
        raise Precondition(f"No {path}.", "Copy config.example.toml there and edit it.") from None
    except msgspec.DecodeError as error:
        raise Precondition(f"{path} isn't valid TOML.", str(error)) from None
    if unknown := settings.keys() - {*SETTINGS}:
        raise Precondition(f"Unknown setting {', '.join(sorted(unknown))} in {path}.")
    if missing := [name for name in SETTINGS if name not in settings]:
        raise Precondition(f"No {' or '.join(missing)} set in {path}.", _EXAMPLE)
    try:
        repos = msgspec.convert(settings["repositories-synced-by-default"], type=list[str])
    except msgspec.ValidationError:
        repos = None
    if repos is None or not all(repos):
        raise Precondition(
            f"repositories-synced-by-default in {path} must be a list of git-host/workspace/name."
        )
    database = settings["database-file"]
    if not isinstance(database, str) or not database:
        raise Precondition(f"database-file in {path} must be a path.")
    return Config(tuple(repos), Path(database).expanduser())
