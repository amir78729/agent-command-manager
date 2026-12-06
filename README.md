# Agent Command Manager

Install local AI-agent command collections using individual file symlinks.
Keep personal prompts, team workflows, and the installation tool in separate
repositories, while allowing their commands to share the same agent directory.

Requires Python 3.10+ on macOS or Linux. No runtime dependencies. MIT licensed.

## Get started

Install globally with [uv](https://docs.astral.sh/uv/getting-started/installation/):

```sh
uv tool install git+https://github.com/amir78729/agent-command-manager.git
agent_command_manager --help
```

This installs an isolated tool environment and exposes `agent_command_manager`
on your user `PATH`. If uv reports that its bin directory is missing from `PATH`,
run `uv tool update-shell` and open a new terminal. `acm` is also available as a
short alias. You can use pipx instead of uv:

```sh
pipx install git+https://github.com/amir78729/agent-command-manager.git
```

To install from a local checkout, run `uv tool install .` from this repository.
To update a GitHub installation, run `uv tool upgrade agent-command-manager`.
To remove the CLI, run `uv tool uninstall agent-command-manager` (this leaves
command symlinks and ownership state in place; uninstall collections first if
you want to remove those links too). The package is installed directly from
GitHub; it is not published to PyPI.

Given a separate collection checkout at `../my-commands`:

```sh
agent_command_manager install ../my-commands --agent claude --agent opencode --dry-run
agent_command_manager install ../my-commands --agent claude --agent opencode
agent_command_manager status ../my-commands --agent claude --agent opencode
agent_command_manager uninstall ../my-commands --agent claude --agent opencode --dry-run
agent_command_manager uninstall ../my-commands --agent claude --agent opencode
```

Select agents explicitly; repeat `--agent` to select more than one. The manager
uses `<source>/commands/` when present, otherwise the source directory itself.
It links visible `.md` files, including nested command paths, without copying,
converting, or executing their contents. Symlinked source command files are
rejected; symlinked subdirectories are not traversed. No filename prefix is
required. Keep a direct command directory focused on prompts: every visible
Markdown file inside it is treated as a command.

For example, `commands/team/review.md` becomes a link at
`~/.config/opencode/commands/team/review.md`. Command names and prompt metadata
are interpreted by the agent. Changes to source files are immediately visible
through the links; rerun installation to link newly added commands.

## Supported agents

| Agent option | Global destination | Format |
| --- | --- | --- |
| `claude` | `~/.claude/commands/` | Markdown custom commands (legacy format, still supported) |
| `opencode` | `~/.config/opencode/commands/` | Markdown custom commands |
| `omp` | `~/.omp/agent/commands/` | Markdown custom commands (top-level files only) |

OpenCode honors `XDG_CONFIG_HOME` when set. Sources:
[OpenCode commands](https://opencode.ai/docs/commands) and
[Claude Code skills and command compatibility](https://code.claude.com/docs/en/skills).

For OMP, use `--agent omp` with install, status, or uninstall:

```sh
agent_command_manager install ../my-commands --agent omp --dry-run
agent_command_manager install ../my-commands --agent omp
agent_command_manager status ../my-commands --agent omp
agent_command_manager uninstall ../my-commands --agent omp
```

OMP's `commands/` directory supports top-level Markdown files only. Nested commands
are reported as conflicts and are not linked for OMP; other supported commands
are still processed. OMP supports `description`, `argument-hint`, and `side`
frontmatter, as well as `$1`, `$@`, and `$ARGUMENTS` placeholders. Files are linked
unchanged, so agent-specific syntax must already be compatible with OMP. Run
`/reload-plugins` in OMP after installing new commands. This manager targets the
default OMP directory under home; it does not follow OMP profile or environment
directory overrides. See [OMP slash commands](https://omp.sh/docs/slash) and
[OMP prompt templates and commands](https://omp.sh/docs/prompt-templates#use-a-commands-folder-instead).

Codex and Kiro skills require separate format support and are not installed by
this version. Agent applications need not be installed to prepare their command
directories. Only install collections you trust: agents may interpret commands
as executable workflows, including shell expansion supported by the agent.

## Ownership and conflicts

- Existing files, unrelated links, and symlinked directories inside the command
  destination are preserved. Other commands can still be installed; conflicts
  produce a nonzero exit code and are reported individually.
- Existing links to the correct source are reported as unmanaged unless this
  manager previously recorded them. They are never automatically adopted.
- Ownership is recorded in `~/.local/state/agent-command-manager/links.json`,
  or under `XDG_STATE_HOME` when set. Writers are locked and state updates are
  atomic. Keep this state to retain the ability to uninstall managed links.
- Uninstall removes only recorded links still pointing to their recorded source.
  It preserves files or links that have changed since installation, and leaves
  destination directories in place. Broken managed links can be uninstalled.
- Status reports missing commands, conflicts, and stale records for removed
  source commands. Use uninstall followed by install to reconcile deleted files.
- A collection's absolute command-directory path identifies it. Keep the checkout
  in place. Uninstall before moving it; after a move, pass the old command-directory
  path to uninstall broken links, then install from the new location.
- Dry runs create no command directories, state files, or locks. Exit codes:
  `0` success, `1` missing/stale/conflicting links, `2` invalid input or I/O error.
  An I/O error can leave earlier successfully recorded operations applied; rerun
  status to inspect the result. There is no automatic replacement or force mode.

Use `--home /path/to/sandbox` to override home and ignore XDG paths, and
`--state-dir /path/to/state` to override ownership storage. Use the same options
for install, status, and uninstall.

## Migrate a previous whole-directory link

If a previous installer linked the entire agent command directory to a collection,
ordinary installation reports a conflict. Preview an explicit migration:

```sh
agent_command_manager install ../my-commands --agent claude --agent opencode --migrate-directory-link --dry-run
agent_command_manager install ../my-commands --agent claude --agent opencode --migrate-directory-link
```

Migration is allowed only when the directory symlink points directly to this
collection's command directory. It replaces that symlink with a real directory
and installs individually tracked links. It never deletes or changes source
commands. Links to other directories remain conflicts. Migration is optional;
existing whole-directory installations continue to work without it.

## Development

```sh
python3 -m unittest discover -s tests -v
```

Tests use temporary directories and do not touch your actual agent setup. This
first version manages local checkouts only. Remote fetching, version pinning,
skills conversion, and registries are outside its scope.

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, contribution
requirements, versioning, and maintainer release instructions.

## Releases

ACM uses `MAJOR.MINOR.PATCH` versions. The single version source is
`agent_command_manager/__init__.py`; package metadata and `acm --version` use
that value. Increment the patch version for fixes and the minor version for new
features. Before 1.0, minor releases may include breaking changes; after 1.0,
breaking changes require a major version increment.

To release, update `__version__` (for example, to `0.2.0`), commit the change,
and push it to `main`. Then tag that commit with the matching version:

```sh
git tag -a v0.2.0 -m "Release v0.2.0"
git push origin v0.2.0
```

The **Release** GitHub Actions workflow runs the test matrix on macOS and Linux,
checks that the tag matches the package version, builds a wheel and source
archive, and verifies the installed CLI version. After these checks pass, it
creates a GitHub Release with generated notes and attaches both distributions.
It uses the built-in `GITHUB_TOKEN` with `contents: write` for the publish job;
no extra secret is required. Only stable `vMAJOR.MINOR.PATCH` tags are accepted.
The workflow publishes to GitHub Releases; the package is not published to PyPI.

Users can install a specific release with:

```sh
uv tool install 'git+https://github.com/amir78729/agent-command-manager.git@v0.2.0'
```

That installation stays pinned to its tag. To switch an existing installation
to a newer release, run the same command with the new tag and `--force`.
