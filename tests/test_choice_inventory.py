"""Keep all application-owned dropdowns on the common sizing and input path."""

import ast
import unittest
from pathlib import Path


class ChoiceInventory(unittest.TestCase):
    def test_desktop_uses_shared_dropdown(self):
        package = Path(__file__).resolve().parents[1] / "adamcontroller"
        self.assertTrue((package / "desktopcontrols.py").is_file())
        problems = []
        for path in package.rglob("*.py"):
            if path == package / "desktopcontrols.py":
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if (isinstance(node, ast.alias) and node.name == "QComboBox") or (
                    isinstance(node, ast.Attribute) and node.attr == "QComboBox"
                ):
                    problems.append(f"{path.name}:{node.lineno}")
        self.assertEqual(problems, [], "Use desktopcontrols.ChoiceBox for application fields")
