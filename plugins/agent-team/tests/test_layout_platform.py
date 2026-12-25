import json
import os
import re
import unittest

from _load import ROOT


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


def config_example(text):
    """The first ```json block that shows an .agent-team.json."""
    for block in re.findall(r"```json\n(.*?)\n```", text, re.S):
        if '"gates"' in block:
            return json.loads(block)
    return {}


class ReactNativeProfile(unittest.TestCase):
    def profile(self):
        return read(ROOT, "stacks", "react-native-expo.md")

    def test_profile_has_gates_and_names_expo(self):
        body = self.profile()
        self.assertIn("## Gates", body)
        self.assertIn("`expo`", body)
        self.assertIn("`react-native`", body)

    def test_profile_points_to_ui_layout(self):
        self.assertIn("`ui-layout`", self.profile())


class AppVerifyAndroid(unittest.TestCase):
    def app_verify(self):
        return read(ROOT, "skills", "app-verify", "SKILL.md")

    def test_expo_has_a_run_row(self):
        self.assertIn("| Expo / React Native |", self.app_verify())

    def test_captures_the_screen(self):
        self.assertIn("screencap", self.app_verify())

    def test_restores_every_setting_it_changes(self):
        body = self.app_verify()
        for command in ("wm size reset", "wm density reset",
                        "settings get system font_scale"):
            self.assertIn(command, body)
        # Restoring applies to every device, so it cannot sit in the
        # paragraph that is only about a physical phone.
        restore = next(p for p in body.split("\n\n") if "wm size reset" in p)
        self.assertNotIn("physical", restore)
        self.assertIn("on any device, read the old values", " ".join(body.split()))

    def test_expo_start_does_not_wait_for_a_keypress(self):
        row = next(line for line in self.app_verify().splitlines()
                   if line.startswith("| Expo / React Native |"))
        self.assertIn("`npx expo start --android`", row)

    def test_android_runs_in_the_background_and_names_the_device(self):
        body = " ".join(self.app_verify().split())
        for phrase in ("in the background", "`adb wait-for-device`",
                       "`adb -s <serial>`", "not into the repository"):
            self.assertIn(phrase, body)

    def test_ios_is_reported_as_not_rendered(self):
        lines = [p for p in self.app_verify().split("\n\n") if "iOS" in p]
        self.assertTrue(lines, "app-verify says nothing about iOS")
        self.assertIn("not rendered", " ".join(lines[0].split()))


class NoUiHint(unittest.TestCase):
    def test_ui_layout_is_left_out_of_a_project_with_no_ui(self):
        script = read(ROOT, "scripts", "session-routing.sh")
        line = next(l for l in script.splitlines() if "are not in play" in l)
        self.assertIn(" ui-layout,", line)


class StackInitMinWidth(unittest.TestCase):
    def test_example_carries_min_width_on_a_ui_surface(self):
        surfaces = config_example(
            read(ROOT, "commands", "stack-init.md")).get("surfaces", {})
        self.assertEqual(surfaces.get("minWidth"), 320)
        self.assertIs(surfaces.get("ui"), True)


if __name__ == "__main__":
    unittest.main()
