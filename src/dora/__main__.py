"""`dora <command> ...`."""

import sys

from cli_kit import cli

from dora.commands import check, sync


def main() -> int:
    """Runs the command named on the command line and returns its exit status."""
    return cli.run("dora", "The DORA metrics of a team's delivery.", [sync, check], sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
