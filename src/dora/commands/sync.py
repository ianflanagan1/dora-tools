"""dora sync [repo]... [--since <date>]"""

import argparse
from datetime import UTC, datetime
from typing import final

from cli_kit import cli, outcome
from cli_kit.outcome import Done, Failure, NothingToDo, Precondition, Problem
from repo_tools.git_host_commands import parse_since

from dora import config, project, tracker
from dora.store import Store
from dora.sync import Synced, sync

_DESCRIPTION = """\
Reads each repository's production deployments, the commits each shipped, its merged pull
requests and its production failures from its git host and tracker, into the SQLite file the
metrics are calculated from. repo is git-host/workspace/name, such as bitbucket.org/team/app, or a
clone's folder; with none, the repositories in dora-tools' config.toml.

Each sync reads back two weeks before the last one, so it's safe to run again and catches up
on what it missed; the first reads back 90 days, or to --since. Bitbucket lists deployments for
only 14 days, so run it daily: it warns when the gap since the last sync was longer.

It only reads from the git host and tracker, and writes only to the SQLite file:
~/.local/share/dora/dora.sqlite unless config.toml says otherwise.
"""


@final
class _Arguments(argparse.Namespace):
    """sync's arguments: the repositories, which argparse always gives, if only as an empty list,
    and the date to read back to."""

    repo: list[str]
    since: datetime | None = None

    def __init__(self, *, repo: list[str], **parsed: object) -> None:
        super().__init__(**parsed)
        self.repo = repo


def register(subparsers: cli.Subparsers) -> None:
    parser = subparsers.add_command(
        "sync",
        "read repositories' delivery data into the local database",
        _DESCRIPTION,
        _Arguments,
        lambda args: run(args.repo, args.since),
    )
    _ = parser.add_argument(
        "repo",
        nargs="*",
        help="git-host/workspace/name, or a clone's folder; config.toml's if none",
    )
    _ = parser.add_argument("--since", type=parse_since, help="read back to this date or time")


def run(given: list[str], since: datetime | None = None) -> Done | NothingToDo:
    settings = config.load()
    names = given or list(settings.repos)
    if not names:
        raise Precondition(
            "No repositories to sync.",
            f"Name one, or list them as repositories-synced-by-default in {config.CONFIG}, as"
            + " config.example.toml shows.",
        )
    refs = [project.resolve(name) for name in names]
    store = Store(settings.database)
    now = datetime.now(UTC)
    failed: list[str] = []
    try:
        for ref in refs:
            try:
                synced = sync_one(store, ref, now, since)
            except Problem as problem:
                failed += [f"{ref}: {problem.message}", *(f"  {d}" for d in problem.details)]
                continue
            if lines := synced.lines():
                outcome.changed(f"{ref}: {', '.join(lines)}")
            else:
                print(f"{ref}: up to date")
            for warning in synced.warnings:
                print(f"  {warning}")
    finally:
        store.close()
    if failed:
        count = sum(not line.startswith("  ") for line in failed)
        raise Failure(f"{count} of {len(refs)} didn't sync.", *failed)
    if not outcome.changes():
        return NothingToDo(f"Already up to date, in {settings.database}.")
    return Done("Synced.", str(settings.database))


def sync_one(store: Store, ref: project.Ref, now: datetime, since: datetime | None) -> Synced:
    """Syncs ref, returning what it recorded."""
    git_host = project.git_host(ref)
    found = project.load(ref, git_host)
    if found.settings is None:
        raise Precondition(*found.problem, "Run `dora check` on it to see what it needs.")
    tracker_settings = tracker.settings(found)
    jira = tracker.connect(tracker_settings)
    failures = tracker.failures(jira, tracker_settings.space, found.settings.failure_label)
    return sync(store, found, git_host, failures, now, since)
