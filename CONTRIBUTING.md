# Contributing to Agent Command Manager

## Development setup

Use Python 3.10+ on macOS or Linux. Runtime code uses only the Python standard
library. From a local checkout, create an isolated development environment:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
acm --version
```

Read [AGENTS.md](AGENTS.md) for the filesystem and compatibility requirements.
Collection-specific command names and prompt conventions belong in collection
repositories.

## Making changes

Keep changes focused and follow the existing code style. Update the README when
changing supported agents, command behavior, or installation options. Add tests
for behavior changes, especially filesystem operations and conflict handling.

Preserve existing files, unrelated symlinks, and source collections. Uninstall
must remove only recorded links whose current targets still match. Dry runs must
not create directories, state files, or locks. Document each agent's actual
command format without silently converting prompts or treating commands as skills.

Tests must use temporary homes and isolated ownership state. For manual checks,
always pass `--home` pointing to a disposable sandbox; this also isolates the
default state directory and ignores XDG paths. Never install test collections
into your real agent directories.

Before opening a pull request, run:

```sh
python3 -m unittest discover -s tests -v
git diff --check
```

Describe the problem, resulting behavior, and relevant validation in the pull
request. The **Tests** workflow runs on branch pushes and pull requests using
Python 3.10 and 3.13 on Linux and macOS, and checks package installation and CLI
entrypoints.

## Versioning

The single version source is `__version__` in
`agent_command_manager/__init__.py`. Setuptools reads it for package metadata,
and both CLI entrypoints use it for `--version`. Do not add a separate version
value to `pyproject.toml`.

Use `MAJOR.MINOR.PATCH`:

- Increment PATCH for backward-compatible fixes.
- Increment MINOR for new functionality. Before 1.0, minor releases may also
  include breaking changes; describe those changes in the release notes.
- After 1.0, increment MAJOR for breaking changes.

## Releasing (maintainers)

1. Update `__version__` to the intended release version, for example `0.2.0`.
2. Run the checks above, commit the version and release changes, and push or merge
   them to `main`.
3. Ensure your local `main` is current and its **Tests** workflow has passed.
4. Create an annotated tag on that commit and push that specific tag:

   ```sh
   git tag -a v0.2.0 -m "Release v0.2.0"
   git push origin v0.2.0
   ```

Pushing the tag starts [.github/workflows/release.yml](.github/workflows/release.yml).
The **Release** workflow:

- Runs the existing Linux/macOS test matrix.
- Requires a stable `vMAJOR.MINOR.PATCH` tag that exactly matches `__version__`.
- Builds a wheel and source archive and verifies the installed wheel's metadata
  and both CLI version outputs.
- Publishes a GitHub Release with generated notes and both distributions attached.

The publish job uses the built-in `GITHUB_TOKEN` with `contents: write`; no extra
secret is required. The workflow does not bump versions, create tags, or publish
to PyPI. Prerelease tags such as `v0.3.0-rc.1` are not supported.

Check the **Release** run in GitHub Actions and review its generated release
notes. If validation or the build fails, no release is published. Fix the issue
and release a new version/tag rather than moving a published release tag.

Users can install the release directly from its tag:

```sh
uv tool install 'git+https://github.com/amir78729/agent-command-manager.git@v0.2.0'
```

Use the desired tag and add `--force` to switch an existing installation to that
release. Tag-pinned installations stay on that version until explicitly changed.
