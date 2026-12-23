"""Die Hilfe und die englische Referenz müssen alle installierten Befehle abdecken."""

import re
import shlex
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from cineyml.cli import build_parser
from cineyml.help import children, pages


class HelpPages(unittest.TestCase):
    def test_tree_and_all_options(self):
        root = build_parser()
        tree = root.format_help()
        self.assertIn("└─", tree)
        for group in pages(root):
            with self.subTest(page=group.prog):
                name = group.prog.split()[1:]
                expected = group.format_help()
                for flag in ("-h", "--help"):
                    buf = StringIO()
                    with redirect_stdout(buf), self.assertRaises(SystemExit) as result:
                        root.parse_args([*name, flag])
                    self.assertEqual(result.exception.code, 0)
                    self.assertEqual(buf.getvalue(), expected)
                for section in ("Aufruf", "Optionen", "Beispiele", "Exitcodes"):
                    self.assertIn(section, expected)
                for action in group._actions:
                    for opt in action.option_strings:
                        self.assertIn(opt, expected)
                if name:
                    self.assertIn(" ".join(name), tree)
                if children(group):
                    self.assertIn("Befehle", expected)

    def test_readme_cli_coverage(self):
        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text()
        index = readme.split("| Task | Commands |")[1].split("### Project and screenplay")[0]
        for parser in pages(build_parser()):
            if children(parser):
                continue
            self.assertIn(parser.prog, readme)
            self.assertIn("`" + parser.prog.removeprefix("cineyml ") + "`", index)
            lines = [
                s
                for s in readme.splitlines()
                if re.search(r"(^|\x60)" + re.escape(parser.prog) + r"(?: |$|\x60)", s)
            ]
            for option in parser._actions:
                for name in option.option_strings:
                    self.assertIn(name, readme)
                    if name not in ("-h", "--help"):
                        self.assertTrue(any(name in line for line in lines), (parser.prog, name))

    def test_examples_are_calls_of_their_command(self):
        root = build_parser()
        for page in pages(root):
            with self.subTest(page=page.prog):
                samples = [
                    s
                    for s in page.format_help().split("Beispiele")[-1].splitlines()
                    if s.startswith("cineyml ")
                ]
                self.assertTrue(samples)
                for syntax in samples:
                    self.assertTrue(syntax.startswith(page.prog + " "))
                    args = shlex.split(syntax)[1:]
                    if args[-1] == "--help":
                        with redirect_stdout(StringIO()), self.assertRaises(SystemExit) as result:
                            root.parse_args(args)
                        self.assertEqual(result.exception.code, 0)
                    else:
                        self.assertTrue(callable(root.parse_args(args).handler))
