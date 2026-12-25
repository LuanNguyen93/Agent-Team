import json
import os
import re
import unittest

from _load import ROOT

REPO = os.path.dirname(os.path.dirname(ROOT))


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


def flat(text):
    """Collapse line wraps so a phrase is found wherever the prose breaks."""
    return " ".join(text.split())


def config_example(text):
    """The first ```json block that shows an .agent-team.json."""
    for block in re.findall(r"```json\n(.*?)\n```", text, re.S):
        if '"gates"' in block:
            return json.loads(block)
    return {}


class ReuseRecord(unittest.TestCase):
    def stack_init(self):
        return read(ROOT, "commands", "stack-init.md")

    def test_stack_init_example_carries_shared(self):
        shared = config_example(self.stack_init()).get("shared")
        self.assertIsInstance(shared, list, "no 'shared' list in the stack-init example")
        self.assertTrue(shared)
        for entry in shared:
            self.assertEqual(sorted(entry), ["holds", "path"])
            self.assertIsInstance(entry["path"], str)
            self.assertIsInstance(entry["holds"], str)

    def test_stack_init_requires_confirmation_and_evidence(self):
        body = flat(self.stack_init())
        self.assertIn("only the entries the person confirms", body)
        self.assertIn("omit the `shared` key", body)
        self.assertIn("A folder name alone is not evidence", body)

    def test_readme_documents_shared(self):
        example = config_example(read(REPO, "README.md"))
        self.assertIn("shared", example)


if __name__ == "__main__":
    unittest.main()
