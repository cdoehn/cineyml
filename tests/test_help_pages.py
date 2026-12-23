"""Die Hilfe und die englische Referenz müssen alle installierten Befehle abdecken."""

import os
import re
import shlex
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from cineyml.cli import build_parser
from cineyml.help import children, pages


class Terminal(StringIO):
    def isatty(self):
        return True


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
                for section in ("CineYML  /  Help", "Usage", "Options", "Examples", "Exit codes"):
                    self.assertIn(section, expected)
                self.assertIn("Show this help and exit.", expected)
                self.assertIn("Invalid command or arguments", expected)
                for action in group._actions:
                    for opt in action.option_strings:
                        self.assertIn(opt, expected)
                if name:
                    self.assertIn(" ".join(name), tree)
                if children(group):
                    self.assertIn("Commands", expected)

    def test_english_arguments_options_and_notes(self):
        root = build_parser()
        for page in pages(root):
            with self.subTest(page=page.prog):
                help_text = page.format_help()
                self.assertNotRegex(
                    help_text,
                    r"[äöüÄÖÜß]|\b(Hilfe|Aufruf|Befehle|Argumente|Optionen|Pflicht|Hinweise|"
                    r"Beispiele|Exitcodes|ORDNER|DATEI|FASSUNG|BEFEHL|SPRACHE|KONTO|SPUR)\b",
                )
                if "[--project" in help_text and page is not root:
                    self.assertIn("--project DIRECTORY (optional, before the command)", help_text)
        element = children(children(root)["element"])["delete"].format_help()
        self.assertIn("Arguments", element)
        self.assertIn("ALIAS (required)", element)
        self.assertIn("--confirm ACCOUNT:ID (required)", element)
        self.assertIn("Notes", element)
        self.assertIn("Permanently delete the remote element", element)

    @patch.dict(os.environ, {"TERM": "xterm-256color"}, clear=True)
    def test_specroad_colors_on_every_page(self):
        root = build_parser()
        for page in pages(root):
            for flag in ("-h", "--help"):
                with self.subTest(page=page.prog, flag=flag):
                    out = Terminal()
                    with redirect_stdout(out), self.assertRaises(SystemExit) as result:
                        root.parse_args([*page.prog.split()[1:], flag])
                    self.assertEqual(result.exception.code, 0)
                    colored = out.getvalue()
                    self.assertIn("\033[1;38;2;255;204;136mUsage\033[0m", colored)
                    self.assertIn("\033[38;2;168;132;155m─", colored)
                    self.assertIn("\033[38;2;165;229;224mcineyml\033[0m", colored)
                    self.assertIn("\033[38;2;208;177;194m (optional)\033[0m", colored)
                    for action in page._actions:
                        for opt in action.option_strings:
                            self.assertIn(f"\033[1;38;2;195;203;255m{opt}\033[0m", colored)
                    for name in children(page):
                        self.assertIn(f"\033[1;38;2;244;183;206m{name}\033[0m", colored)
                    plain = re.sub(r"\033\[[0-9;]+m([^\n\033]+)\033\[0m", r"\1", colored)
                    self.assertEqual(plain, page.format_help())

    @patch.dict(os.environ, {"TERM": "xterm-256color"}, clear=True)
    def test_destination_controls_color(self):
        root = build_parser()
        with redirect_stdout(Terminal()):
            target = StringIO()
            root.print_help(file=target)
            self.assertEqual(target.getvalue(), root.format_help())
        out = Terminal()
        root.print_help(file=out)
        self.assertIn("\033[1;38;2;244;183;206masset import\033[0m", out.getvalue())
        for env in ({"NO_COLOR": ""}, {"NO_COLOR": "1"}, {"TERM": "dumb"}):
            with self.subTest(env=env), patch.dict(os.environ, env):
                for page in pages(root):
                    target = Terminal()
                    page.print_help(file=target)
                    self.assertEqual(target.getvalue(), page.format_help())

    @patch.dict(os.environ, {"TERM": "xterm-256color"}, clear=True)
    @patch("os.get_terminal_size", return_value=os.terminal_size((32, 24)))
    def test_narrow_terminal_preserves_options_and_copyable_examples(self, size):
        for page in pages(build_parser()):
            with self.subTest(page=page.prog):
                target = Terminal()
                with patch.object(target, "fileno", return_value=42):
                    page.print_help(file=target)
                size.assert_called_with(42)
                plain = re.sub(r"\033\[[0-9;]+m", "", target.getvalue())
                body, examples = plain.split("Examples  ")
                for line in body.splitlines():
                    self.assertLessEqual(len(line), 32, line)
                for action in page._actions:
                    for opt in action.option_strings:
                        self.assertIn(opt, body)
                self.assertEqual(
                    examples.splitlines()[1:],
                    page.format_help().split("Examples  ")[1].splitlines()[1:],
                )

    def test_readme_examples_cover_all_commands_and_groups(self):
        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text()
        index = readme.split("### All commands at a glance")[1].split("\n### ")[0]
        root = build_parser()
        rows = re.findall(r"^\| `(cineyml [^`]+)` \| (.+) \|$", index, re.MULTILINE)
        seen = set()
        for example, explanation in rows:
            with self.subTest(example=example):
                self.assertTrue(explanation.strip())
                args = shlex.split(example)[1:]
                node = root
                for word in args:
                    if word not in children(node):
                        break
                    node = children(node)[word]
                self.assertNotIn(node.prog, seen)
                seen.add(node.prog)
                if children(node):
                    self.assertEqual(example, node.prog + " --help")
                else:
                    self.assertTrue(callable(root.parse_args(args).handler))
        self.assertEqual(seen, {page.prog for page in pages(root)})

    def test_readme_cli_coverage(self):
        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text()
        for parser in pages(build_parser()):
            self.assertIn(parser.prog, readme)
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
                    for s in page.format_help().split("Examples")[-1].splitlines()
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
