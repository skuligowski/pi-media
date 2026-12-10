"""Run the actual shell executor with fake PipeWire/systemd commands."""

import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audio

SNAPSHOT = json.loads((ROOT / "tests/fixtures/audio/reference-pi4.json").read_text())
COMMAND_STUB = '''
import json, os, sys
from pathlib import Path
command = Path(sys.argv[0]).name
arguments = sys.argv[1:]
with open(os.environ["TEST_COMMANDS"], "a") as trace:
    trace.write(json.dumps([command, *arguments]) + "\\n")
unit = Path(os.environ["TEST_UNIT"])
if command == "id":
    print("1000")
elif command == "pw-dump":
    print(Path(os.environ["TEST_SNAPSHOT"]).read_text())
elif command == "systemctl":
    if "--property=FragmentPath" in arguments:
        print(os.environ.get("TEST_FRAGMENT", str(unit)))
    elif "--property=DropInPaths" in arguments:
        print(os.environ.get("TEST_DROP_INS", ""))
    elif "daemon-reload" in arguments and os.environ.get("TEST_FAIL_RELOAD"):
        sys.exit(1)
    elif "is-active" in arguments:
        print("active")
elif command == "systemd-analyze":
    candidate = Path(arguments[-1]).read_text()
    assert '--audio-device "alsa_output.platform-soc_sound.stereo-fallback"' in candidate
    assert '${initial_volume}' not in candidate
    if os.environ.get("TEST_CONCURRENT_EDIT"):
        unit.write_text("Concurrent edit\\n")
    if os.environ.get("TEST_FAIL_VERIFY"):
        sys.exit(1)
elif command == "mv":
    sys.exit(1)
'''


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "project with spaces"
        self.project.mkdir()
        shutil.copyfile(ROOT / "install.sh", self.project / "install.sh")
        shutil.copytree(ROOT / "scripts", self.project / "scripts")
        shutil.copytree(ROOT / "config", self.project / "config")
        audio.save_selection(self.project / "local/audio.json",
                             audio.selection_for(audio.discover_outputs(SNAPSHOT)[0]))
        shutil.copyfile(ROOT / "config/soloist.json.example", self.project / "local/soloist.json")
        self.unit = self.root / "user config/systemd/user/soloist.service"
        self.trace = self.root / "commands.jsonl"
        self.snapshot = self.root / "snapshot.json"
        self.snapshot.write_text(json.dumps(SNAPSHOT))
        self.bin = self.root / "bin"
        self.bin.mkdir()
        for command in ["id", "pw-dump", "systemctl", "systemd-analyze"]:
            self.stub(command)
        (self.bin / "python3").symlink_to(sys.executable)
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
                        XDG_CONFIG_HOME=str(self.root / "user config"),
                        TEST_COMMANDS=str(self.trace), TEST_UNIT=str(self.unit),
                        TEST_SNAPSHOT=str(self.snapshot), PYTHONDONTWRITEBYTECODE="1")

    def stub(self, name):
        path = self.bin / name
        path.write_text(f"#!{sys.executable}\n" + COMMAND_STUB)
        path.chmod(0o755)

    def run_installer(self, *arguments, response="", **environment):
        return subprocess.run(["bash", str(self.project / "install.sh"), *arguments],
                              cwd=self.root, env=dict(self.env, **environment), input=response,
                              capture_output=True, text=True, check=False)

    def existing_unit(self):
        self.unit.parent.mkdir(parents=True)
        self.unit.write_text("[Service]\n# Existing custom unit\nExecStart=/usr/local/bin/soloist\n")
        self.unit.chmod(0o640)
        return self.unit.read_bytes()

    def commands(self):
        return [json.loads(line) for line in self.trace.read_text().splitlines()]

    def test_dry_run_prints_unit_without_files_or_systemd_calls(self):
        result = self.run_installer("--dry-run", "--restart")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("[Unit]\n"))
        self.assertFalse(self.unit.parent.exists())
        self.assertFalse(any(command[0].startswith("system") for command in self.commands()))

    def test_install_rerun_and_explicit_restart(self):
        first = self.run_installer()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(stat.S_IMODE(self.unit.stat().st_mode), 0o644)
        timestamp = self.unit.stat().st_mtime_ns
        self.assertFalse(any("restart" in command for command in self.commands()))
        second = self.run_installer("--restart")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.unit.stat().st_mtime_ns, timestamp)
        self.assertEqual(list(self.unit.parent.iterdir()), [self.unit])
        self.assertIn(["systemctl", "--user", "enable", "soloist.service"], self.commands())
        self.assertEqual(self.commands()[-2:], [
            ["systemctl", "--user", "restart", "soloist.service"],
            ["systemctl", "--user", "is-active", "soloist.service"],
        ])

    def test_update_backs_up_original_and_preserves_permissions(self):
        original = self.existing_unit()
        result = self.run_installer()
        self.assertEqual(result.returncode, 0, result.stderr)
        backups = list(self.unit.parent.glob("soloist.service.backup.*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), original)
        self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.unit.stat().st_mode), 0o640)

    def test_missing_dac_or_bad_settings_stop_before_systemd(self):
        self.snapshot.write_text("[]")
        self.assertNotEqual(self.run_installer().returncode, 0)
        self.snapshot.write_text(json.dumps(SNAPSHOT))
        (self.project / "local/soloist.json").write_text("{}")
        self.assertNotEqual(self.run_installer().returncode, 0)
        self.assertFalse(self.unit.parent.exists())
        self.assertFalse(any(command[0].startswith("system") for command in self.commands()))

    def test_first_selection_requires_confirmation_and_dry_run_never_saves(self):
        selection = self.project / "local/audio.json"
        selection.unlink()
        self.assertNotEqual(self.run_installer("--dry-run").returncode, 0)
        self.assertFalse(selection.exists())
        self.assertNotEqual(self.run_installer(response="n\n").returncode, 0)
        self.assertFalse(selection.exists())
        result = self.run_installer(response="y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(selection.exists())

    def test_verify_failure_or_overrides_preserve_original(self):
        original = self.existing_unit()
        for environment in [{"TEST_FAIL_VERIFY": "1"}, {"TEST_DROP_INS": "/custom.conf"},
                            {"TEST_FRAGMENT": "/another/soloist.service"}]:
            with self.subTest(environment=environment):
                self.assertNotEqual(self.run_installer(**environment).returncode, 0)
                self.assertEqual(self.unit.read_bytes(), original)
                self.assertEqual(list(self.unit.parent.iterdir()), [self.unit])

    def test_symlink_and_concurrent_edit_are_not_overwritten(self):
        self.existing_unit()
        result = self.run_installer(TEST_CONCURRENT_EDIT="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.unit.read_text(), "Concurrent edit\n")
        target = self.root / "other.service"
        self.unit.rename(target)
        self.unit.symlink_to(target)
        self.assertNotEqual(self.run_installer().returncode, 0)
        self.assertEqual(target.read_text(), "Concurrent edit\n")

    def test_failed_replace_keeps_original_and_cleans_stage(self):
        original = self.existing_unit()
        self.stub("mv")
        self.assertNotEqual(self.run_installer().returncode, 0)
        self.assertEqual(self.unit.read_bytes(), original)
        self.assertFalse(list(self.unit.parent.glob(".pi-media.*")))
        self.assertFalse(any("daemon-reload" in command for command in self.commands()))

    def test_reload_failure_is_reported_and_rerun_recovers(self):
        self.existing_unit()
        result = self.run_installer("--restart", TEST_FAIL_RELOAD="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Service file is installed", result.stderr)
        self.assertFalse(any("restart" in command for command in self.commands()))
        timestamp = self.unit.stat().st_mtime_ns
        result = self.run_installer()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.unit.stat().st_mtime_ns, timestamp)


if __name__ == "__main__":
    unittest.main()
