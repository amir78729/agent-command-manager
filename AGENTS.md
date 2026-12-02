# Agent instructions

This project manages local Markdown command collections through individual
symlinks. Collection-specific naming and prompt conventions belong in collection
repositories, not here.

- Use Python 3.10+ and the standard library for runtime code.
- Preserve existing files, unrelated symlinks, and source collections.
- Uninstall only links recorded in state whose current targets still match.
- Treat command-directory symlinks as conflicts unless an explicit migration
  was requested and the link points to the exact source collection.
- Keep dry runs free of filesystem writes, including state and lock files.
- Test filesystem operations using temporary homes and isolated state. Never
  install into the developer's actual agent directories during tests.
- Run `python3 -m unittest discover -s tests -v` and `git diff --check`.
- Document compatibility with agent formats accurately. Do not equate command
  files with skills or silently rewrite prompts.
