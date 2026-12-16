"""Examples, README output and packaging documentation stay in sync."""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Dict

from logframes import __version__
from tests.support import ROOT, run_tool

EXAMPLES = ROOT / "examples"
EXPECTED_UNIT_TESTS = 208
EXAMPLE_FILES = [
    "access.log",
    "app.jsonl",
    "broken.log",
    "clean.jsonl",
    "journal.jsonl",
]

MIT_TEXT = (
    "MIT License\n"
    "\n"
    "Copyright (c) 2026 David Pluhařík\n"
    "\n"
    "Permission is hereby granted, free of charge, to any person obtaining a copy\n"
    'of this software and associated documentation files (the "Software"), to deal\n'
    "in the Software without restriction, including without limitation the rights\n"
    "to use, copy, modify, merge, publish, distribute, sublicense, and/or sell\n"
    "copies of the Software, and to permit persons to whom the Software is\n"
    "furnished to do so, subject to the following conditions:\n"
    "\n"
    "The above copyright notice and this permission notice shall be included in all\n"
    "copies or substantial portions of the Software.\n"
    "\n"
    'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR\n'
    "IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,\n"
    "FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE\n"
    "AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER\n"
    "LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,\n"
    "OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE\n"
    "SOFTWARE.\n"
)


def normalized(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def example_bytes(directory: Path) -> Dict[str, bytes]:
    return {name: (directory / name).read_bytes() for name in EXAMPLE_FILES}


class DemoGeneratorTests(unittest.TestCase):
    def test_make_demo_check_passes(self):
        proc = run_tool("tools/make_demo.py", "--check")
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertEqual(proc.stdout, "examples/ is up to date (5 files)\n")
        self.assertEqual(proc.stderr, "")

    def test_example_directory_shape(self):
        names = sorted(path.name for path in EXAMPLES.iterdir())
        self.assertEqual(names, EXAMPLE_FILES)
        self.assertTrue(all((EXAMPLES / name).is_file() for name in EXAMPLE_FILES))
        access = (EXAMPLES / "access.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(access), 19)
        self.assertIn('"GET /api/orders/1042 HTTP/1.1" 502 157', access[2])
        app = (EXAMPLES / "app.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(app), 12)
        self.assertIn('"level":"error"', app[1])
        journal = (EXAMPLES / "journal.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(journal), 10)
        self.assertIn('"__REALTIME_TIMESTAMP"', journal[0])
        self.assertIn('"PRIORITY":"3"', journal[1])
        self.assertEqual(
            len((EXAMPLES / "clean.jsonl").read_text(encoding="utf-8").splitlines()), 4
        )
        self.assertEqual(len((EXAMPLES / "broken.log").read_text(encoding="utf-8").splitlines()), 3)

    def test_generator_writes_and_checks_temporary_directory(self):
        with tempfile.TemporaryDirectory(prefix="logframes-demo-test-") as tmp:
            out = Path(tmp) / "examples"
            proc = run_tool("tools/make_demo.py", "--out", str(out))
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            self.assertEqual(proc.stdout, "wrote 5 files to {}\n".format(out))
            self.assertEqual(proc.stderr, "")
            self.assertEqual(example_bytes(out), example_bytes(EXAMPLES))
            check = run_tool("tools/make_demo.py", "--out", str(out), "--check")
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
            self.assertEqual(check.stdout, "examples/ is up to date (5 files)\n")

    def test_generator_is_deterministic(self):
        with tempfile.TemporaryDirectory(prefix="logframes-demo-a-") as first:
            with tempfile.TemporaryDirectory(prefix="logframes-demo-b-") as second:
                for directory in (first, second):
                    proc = run_tool("tools/make_demo.py", "--out", directory)
                    self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
                    self.assertEqual(proc.stderr, "")
                self.assertEqual(example_bytes(Path(first)), example_bytes(Path(second)))

    def test_check_detects_missing_or_changed_files(self):
        for case in ("missing_file", "changed_file", "empty_directory"):
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory(prefix="logframes-demo-stale-") as tmp:
                    copy = Path(tmp) / "examples"
                    if case != "empty_directory":
                        copy.mkdir()
                        for name in EXAMPLE_FILES:
                            shutil.copy2(str(EXAMPLES / name), str(copy / name))
                    if case == "missing_file":
                        (copy / "clean.jsonl").unlink()
                        wanted = "clean.jsonl"
                    elif case == "changed_file":
                        path = copy / "broken.log"
                        path.write_text(
                            path.read_text(encoding="utf-8") + "extra\n", encoding="utf-8"
                        )
                        wanted = "broken.log"
                    else:
                        wanted = None
                    proc = run_tool("tools/make_demo.py", "--out", str(copy), "--check")
                    self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                    self.assertEqual(proc.stderr, "")
                    self.assertTrue(proc.stdout.startswith("examples/ is out of date: "))
                    if wanted is None:
                        self.assertIn("access.log", proc.stdout)
                    else:
                        self.assertIn(wanted, proc.stdout)

    def test_check_missing_directory_or_regular_file(self):
        with tempfile.TemporaryDirectory(prefix="logframes-demo-missing-") as tmp:
            missing = Path(tmp) / "examples-not-here"
            proc = run_tool("tools/make_demo.py", "--out", str(missing), "--check")
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(proc.stderr, "")
            self.assertTrue(proc.stdout.startswith("examples/ is out of date: "))
            regular = Path(tmp) / "file"
            regular.write_text("x", encoding="utf-8")
            proc = run_tool("tools/make_demo.py", "--out", str(regular), "--check")
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(proc.stderr, "")
            self.assertTrue(proc.stdout.startswith("examples/ is out of date: "))


class DocumentationTests(unittest.TestCase):
    def readme(self) -> str:
        return (ROOT / "README.md").read_text(encoding="utf-8")

    def test_check_readme_script_matches_current_output(self):
        proc = run_tool("scripts/check_readme.py")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(proc.stdout, "6 of 6 documented command blocks match real output\n")
        self.assertEqual(proc.stderr, "")

    def test_readme_documents_sections_and_behavior(self):
        text = normalized(self.readme())
        for phrase in (
            "# logframes",
            "## Purpose",
            "## Problem",
            "## Features",
            "## How it works",
            "## Requirements",
            "## Installation",
            "## Input formats",
            "## Quick start",
            "## CLI reference",
            "## JSON output",
            "## Configuration",
            "## Security notes",
            "## Limitations",
            "## Development",
            "## License",
            "logframes frames [options] FILE...",
            "logframes check [options] FILE...",
            "logframes stats [options] FILE...",
            "logframes frames examples/access.log examples/app.jsonl examples/journal.jsonl",
            "logframes check examples/access.log examples/app.jsonl examples/journal.jsonl",
            "logframes stats examples/access.log examples/app.jsonl examples/journal.jsonl",
            "logframes check examples/clean.jsonl",
            "logframes stats examples/clean.jsonl",
            "logframes frames examples/broken.log",
            "--window",
            "--threshold",
            "--gap",
            "--top",
            "--since",
            "--until",
            "--format",
            "--json",
            "--version",
            "Python 3.9",
            "zero third-party packages",
            "MIT",
            "0.1.0",
            "deterministic",
            "no machine learning",
            "fixed-window error counts",
            "Exit codes",
            "burst factor",
            "baseline median",
            "malformed lines:",
            "invalid-json",
            "missing-field",
            "invalid-timestamp",
            "invalid-priority",
            "invalid-field",
            "unrecognized-line",
            "journald",
            "nginx-access",
            "nginx-error",
            "`-` for standard input",
            "The checked-in test suite has {} tests.".format(EXPECTED_UNIT_TESTS),
        ):
            self.assertIn(phrase, text, phrase)
        self.assertNotIn("@@" + "media", text)
        self.assertNotIn("TO" + "DO", text)

    def test_readme_console_blocks_are_only_the_checked_ones(self):
        text = self.readme()
        blocks = text.split("```console\n")[1:]
        self.assertEqual(len(blocks), 6)
        commands = [block.splitlines()[0] for block in blocks]
        self.assertEqual(
            commands,
            [
                "$ logframes frames examples/access.log examples/app.jsonl examples/journal.jsonl",
                "$ logframes check examples/access.log examples/app.jsonl examples/journal.jsonl",
                "$ logframes stats examples/access.log examples/app.jsonl examples/journal.jsonl",
                "$ logframes check examples/clean.jsonl",
                "$ logframes stats examples/clean.jsonl",
                "$ logframes frames examples/broken.log",
            ],
        )

    def test_readme_json_example_matches_cli(self):
        text = self.readme()
        parts = text.split("```json\n")
        blocks = [part.split("```")[0] for part in parts[1:]]
        self.assertEqual(len(blocks), 1)
        documented = json.loads(blocks[0])
        proc = run_tool(
            "-m",
            "logframes",
            "--json",
            "check",
            "examples/access.log",
            "examples/app.jsonl",
            "examples/journal.jsonl",
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertEqual(json.loads(proc.stdout), documented)
        self.assertEqual(
            list(documented),
            [
                "ok",
                "files",
                "format",
                "window",
                "threshold",
                "gap",
                "top",
                "since",
                "until",
                "total_events",
                "errors",
                "warnings",
                "info",
                "malformed",
                "baseline_median",
                "frames",
                "issues",
            ],
        )
        self.assertFalse(documented["ok"])
        self.assertEqual(
            documented["files"],
            ["examples/access.log", "examples/app.jsonl", "examples/journal.jsonl"],
        )
        self.assertEqual(documented["format"], "auto")
        self.assertEqual(documented["window"], 60)
        self.assertEqual(documented["threshold"], 3)
        self.assertEqual(documented["gap"], 0)
        self.assertEqual(documented["top"], 5)
        self.assertIsNone(documented["since"])
        self.assertIsNone(documented["until"])
        self.assertEqual(documented["total_events"], 41)
        self.assertEqual(documented["errors"], 21)
        self.assertEqual(documented["warnings"], 4)
        self.assertEqual(documented["info"], 16)
        self.assertEqual(documented["malformed"], 0)
        self.assertEqual(len(documented["frames"]), 2)
        self.assertEqual(documented["frames"][0]["id"], "frame-1")
        self.assertEqual(documented["frames"][1]["id"], "frame-2")
        self.assertEqual(documented["issues"], [])

    def test_changelog_is_current(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertTrue(
            text.startswith("# Changelog\n\n## 0.1.0 — 2026-12-16\n\nInitial release.\n")
        )
        flat = normalized(text)
        for phrase in (
            "`logframes frames FILE...`",
            "`logframes check FILE...`",
            "`logframes stats FILE...`",
            "fixed-window",
            "journald JSON",
            "nginx access/error",
            "JSON-line",
            "`--window`, `--threshold`, `--gap`, `--top`, `--since`, `--until`, `--format` and `--json`",
            "parse issues",
            "Exit 0 clean or completed, 1 frames found by `check`, 2 usage, I/O or option errors",
            "matrix for Python 3.9, 3.11, 3.13 and 3.14",
            "Python 3.9+, zero runtime dependencies",
            "Read-only and offline",
        ):
            self.assertIn(phrase, flat, phrase)
        self.assertEqual(
            text.rstrip("\n").splitlines()[-1],
            "- Python 3.9+, zero runtime dependencies, {} unit tests; MIT licensed.".format(
                EXPECTED_UNIT_TESTS
            ),
        )

    def test_ci_workflow_shape(self):
        text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for phrase in (
            'python-version: ["3.9", "3.11", "3.13", "3.14"]',
            "actions/checkout@v7",
            "actions/setup-python@v7",
            "python -m pip install -e .",
            "python -m unittest discover -s tests -t . -v",
            "logframes --version",
            "logframes frames examples/access.log examples/app.jsonl examples/journal.jsonl",
            "logframes --json frames examples/access.log examples/app.jsonl examples/journal.jsonl",
            "logframes check examples/clean.jsonl",
            "logframes --json check examples/clean.jsonl",
            "logframes stats examples/clean.jsonl",
            "logframes --json stats examples/access.log examples/app.jsonl examples/journal.jsonl",
            "logframes frames examples/broken.log",
            "logframes check examples/access.log examples/app.jsonl examples/journal.jsonl",
            "logframes --json check examples/access.log examples/app.jsonl examples/journal.jsonl",
            "logframes frames examples/missing.log",
            "logframes frames --window 0 examples/clean.jsonl",
            "logframes frames --since not-a-time examples/clean.jsonl",
            "test $? -eq 1",
            "test $? -eq 2",
            'python-version: "3.12"',
            "python tools/make_demo.py --check",
            "python scripts/check_readme.py",
            "ruff==0.17.7",
            "ruff check .",
            "ruff format --check .",
        ):
            self.assertIn(phrase, text, phrase)
        self.assertNotIn("pip install pytest", text)

    def test_publish_script_metadata(self):
        path = ROOT / "publish.sh"
        text = path.read_text(encoding="utf-8")
        for phrase in (
            'REPO="davidpluharik-wq/logframes"',
            "v0.1.0",
            "Groups journald, nginx and JSON logs into deterministic incident frames by windowed error counts; offline, no ML.",
            '"logs","log-analysis","incident-response","journald","nginx","observability","sre","cli"',
            "8 topics",
            "repository exists",
            "already exists",
            "set -euo pipefail",
        ):
            self.assertIn(phrase, text, phrase)
        self.assertNotIn("git push --force", text)
        self.assertEqual(text.count('"names":'), 1)
        self.assertTrue(path.stat().st_mode & 0o111)
        proc = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)


class PackagingTests(unittest.TestCase):
    def pyproject(self) -> str:
        return (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    def test_readme_is_shipped_as_project_readme(self):
        pyproject = self.pyproject()
        self.assertIn('readme = "README.md"', pyproject)
        self.assertIn('logframes = "logframes.cli:main"', pyproject)
        self.assertIn('license-files = ["LICENSE"]', pyproject)
        manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        for phrase in (
            "include LICENSE",
            "include README.md",
            "include CHANGELOG.md",
            "include logframes/py.typed",
            "include examples/access.log",
            "include examples/app.jsonl",
            "include examples/journal.jsonl",
            "include examples/clean.jsonl",
            "include examples/broken.log",
            "recursive-include tests *.py",
            "recursive-include scripts *.py",
            "recursive-include tools *.py",
        ):
            self.assertIn(phrase, manifest, phrase)
        self.assertNotIn("recursive-include examples", manifest)

    def test_pyproject_metadata(self):
        pyproject = self.pyproject()
        for phrase in (
            'name = "logframes"',
            'version = "0.1.0"',
            'requires-python = ">=3.9"',
            'license = "MIT"',
            "David Pluhařík",
            "https://github.com/davidpluharik-wq/logframes",
            "Groups journald, nginx and JSON logs into deterministic incident frames",
            "line-length = 100",
            'target-version = "py39"',
            'select = ["E", "F", "I", "B"]',
            'ignore = ["E501"]',
            'known-first-party = ["logframes"]',
            'logframes = ["py.typed"]',
            'packages = ["logframes"]',
            '"logs"',
            '"journald"',
            '"nginx"',
            '"log-analysis"',
            '"observability"',
            '"cli"',
        ):
            self.assertIn(phrase, pyproject, phrase)

    def test_no_runtime_dependencies_declared(self):
        pyproject = self.pyproject()
        self.assertNotIn("dependencies =", pyproject)
        self.assertNotIn("[project.optional-dependencies]", pyproject)

    def test_package_imports_only_stdlib(self):
        allowed = {
            "__future__",
            "argparse",
            "bisect",
            "collections",
            "dataclasses",
            "datetime",
            "json",
            "math",
            "pathlib",
            "re",
            "sys",
            "typing",
            "logframes",
        }
        for path in sorted((ROOT / "logframes").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module.split(".")[0]]
                for name in names:
                    self.assertIn(name, allowed, "{} imports {}".format(path.name, name))

    def test_package_module_list(self):
        names = sorted(path.name for path in (ROOT / "logframes").glob("*.py"))
        self.assertEqual(
            names,
            [
                "__init__.py",
                "__main__.py",
                "cli.py",
                "errors.py",
                "frames.py",
                "loader.py",
                "model.py",
                "normalize.py",
                "parsers.py",
                "render.py",
                "timeutil.py",
            ],
        )

    def test_tools_and_scripts_import_only_stdlib(self):
        allowed = {
            "__future__",
            "argparse",
            "datetime",
            "json",
            "pathlib",
            "subprocess",
            "sys",
            "typing",
        }
        for directory in ("tools", "scripts"):
            for path in sorted((ROOT / directory).glob("*.py")):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    names = []
                    if isinstance(node, ast.Import):
                        names = [alias.name.split(".")[0] for alias in node.names]
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        names = [node.module.split(".")[0]]
                    for name in names:
                        self.assertIn(name, allowed, "{} imports {}".format(path.name, name))

    def test_tests_import_only_stdlib_or_package(self):
        allowed = {
            "__future__",
            "ast",
            "contextlib",
            "datetime",
            "io",
            "json",
            "pathlib",
            "re",
            "shutil",
            "subprocess",
            "sys",
            "tempfile",
            "typing",
            "unittest",
            "logframes",
            "tests",
        }
        for path in sorted((ROOT / "tests").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module.split(".")[0]]
                for name in names:
                    self.assertIn(name, allowed, "{} imports {}".format(path.name, name))

    def test_version_is_consistent(self):
        self.assertEqual(__version__, "0.1.0")
        init = (ROOT / "logframes" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn('__version__ = "0.1.0"', init)
        self.assertTrue((ROOT / "logframes" / "py.typed").is_file())
        self.assertEqual((ROOT / "logframes" / "py.typed").read_bytes(), b"")
        self.assertEqual((ROOT / "LICENSE").read_text(encoding="utf-8"), MIT_TEXT)


if __name__ == "__main__":
    unittest.main()
