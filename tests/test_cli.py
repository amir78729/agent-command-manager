from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agent_command_manager.cli import main


class CommandManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / "sandbox home"
        self.repo = self.root / "personal collection"
        self.commands = self.repo / "commands"
        self.commands.mkdir(parents=True)
        self.source = self.commands / "review.md"
        self.source.write_text("---\ndescription: Review changes\n---\nReview $ARGUMENTS\n")
        self.claude = self.home / ".claude/commands"
        self.opencode = self.home / ".config/opencode/commands"
        self.omp = self.home / ".omp/agent/commands"
        self.state = self.home / ".local/state/agent-command-manager"

    def call(self, action, *options, source=None, agents=("claude", "opencode")):
        argv = [action, str(source or self.repo), "--home", str(self.home)]
        for agent in agents:
            argv.extend(["--agent", agent])
        argv.extend(options)
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = main(argv)
        return result, output.getvalue()

    def records(self):
        return json.loads((self.state / "links.json").read_text())["links"]

    def test_install_status_and_idempotence(self):
        self.assertEqual(self.call("install")[0], 0)
        self.assertEqual(self.call("status")[0], 0)
        self.assertEqual(self.call("install")[0], 0)
        self.assertEqual(len(self.records()), 2)
        for destination in (self.claude, self.opencode):
            link = destination / "review.md"
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.read_text(), self.source.read_text())
        self.source.write_text("Updated instructions")
        self.assertEqual((self.claude / "review.md").read_text(), "Updated instructions")

    def test_nested_commands_and_multiple_collections_coexist(self):
        nested = self.commands / "team/audit.md"
        nested.parent.mkdir()
        nested.write_text("Audit")
        other = self.root / "other"
        other.mkdir()
        (other / "notes.md").write_text("Notes")
        self.assertEqual(self.call("install")[0], 0)
        self.assertEqual(self.call("install", source=other)[0], 0)
        self.assertEqual(self.call("uninstall")[0], 0)
        self.assertFalse((self.claude / "team/audit.md").exists())
        self.assertTrue((self.claude / "notes.md").is_symlink())
        self.assertEqual(len(self.records()), 2)

    def test_omp_install_status_and_uninstall_alongside_other_agents(self):
        agents = ("claude", "opencode", "omp")
        self.assertEqual(self.call("install", agents=agents)[0], 0)
        target = self.omp / "review.md"
        self.assertTrue(target.is_symlink())
        self.assertEqual(os.readlink(target), str(self.source))
        self.assertEqual(target.read_text(), self.source.read_text())
        self.assertEqual(self.call("status", agents=("omp",))[0], 0)
        self.assertEqual(self.call("install", agents=("omp",))[0], 0)
        self.assertEqual(len(self.records()), 3)
        self.assertEqual(self.call("uninstall", agents=("omp",))[0], 0)
        self.assertFalse(target.is_symlink())
        self.assertTrue(self.source.is_file())
        self.assertTrue((self.claude / "review.md").is_symlink())
        self.assertTrue((self.opencode / "review.md").is_symlink())
        self.assertEqual(len(self.records()), 2)

    def test_omp_dry_runs_and_status_do_not_create_home(self):
        self.assertEqual(self.call("install", "--dry-run", agents=("omp",))[0], 0)
        self.assertEqual(self.call("status", agents=("omp",))[0], 1)
        self.assertEqual(self.call("uninstall", "--dry-run", agents=("omp",))[0], 0)
        self.assertFalse(self.home.exists())

    def test_omp_nested_commands_report_conflicts_without_blocking_other_agents(self):
        nested = self.commands / "team/audit.md"
        nested.parent.mkdir()
        nested.write_text("Audit")
        agents = ("opencode", "omp")
        result, output = self.call("install", agents=agents)
        self.assertEqual(result, 1, output)
        self.assertIn("subfolders are not scanned", output)
        self.assertTrue((self.opencode / "team/audit.md").is_symlink())
        self.assertTrue((self.omp / "review.md").is_symlink())
        self.assertFalse((self.omp / "team").exists())
        self.assertEqual(self.call("status", agents=("omp",))[0], 1)
        self.assertEqual(self.call("uninstall", agents=("omp",))[0], 0)
        self.assertTrue(nested.is_file())

    def test_omp_uninstall_preserves_replaced_command(self):
        self.assertEqual(self.call("install", agents=("omp",))[0], 0)
        target = self.omp / "review.md"
        target.unlink()
        target.write_text("User replacement")
        result, output = self.call("uninstall", agents=("omp",))
        self.assertEqual(result, 1, output)
        self.assertEqual(target.read_text(), "User replacement")
        self.assertEqual(len(self.records()), 1)

    def test_omp_uses_home_with_xdg_config_set(self):
        config, state = self.root / "xdg config", self.root / "xdg state"
        env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(config), XDG_STATE_HOME=str(state))
        result = subprocess.run(
            [sys.executable, "-m", "agent_command_manager", "install", str(self.repo), "--agent", "omp"],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.omp / "review.md").is_symlink())
        self.assertTrue((state / "agent-command-manager/links.json").exists())
        self.assertFalse(config.exists())

    def test_conflicting_files_and_links_are_preserved(self):
        self.claude.mkdir(parents=True)
        target = self.claude / "review.md"
        target.write_text("Existing")
        self.opencode.mkdir(parents=True)
        other = self.root / "other.md"
        other.write_text("Other")
        (self.opencode / "review.md").symlink_to(other)
        result, output = self.call("install")
        self.assertEqual(result, 1, output)
        self.assertEqual(target.read_text(), "Existing")
        self.assertEqual(os.readlink(self.opencode / "review.md"), str(other))
        self.assertFalse((self.state / "links.json").exists())

    def test_dry_runs_and_status_do_not_create_home(self):
        self.assertEqual(self.call("install", "--dry-run")[0], 0)
        self.assertEqual(self.call("status")[0], 1)
        self.assertEqual(self.call("uninstall", "--dry-run")[0], 0)
        self.assertFalse(self.home.exists())

    def test_uninstall_dry_run_and_modified_targets(self):
        self.call("install")
        self.assertEqual(self.call("uninstall", "--dry-run")[0], 0)
        self.assertTrue((self.claude / "review.md").is_symlink())
        changed = self.claude / "review.md"
        changed.unlink()
        changed.write_text("User replacement")
        result, output = self.call("uninstall")
        self.assertEqual(result, 1, output)
        self.assertEqual(changed.read_text(), "User replacement")
        self.assertFalse((self.opencode / "review.md").exists())
        self.assertTrue(self.source.exists())
        self.assertEqual(len(self.records()), 1)

    def test_unmanaged_matching_links_are_not_adopted(self):
        self.claude.mkdir(parents=True)
        target = self.claude / "review.md"
        target.symlink_to(self.source)
        self.assertEqual(self.call("install")[0], 0)
        self.assertEqual(len(self.records()), 1)
        self.assertEqual(self.call("uninstall")[0], 0)
        self.assertTrue(target.is_symlink())

    def test_broken_managed_links_can_be_removed(self):
        self.call("install")
        self.source.unlink()
        self.assertEqual(self.call("status")[0], 1)
        self.assertEqual(self.call("uninstall")[0], 0)
        self.assertFalse((self.claude / "review.md").is_symlink())
        self.assertEqual(self.records(), [])

    def test_missing_managed_link_is_reinstalled(self):
        self.call("install")
        (self.claude / "review.md").unlink()
        self.assertEqual(self.call("status")[0], 1)
        self.assertEqual(self.call("install")[0], 0)
        self.assertEqual(len(self.records()), 2)

    def test_deleted_collection_uninstalls_using_old_command_directory(self):
        self.call("install")
        moved = self.root / "moved commands"
        self.commands.rename(moved)
        self.assertEqual(self.call("uninstall", source=self.commands)[0], 0)
        self.assertFalse((self.claude / "review.md").is_symlink())
        self.assertTrue((moved / "review.md").exists())

    def test_legacy_directory_link_requires_explicit_migration(self):
        self.claude.parent.mkdir(parents=True)
        self.claude.symlink_to(self.commands, target_is_directory=True)
        result, output = self.call("install", agents=("claude",))
        self.assertEqual(result, 1, output)
        self.assertTrue(self.claude.is_symlink())
        state_before = sorted(self.state.iterdir())
        self.assertEqual(self.call("install", "--migrate-directory-link", "--dry-run", agents=("claude",))[0], 0)
        self.assertTrue(self.claude.is_symlink())
        self.assertEqual(sorted(self.state.iterdir()), state_before)
        self.assertFalse((self.state / "links.json").exists())
        self.assertEqual(self.call("install", "--migrate-directory-link", agents=("claude",))[0], 0)
        self.assertFalse(self.claude.is_symlink())
        self.assertTrue((self.claude / "review.md").is_symlink())
        self.assertEqual(self.call("uninstall", agents=("claude",))[0], 0)
        self.assertTrue(self.source.is_file())

    def test_unrelated_directory_link_cannot_be_migrated(self):
        other = self.root / "unrelated"
        other.mkdir()
        self.claude.parent.mkdir(parents=True)
        self.claude.symlink_to(other, target_is_directory=True)
        self.assertEqual(self.call("install", "--migrate-directory-link", agents=("claude",))[0], 1)
        self.assertTrue(self.claude.is_symlink())
        self.assertEqual(list(other.iterdir()), [])

    def test_nested_destination_symlink_is_preserved(self):
        nested = self.commands / "team/audit.md"
        nested.parent.mkdir()
        nested.write_text("Audit")
        external = self.root / "external"
        external.mkdir()
        self.claude.mkdir(parents=True)
        (self.claude / "team").symlink_to(external, target_is_directory=True)
        result, output = self.call("install", agents=("claude",))
        self.assertEqual(result, 1, output)
        self.assertEqual(list(external.iterdir()), [])
        self.assertTrue((self.claude / "review.md").is_symlink())

    def test_uninstall_refuses_changed_parent(self):
        self.call("install", agents=("claude",))
        original = self.claude.parent / "saved"
        self.claude.rename(original)
        self.claude.symlink_to(original, target_is_directory=True)
        self.assertEqual(self.call("uninstall", agents=("claude",))[0], 1)
        self.assertTrue((original / "review.md").is_symlink())

    def test_invalid_state_stops_before_changing_commands(self):
        self.state.mkdir(parents=True)
        (self.state / "links.json").write_text('{"version": 2, "links": []}')
        self.assertEqual(self.call("install")[0], 2)
        self.assertFalse(self.claude.exists())

    def test_out_of_scope_state_record_cannot_delete_a_link(self):
        outside = self.root / "outside.md"
        outside.symlink_to(self.source)
        self.state.mkdir(parents=True)
        (self.state / "links.json").write_text(json.dumps({"version": 1, "links": [{
            "collection": str(self.commands), "source": str(self.source),
            "target": str(outside), "agent": "claude",
        }]}))
        self.assertEqual(self.call("uninstall")[0], 2)
        self.assertTrue(outside.is_symlink())

    def test_source_links_rejected_and_hidden_files_ignored(self):
        (self.commands / ".private.md").write_text("Private")
        hidden = self.commands / ".hidden"
        hidden.mkdir()
        (hidden / "private.md").write_text("Private")
        self.assertEqual(self.call("install")[0], 0)
        self.assertFalse((self.claude / ".private.md").exists())
        self.assertFalse((self.claude / ".hidden").exists())
        (self.commands / "linked.md").symlink_to(self.source)
        self.assertEqual(self.call("install")[0], 2)

    def test_source_and_destination_must_not_overlap(self):
        self.assertEqual(self.call("install", source=self.home, agents=("claude",))[0], 2)
        self.claude.mkdir(parents=True)
        (self.claude / "local.md").write_text("Local")
        self.assertEqual(self.call("install", source=self.claude, agents=("claude",))[0], 2)

    def test_state_write_failure_rolls_back_new_link(self):
        with patch("agent_command_manager.cli.save_state", side_effect=OSError("disk full")):
            result, output = self.call("install", agents=("claude",))
        self.assertEqual(result, 2, output)
        self.assertFalse((self.claude / "review.md").is_symlink())

    def test_xdg_paths_and_cli_entrypoint_in_subprocess(self):
        config, state = self.root / "xdg config", self.root / "xdg state"
        env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(config), XDG_STATE_HOME=str(state))
        result = subprocess.run(
            [sys.executable, "-m", "agent_command_manager", "install", str(self.repo), "--agent", "opencode"],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((config / "opencode/commands/review.md").is_symlink())
        self.assertTrue((state / "agent-command-manager/links.json").exists())
        self.assertFalse(self.home.exists())


if __name__ == "__main__":
    unittest.main()
