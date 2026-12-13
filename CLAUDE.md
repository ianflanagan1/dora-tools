# dora-tools

## Checks

Every linter, analyzer and unit test runs from the git pre-commit hook,
`.githooks/pre-commit`, which `task setup` turns on. It runs `task
pre-commit`, the fast local gate, which adds what the fixers changed to the
commit. That task refuses to run while the working tree has unstaged changes
or untracked files, so commit with `git add -A && git commit -m "…"`, and
stage everything before running it by hand. No Claude
Code hook checks this project: static-checks leaves alone a project with a
`pre-commit` task.

Run each as `devbox run -- task <name>`:

| Task | Runs |
|---|---|
| `fix` | Every fixer, fixes applied: `uv sync`, ruff's safe fixes and `ruff format`. Fails only when a tool errors, never on a finding it can't fix |
| `fix:check` | The same without fixing: `uv lock --check`, `ruff check --diff`, `ruff format --check`; fails if any would change a file |
| `lint` | The project's own rules: the pinned Python, no comment that turns a check off, no tool settings of the project's own, and `coupled` |
| `analyze` | ruff, basedpyright (`typeCheckingMode: "all"`, so every parameter is annotated and nothing is `Any`), vulture at 100% confidence and `uv audit` |
| `test:unit` | pytest, every test not marked `integration` |
| `test:all` (alias `test`) | pytest, every test |
| `pre-commit` | Refuses unless everything is staged, then `fix`, `lint`, `analyze`, `test:unit`, in that order, then `git add -A`; the hook and `task agent:land` run it |
| `check` | `fix:check`, `lint`, `analyze`, `test:all`; for CI, and changes nothing |

## Tools and layout

The tools, tasks and their settings come from python-preset-ianf-strict-2
(`~/projects/python/presets/python-preset-ianf-strict-2`), pinned to a release
tag on GitHub: `devbox.json` includes its `plugin.json` at that tag,
`pyproject.toml` takes it as the `dev` dependency group, which pins every tool
in `uv.lock`, and each task in `Taskfile.yml` runs the preset's task of the
same name from the copy in `.venv`. Change a check, or the Python pin, in the
preset, not here; it reaches dora-tools once the preset is released and both tags
here are raised, followed by `uv lock` and `task setup`.

Read JSON and TOML with msgspec, into `@final` frozen dataclasses: the type
checker can't follow what `json` and `tomllib` return, and ruff reports them.
Bitbucket's and Jira's answers come from repo-tools' and jira-tools' API
clients as `dict[str, object]`; read them with `jira_tools.json_values` into
typed records, as `checks.Merge` and `tracker.Issue` are, and work on those.

The tests run against `dora.memory_sites`: a Bitbucket and a Jira held in
memory, which satisfy the Protocols `checks.py` and `tracker.py` read
through. Only test code builds them.

Parallel agent sessions each work in a slot of the agent worktree pool
(`task agent:start`; see `~/projects/agent-worktrees/README.md`), configured by
`.agent-worktrees.toml`. A slot is at `~/agent-worktrees/cli/dora-tools/slot-NN`, so a
path to anything outside the repository must not be relative. Each slot builds
its own `.venv` from `uv.lock`, and copies the main checkout's `config.toml`.

@~/projects/agent-worktrees/AGENT.md
