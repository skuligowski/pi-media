"""Pure template rendering tests; installation is tested through install.sh."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import render_service as renderer

SETTINGS = {"device_name": "Living Room", "initial_volume": 12, "cache_size": 256}
NEW_NODE = "alsa_output.usb-example.analog-stereo"
TEMPLATE = ROOT / "config/systemd/soloist.service.in"


class TemplateTests(unittest.TestCase):
    def render(self, node=NEW_NODE, **settings):
        with patch.object(renderer, "load_settings", return_value=dict(SETTINGS, **settings)):
            return renderer.render_service(TEMPLATE, Path("unused.json"), node)

    def test_renders_local_values_and_keeps_systemd_home_specifier(self):
        rendered = self.render()
        for argument in ['--device-name "Living Room"', f'--audio-device "{NEW_NODE}"',
                         "--initial-volume 12", "--cache-size 256",
                         "--data-dir %h/.local/share/renderer", "--cache-dir %h/.cache/renderer"]:
            self.assertIn(argument, rendered)
        self.assertNotIn("${", rendered)
        self.assertIn("UMask=0077", rendered)
        self.assertIn("WantedBy=default.target", rendered)

    def test_user_values_are_literal_and_not_recursive_placeholders(self):
        rendered = self.render(device_name='Room "A" %h ${audio_device} \\ Music')
        self.assertIn(r'--device-name "Room \"A\" %%h $${audio_device} \\ Music"', rendered)
        self.assertIn(f'--audio-device "{NEW_NODE}"', rendered)

    def test_rejects_control_characters_in_values(self):
        for value in ["", "a\nRestart=no", "a\r", "a\0", "a\t", "a\x7f"]:
            with self.subTest(value=value), self.assertRaises(renderer.RenderError):
                self.render(node=value)

    def test_unknown_or_broken_placeholder_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            template = Path(directory) / "soloist.service.in"
            for contents in ["ExecStart=${unknown}", "ExecStart=${broken"]:
                template.write_text(contents)
                with patch.dict(globals(), TEMPLATE=template):
                    with self.assertRaisesRegex(renderer.RenderError, "placeholder"):
                        self.render()

    def test_missing_invalid_or_unknown_settings_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "soloist.json"
            with self.assertRaisesRegex(renderer.RenderError, "Create local/soloist.json"):
                renderer.load_settings(settings)
            invalid = ["broken", "[]", "{}", json.dumps(dict(SETTINGS, typo=1))]
            for name, value in [("device_name", " "), ("device_name", 1),
                                ("initial_volume", True), ("initial_volume", -1),
                                ("initial_volume", 101), ("cache_size", 0), ("cache_size", "512")]:
                invalid.append(json.dumps(dict(SETTINGS, **{name: value})))
            for contents in invalid:
                settings.write_text(contents)
                with self.subTest(contents=contents), self.assertRaises(renderer.RenderError):
                    renderer.load_settings(settings)
            settings.write_text(json.dumps(SETTINGS))
            self.assertEqual(renderer.load_settings(settings), SETTINGS)



if __name__ == "__main__":
    unittest.main()
