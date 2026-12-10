"""Run with: python3 -B -m unittest discover -s tests -v"""

import copy
from dataclasses import asdict
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audio

REFERENCE = json.loads((ROOT / "tests/fixtures/audio/reference-pi4.json").read_text())


def alternative_snapshot():
    snapshot = copy.deepcopy(REFERENCE)
    snapshot[0]["id"] = 101
    snapshot[0]["info"]["props"].update({
        "device.name": "alsa_card.usb-other", "alsa.id": "OtherDAC", "api.alsa.card": "2",
    })
    snapshot[1]["id"] = 102
    snapshot[1]["info"]["props"].update({
        "device.id": "101", "api.alsa.pcm.card": "2", "node.name": "alsa_output.usb-other.stereo",
    })
    return snapshot


class DiscoveryTests(unittest.TestCase):
    def test_reference_hardware_identity_instead_of_generic_description(self):
        output, = audio.discover_outputs(REFERENCE)
        self.assertEqual(output.card_name, "IQaudIODAC")
        self.assertEqual(output.alsa_card_index, 0)
        self.assertEqual(output.alsa_card_id, "IQaudIODAC")
        self.assertEqual(output.endpoint_name, "IQaudIO DAC HiFi pcm512x-hifi-0")
        self.assertEqual(output.node_name, "alsa_output.platform-soc_sound.stereo-fallback")
        self.assertEqual(output.warnings, [])

    def test_multiple_devices_and_profiles_join_by_id_not_order_or_name(self):
        second_device, second_node = alternative_snapshot()
        extra_profile = copy.deepcopy(second_node)
        extra_profile["id"] = 103
        extra_profile["info"]["props"]["node.name"] = "alsa_output.usb-other.digital"
        outputs = audio.discover_outputs([
            second_node, REFERENCE[0], extra_profile, REFERENCE[1], second_device,
        ])
        self.assertEqual(len(outputs), 3)
        by_id = {output.node_id: output for output in outputs}
        self.assertEqual(by_id[60].device_id, 42)
        for node_id in [102, 103]:
            self.assertEqual(by_id[node_id].device_id, 101)
            self.assertEqual(by_id[node_id].alsa_card_index, 2)
            self.assertTrue(by_id[node_id].usable)

    def test_node_properties_can_fall_back_to_linked_device(self):
        snapshot = copy.deepcopy(REFERENCE)
        del snapshot[1]["info"]["props"]["api.alsa.pcm.card"]
        del snapshot[1]["info"]["props"]["device.api"]
        output, = audio.discover_outputs(snapshot)
        self.assertEqual(output.alsa_card_index, 0)
        self.assertTrue(output.usable)

    def test_missing_device_is_not_replaced_with_an_unrelated_device(self):
        snapshot = copy.deepcopy(REFERENCE)
        snapshot[1]["info"]["props"]["device.id"] = 999
        output, = audio.discover_outputs(snapshot)
        self.assertIsNone(output.device_id)
        self.assertIsNone(output.alsa_card_id)
        self.assertIn("Linked PipeWire device is missing", output.warnings)

    def test_incomplete_mapping_is_reported_without_dropping_sink(self):
        snapshot = copy.deepcopy(REFERENCE)
        del snapshot[1]["info"]["props"]["api.alsa.pcm.card"]
        del snapshot[0]["info"]["props"]["api.alsa.card"]
        del snapshot[1]["info"]["props"]["node.name"]
        output, = audio.discover_outputs(snapshot)
        self.assertIsNone(output.alsa_card_index)
        self.assertIsNone(output.node_name)
        self.assertEqual(len(output.warnings), 2)
        self.assertFalse(output.usable)

    def test_conflicting_card_numbers_are_flagged(self):
        snapshot = copy.deepcopy(REFERENCE)
        snapshot[1]["info"]["props"]["api.alsa.pcm.card"] = 5
        output, = audio.discover_outputs(snapshot)
        self.assertIn("Node and device disagree on ALSA card index", output.warnings)

    def test_non_alsa_sinks_and_capture_nodes_are_excluded(self):
        virtual = {"id": 80, "type": "PipeWire:Interface:Node", "info": {"props": {
            "media.class": "Audio/Sink", "node.name": "virtual-output",
        }}}
        source = copy.deepcopy(REFERENCE[1])
        source["id"] = 81
        source["info"]["props"]["media.class"] = "Audio/Source"
        self.assertEqual(len(audio.discover_outputs(REFERENCE + [virtual, source])), 1)

    def test_invalid_snapshot_and_duplicate_device_id_are_errors(self):
        for snapshot in [{}, [None], REFERENCE + [REFERENCE[0]]]:
            with self.subTest(snapshot=snapshot), self.assertRaises(audio.AudioError):
                audio.discover_outputs(snapshot)

    def test_pipewire_read_failures_are_actionable(self):
        failures = [FileNotFoundError(), subprocess.TimeoutExpired("pw-dump", 10),
                    subprocess.CalledProcessError(1, "pw-dump")]
        for failure in failures:
            with self.subTest(failure=failure), patch.object(audio.subprocess, "run", side_effect=failure):
                with self.assertRaises(audio.AudioError):
                    audio.read_pipewire_snapshot()
        for bad_data in ["", "not JSON", "[]\n[]"]:
            with self.subTest(data=bad_data), patch.object(audio.subprocess, "run") as run:
                run.return_value.stdout = bad_data
                with self.assertRaises(audio.AudioError):
                    audio.read_pipewire_snapshot()


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config = self.root / "local/audio.json"
        self.snapshot = copy.deepcopy(REFERENCE)
        self.messages = io.StringIO()
        self.redirect = redirect_stdout(self.messages)
        self.redirect.__enter__()
        self.addCleanup(self.redirect.__exit__, None, None, None)

    def configure(self, response="", reconfigure=False, refreshed=None):
        answers = iter(response.splitlines())
        if refreshed is None:
            refreshed = self.snapshot
        with patch.object(audio, "read_pipewire_snapshot", side_effect=[self.snapshot, refreshed]):
            with patch("builtins.input", side_effect=lambda _: next(answers, "")):
                audio.configure_audio(self.config, reconfigure=reconfigure)

    def save_reference(self):
        self.configure("y\n")
        return self.config.read_bytes()

    def test_single_output_saves_only_private_stable_fields(self):
        self.save_reference()
        self.assertEqual(json.loads(self.config.read_text()), {
            "schema_version": 1,
            "node_name": "alsa_output.platform-soc_sound.stereo-fallback",
            "device_name": "alsa_card.platform-soc_sound",
            "alsa_card_id": "IQaudIODAC",
            "card_name": "IQaudIODAC",
            "endpoint_name": "IQaudIO DAC HiFi pcm512x-hifi-0",
        })
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o600)
        self.assertEqual(list(self.config.parent.iterdir()), [self.config])

    def test_decline_and_eof_create_no_local_directory(self):
        for response in ["", "\n", "n\n"]:
            self.configure(response)
            self.assertFalse(self.config.parent.exists())
        with patch("builtins.input", side_effect=EOFError):
            self.assertEqual(audio.prompt("Save?"), "")

    def test_multiple_outputs_require_number_and_confirmation(self):
        self.snapshot += alternative_snapshot()
        for response in ["\n", "2\nn\n"]:
            self.configure(response)
            self.assertFalse(self.config.exists())
        for response in ["yes\n", "999999999999999999999999\n", "1+1\n"]:
            with self.assertRaises(audio.AudioError):
                self.configure(response)
            self.assertFalse(self.config.exists())
        self.configure("2\ny\n")
        self.assertEqual(audio.load_selection(self.config).alsa_card_id, "OtherDAC")

    def test_rerun_does_not_rewrite_or_depend_on_transient_ids(self):
        original = self.save_reference()
        timestamp = self.config.stat().st_mtime_ns
        self.snapshot[0]["id"] = 201
        self.snapshot[0]["info"]["props"]["api.alsa.card"] = 3
        self.snapshot[1]["id"] = 202
        self.snapshot[1]["info"]["props"].update({"device.id": 201, "api.alsa.pcm.card": 3})
        self.configure()
        self.assertEqual(self.config.read_bytes(), original)
        self.assertEqual(self.config.stat().st_mtime_ns, timestamp)

    def test_missing_saved_output_never_falls_back_to_only_available_output(self):
        original = self.save_reference()
        self.snapshot = alternative_snapshot()
        with self.assertRaises(audio.OutputUnavailable):
            self.configure("y\n")
        self.assertEqual(self.config.read_bytes(), original)
        self.configure("n\n", reconfigure=True)
        self.assertEqual(self.config.read_bytes(), original)
        self.configure("y\n", reconfigure=True)
        self.assertEqual(audio.load_selection(self.config).alsa_card_id, "OtherDAC")

    def test_same_node_name_with_changed_hardware_is_rejected(self):
        original = self.save_reference()
        self.snapshot[0]["info"]["props"]["alsa.id"] = "DifferentHardware"
        with self.assertRaises(audio.OutputUnavailable):
            self.configure()
        self.assertEqual(self.config.read_bytes(), original)

    def test_output_disappearing_during_confirmation_preserves_existing_file(self):
        original = self.save_reference()
        with self.assertRaises(audio.OutputUnavailable):
            self.configure("y\n", reconfigure=True, refreshed=[])
        self.assertEqual(self.config.read_bytes(), original)
        self.assertEqual(list(self.config.parent.iterdir()), [self.config])

    def test_changed_hardware_during_confirmation_is_not_saved(self):
        refreshed = copy.deepcopy(REFERENCE)
        refreshed[0]["info"]["props"]["device.name"] = "alsa_card.different"
        with self.assertRaises(audio.OutputUnavailable):
            self.configure("y\n", refreshed=refreshed)
        self.assertFalse(self.config.parent.exists())

    def test_empty_incomplete_and_ambiguous_outputs_cannot_be_saved(self):
        duplicate = copy.deepcopy(REFERENCE[1])
        duplicate["id"] = 61
        for snapshot in [[], [REFERENCE[1]], REFERENCE + [duplicate]]:
            self.snapshot = snapshot
            with self.assertRaises(audio.OutputUnavailable):
                self.configure("1\ny\n")
            self.assertFalse(self.config.parent.exists())

    def test_invalid_saved_json_is_never_overwritten(self):
        self.config.parent.mkdir()
        for contents in ["broken", "{}", '{"schema_version": 999}', "{}\n{}", "[]"]:
            self.config.write_text(contents)
            with self.assertRaises(audio.AudioError):
                self.configure("y\n", reconfigure=True)
            self.assertEqual(self.config.read_text(), contents)

    def test_config_schema_reports_bad_field(self):
        self.save_reference()
        valid = json.loads(self.config.read_text())
        for field, value in [("node_name", ""), ("device_name", 12), ("alsa_card_id", []),
                             ("schema_version", True), ("card_name", {}), ("endpoint_name", " ")]:
            data = dict(valid, **{field: value})
            self.config.write_text(json.dumps(data))
            with self.subTest(field=field), self.assertRaisesRegex(audio.AudioError, field):
                audio.load_selection(self.config)

    def test_failed_atomic_replace_preserves_existing_file_and_cleans_temp(self):
        original = self.save_reference()
        selected = audio.selection_for(audio.discover_outputs(alternative_snapshot())[0])
        with patch.object(audio.os, "replace", side_effect=OSError("Simulated write failure")):
            with self.assertRaises(OSError):
                audio.save_selection(self.config, selected)
        self.assertEqual(self.config.read_bytes(), original)
        self.assertEqual(list(self.config.parent.iterdir()), [self.config])

    def test_concurrent_configuration_change_is_not_overwritten(self):
        self.save_reference()
        other = audio.selection_for(audio.discover_outputs(alternative_snapshot())[0])

        def confirm(_):
            audio.save_selection(self.config, other)
            return True

        with patch.object(audio, "confirm_selection", side_effect=confirm):
            with self.assertRaisesRegex(audio.AudioError, "changed during confirmation"):
                self.configure(reconfigure=True)
        self.assertEqual(audio.load_selection(self.config), other)

    def test_symlinks_are_not_followed(self):
        target = self.root / "outside"
        target.mkdir()
        self.config.parent.symlink_to(target, target_is_directory=True)
        with self.assertRaises(audio.AudioError):
            self.configure("y\n")
        self.assertEqual(list(target.iterdir()), [])
        self.config.parent.unlink()
        self.config.parent.mkdir()
        self.config.symlink_to(target / "missing.json")
        with self.assertRaises(audio.AudioError):
            audio.load_selection(self.config)


