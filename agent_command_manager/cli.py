"""File-level command installation for POSIX systems; no runtime dependencies."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import tempfile

from . import __version__


AGENTS = ("claude", "opencode", "omp")


def absolute(path):
    # Do not resolve destination symlinks: they must remain visible to checks.
    return Path(os.path.abspath(Path(path).expanduser()))


def linked_to(target, source):
    return target.is_symlink() and absolute(target.parent / os.readlink(target)) == source


def destinations(home, config):
    return {
        "claude": home / ".claude" / "commands",
        "opencode": config / "opencode" / "commands",
        "omp": home / ".omp" / "agent" / "commands",
    }


def collection_path(path):
    root = Path(path).expanduser().resolve()
    return root / "commands" if (root / "commands").is_dir() else root


def command_files(collection, allow_empty=False):
    if not collection.is_dir():
        if allow_empty:
            return []
        raise ValueError(f"Command directory does not exist: {collection}")
    files = []
    for path in sorted(collection.rglob("*.md")):
        if any(part.startswith(".") for part in path.relative_to(collection).parts):
            continue
        if path.is_symlink():
            raise ValueError(f"Source command must be a regular file, not a symlink: {path}")
        if path.is_file():
            files.append(path)
    if not files and not allow_empty:
        raise ValueError(f"No Markdown commands found in {collection}")
    return files


def read_state(directory):
    path = directory / "links.json"
    if path.is_symlink():
        raise ValueError(f"State file must not be a symlink: {path}")
    if not path.exists():
        return []
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("links"), list):
        raise ValueError(f"Unsupported or invalid state file: {path}")
    records = data["links"]
    seen = set()
    for record in records:
        if not isinstance(record, dict) or set(record) != {"collection", "source", "target", "agent"}:
            raise ValueError(f"Invalid link record in {path}")
        if record["agent"] not in AGENTS:
            raise ValueError(f"Unknown agent in {path}")
        for key in ("collection", "source", "target"):
            value = record[key]
            if not isinstance(value, str) or str(absolute(value)) != value:
                raise ValueError(f"Invalid {key} path in {path}")
        if record["target"] in seen:
            raise ValueError(f"Duplicate target in {path}")
        seen.add(record["target"])
    return records


def save_state(directory, records):
    # Atomic replacement keeps readers from observing a partial JSON document.
    directory.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as handle:
            name = handle.name
            json.dump({"version": 1, "links": records}, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, directory / "links.json")
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


@contextmanager
def state_lock(directory, writing):
    if not writing:
        yield
        return
    # Only POSIX systems are supported. Lock all writers using this state dir.
    import fcntl

    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def parent_conflict(target, destination):
    current = target.parent
    while True:
        if current.is_symlink() or (current.exists() and not current.is_dir()):
            return current
        if current == destination:
            return None
        current = current.parent


def managed_records(records, collection, agent, destination):
    selected = []
    for record in records:
        if record["collection"] != str(collection) or record["agent"] != agent:
            continue
        source, target = Path(record["source"]), Path(record["target"])
        # Validate scope before using stored paths for any filesystem operation.
        if not source.is_relative_to(collection) or not target.is_relative_to(destination):
            raise ValueError(f"Managed link outside collection or destination: {target}")
        relative = source.relative_to(collection)
        if relative == Path(".") or relative.suffix != ".md" or relative != target.relative_to(destination):
            raise ValueError(f"Invalid managed command path: {target}")
        selected.append(record)
    return selected


def migrate_directory(destination, collection, dry_run):
    if not linked_to(destination, collection):
        return False
    print(f"{'Would migrate' if dry_run else 'Migrating'} directory link: {destination}")
    if not dry_run:
        original = os.readlink(destination)
        destination.unlink()
        try:
            destination.mkdir()
        except OSError:
            destination.symlink_to(original, target_is_directory=True)
            raise
    return True


def run(args):
    home = absolute(args.home) if args.home else Path.home()
    config = home / ".config" if args.home else absolute(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
    state = absolute(args.state_dir) if args.state_dir else (
        (home / ".local" / "state" if args.home else absolute(os.environ.get("XDG_STATE_HOME", home / ".local/state")))
        / "agent-command-manager"
    )
    collection = collection_path(args.source)
    targets = destinations(home, config)
    agents = list(dict.fromkeys(args.agent))
    files = [] if args.action == "uninstall" else command_files(collection, allow_empty=args.action == "status")
    for agent in agents:
        destination = targets[agent]
        if destination.is_relative_to(collection) or collection.is_relative_to(destination):
            raise ValueError(f"Source and destination must not overlap: {destination}")
    writing = args.action != "status" and not args.dry_run
    problems = False
    with state_lock(state, writing):
        records = read_state(state)
        # Validate every selected record before starting mutations.
        selected = {agent: managed_records(records, collection, agent, targets[agent]) for agent in agents}
        for agent in agents:
            destination = targets[agent]
            owned = {Path(r["target"]): r for r in selected[agent]}
            migrated = False
            if destination.is_symlink():
                if args.action == "install" and args.migrate_directory_link:
                    migrated = migrate_directory(destination, collection, args.dry_run)
                if not migrated:
                    print(f"Conflict: {destination} is a directory symlink; preserve it or use install --migrate-directory-link if it points to this collection.")
                    problems = True
                    continue
            if args.action == "uninstall":
                if not owned:
                    print(f"No managed links for {agent}: {collection}")
                for target, record in owned.items():
                    blocked = parent_conflict(target, destination)
                    if blocked:
                        print(f"Conflict: parent path changed; preserving {target} ({blocked})")
                        problems = True
                        continue
                    if linked_to(target, Path(record["source"])):
                        print(f"{'Would remove' if args.dry_run else 'Removing'}: {target}")
                        if not args.dry_run:
                            target.unlink()
                    elif target.exists() or target.is_symlink():
                        print(f"Conflict: managed link changed; preserving {target}")
                        problems = True
                        continue
                    else:
                        print(f"Already missing: {target}")
                    if not args.dry_run:
                        records.remove(record)
                        save_state(state, records)
                continue

            expected = {destination / source.relative_to(collection): source for source in files}
            for target, record in owned.items():
                if target not in expected:
                    print(f"Stale: {target} (source removed; uninstall to remove the managed link)")
                    problems = True
            if not expected and not owned:
                print(f"Missing collection or commands: {collection}")
                problems = True
            for target, source in expected.items():
                if agent == "omp" and source.parent != collection:
                    print(f"Conflict: omp commands must be top-level Markdown files; subfolders are not scanned: {source}")
                    problems = True
                    continue
                record = {"collection": str(collection), "source": str(source), "target": str(target), "agent": agent}
                # A dry-run migration virtually replaces the root directory link.
                virtual = migrated and args.dry_run
                blocked = None if virtual else parent_conflict(target, destination)
                if blocked:
                    print(f"Conflict: destination parent is not a real directory: {blocked}")
                    problems = True
                    continue
                if not virtual and linked_to(target, source):
                    print(f"Linked{' (managed)' if target in owned else ' (unmanaged)'}: {target} -> {source}")
                    if not source.is_file():
                        problems = True
                    continue
                if not virtual and (target.exists() or target.is_symlink()):
                    print(f"Conflict: preserving {target}")
                    problems = True
                    continue
                if args.action == "status":
                    print(f"Missing: {target}")
                    problems = True
                    continue
                # Do not claim a target registered to a different collection.
                if any(r["target"] == str(target) and r != record for r in records):
                    print(f"Conflict: target is registered to another collection: {target}")
                    problems = True
                    continue
                print(f"{'Would link' if args.dry_run else 'Linking'}: {target} -> {source}")
                if not args.dry_run:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.symlink_to(source)
                    if record not in records:
                        records.append(record)
                    try:
                        save_state(state, records)
                    except OSError:
                        # Do not leave an unrecorded link after a state-write failure.
                        if linked_to(target, source):
                            target.unlink()
                        raise
    return 1 if problems else 0


def parser():
    result = argparse.ArgumentParser(description="Manage individual symlinks for local AI-agent command collections.")
    result.add_argument("--version", action="version", version=__version__)
    actions = result.add_subparsers(dest="action", required=True)
    for action in ("install", "status", "uninstall"):
        command = actions.add_parser(action)
        command.add_argument("source", help="collection repository or command directory")
        command.add_argument("--agent", choices=AGENTS, action="append", required=True, help="repeat to select multiple agents")
        command.add_argument("--home", help="override home and ignore XDG paths (useful for sandboxes)")
        command.add_argument("--state-dir", help="override the ownership state directory")
        if action != "status":
            command.add_argument("--dry-run", action="store_true", help="preview without writing any files")
        else:
            command.set_defaults(dry_run=False)
        if action == "install":
            command.add_argument("--migrate-directory-link", action="store_true", help="replace a directory symlink only if it points to this collection")
        else:
            command.set_defaults(migrate_directory_link=False)
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return run(args)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