class CommandLineTests(unittest.TestCase):
    def test_selected_node_prints_only_validated_data(self):
        selected = audio.selection_for(audio.discover_outputs(REFERENCE)[0])
        cases = [(None, REFERENCE, 1), (selected, [], 2),
                 (selected, alternative_snapshot(), 2), (selected, REFERENCE, 0)]
        for saved, snapshot, expected in cases:
            with self.subTest(saved=saved, snapshot=snapshot):
                stdout = io.StringIO()
                with patch.object(audio, "load_selection", return_value=saved), \
                     patch.object(audio, "read_pipewire_snapshot", return_value=snapshot), \
                     redirect_stdout(stdout), redirect_stderr(io.StringIO()):
                    self.assertEqual(audio.main(["selected-node"]), expected)
                self.assertEqual(stdout.getvalue(), selected.node_name + "\n" if expected == 0 else "")

    def test_discover_json_and_empty_result_exit_status(self):
        for snapshot, expected_status in [(REFERENCE, 0), ([], 2)]:
            stdout, stderr = io.StringIO(), io.StringIO()
            with patch.object(audio, "read_pipewire_snapshot", return_value=snapshot):
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    status = audio.main(["discover", "--json"])
            self.assertEqual(status, expected_status)
            self.assertEqual(json.loads(stdout.getvalue()), [asdict(o) for o in audio.discover_outputs(snapshot)])

    def test_discovery_failure_does_not_print_json_or_traceback(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(audio, "read_pipewire_snapshot", side_effect=audio.AudioError("Cannot connect")):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                self.assertEqual(audio.main(["discover", "--json"]), 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "Cannot connect\n")

    def test_real_cli_configure_check_and_discover_from_another_directory(self):
        # Only pw-dump is replaced; exercise the real CLI and disk persistence.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "checkout"
            (project / "scripts").mkdir(parents=True)
            script = project / "scripts/audio.py"
            shutil.copyfile(ROOT / "scripts/audio.py", script)
            binary = root / "pw-dump"
            binary.write_text(f"#!{sys.executable}\nprint({json.dumps(REFERENCE)!r})\n")
            binary.chmod(0o755)
            env = dict(os.environ, PATH=directory + os.pathsep + os.environ["PATH"])

            def run(*arguments, response=""):
                return subprocess.run(
                    [sys.executable, "-B", str(script), *arguments], input=response,
                    text=True, capture_output=True, env=env, cwd=root, check=False,
                )

            config = project / "local/audio.json"
            self.assertEqual(run("--help").returncode, 0)
            self.assertEqual(run("check").returncode, 1)
            self.assertFalse(config.parent.exists())
            result = run("configure", response="y\n")
            self.assertEqual(result.returncode, 0, result.stderr)
            original = config.read_bytes()
            timestamp = config.stat().st_mtime_ns
            self.assertEqual(run("check").returncode, 0)
            self.assertEqual(run("configure").returncode, 0)
            self.assertEqual(config.read_bytes(), original)
            self.assertEqual(config.stat().st_mtime_ns, timestamp)
            self.assertIn("IQaudIODAC — IQaudIO DAC HiFi", run("discover").stdout)
            self.assertEqual(len(json.loads(run("discover", "--json").stdout)), 1)
            self.assertEqual(run("selected-node").stdout,
                             "alsa_output.platform-soc_sound.stereo-fallback\n")
            self.assertEqual(run("configure", "--unknown").returncode, 2)
            config.write_text("broken")
            self.assertEqual(run("check").returncode, 1)
            self.assertEqual(config.read_text(), "broken")


if __name__ == "__main__":
    unittest.main()
