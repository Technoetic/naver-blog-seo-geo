import contextlib
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlparse

import check_guides as guides


def naver_links(path, begin=""):
    """The Naver addresses in the lines that begin like this."""
    lines = (guides.ROOT / path).read_text(encoding="utf8").splitlines()
    links = {link for line in lines if line.startswith(begin) for link in re.findall(r"https?://[^\s)>\"]+", line)}
    return sorted(url for url in links if urlparse(url).hostname.endswith("naver.com"))


def cli_output(report):
    return subprocess.CompletedProcess([], 0, b"opened\n" + json.dumps({"guides": report}).encode() + b"\nclosed\n")


class PublicGuidesTest(unittest.TestCase):
    def setUp(self):
        self.guides = json.loads((guides.ROOT / "docs/guides.json").read_text(encoding="utf8"))["guides"]
        self.report = {name: {"chars": g["chars"], "sha256": g["sha256"]} for name, g in self.guides.items()}

    def test_skill_baseline_and_document_name_the_same_pages(self):
        known = sorted(guide["url"] for guide in self.guides.values())
        self.assertEqual(naver_links("skills/naver-blog/SKILL.md"), known)
        self.assertEqual(naver_links("docs/guide-checks.md", "| `"), known)

    def test_change_and_unavailable_are_distinct(self):
        self.assertEqual(guides.compare(self.guides, self.report)[0], 0)
        changed = dict(self.report, citation={"sha256": "a" * 64, "chars": 400})
        self.assertEqual(guides.compare(self.guides, changed)[0], 1)
        for unavailable in (None, {}, {"chars": 200, "sha256": "invalid"}):
            code, result = guides.compare(self.guides, dict(changed, writing=unavailable))
            self.assertEqual(code, 2)
            self.assertEqual(result["citation"]["status"], "changed")
            self.assertEqual(result["writing"], {"status": "unavailable"})
        self.assertEqual(guides.compare(self.guides, {})[0], 2)

    @patch("check_guides.subprocess.run")
    def test_reader_gets_every_address_and_one_report_is_accepted(self, run):
        run.return_value = cli_output(self.report)
        self.assertEqual(guides.fetch(self.guides), self.report)
        command = run.call_args[0][0]
        self.assertEqual(command[:2], ["aside", "repl"])
        self.assertLessEqual(run.call_args[1]["timeout"], 120)
        addresses, reader = command[2].split("\n", 1)
        self.assertEqual(json.loads(addresses[len("const pages = "):-1]),
                         {name: guide["url"] for name, guide in self.guides.items()})
        self.assertEqual(reader, (guides.ROOT / "scripts/read-guides.js").read_text(encoding="utf8"))
        for output in (b"timeout", run.return_value.stdout * 2):
            run.return_value = subprocess.CompletedProcess([], 0, output)
            with self.assertRaises(ValueError):
                guides.fetch(self.guides)

    def run_tool(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = guides.main(list(args))
        return code, out.getvalue(), err.getvalue()

    @patch("check_guides.subprocess.run")
    def test_exit_codes_and_output(self, run):
        run.return_value = cli_output(self.report)
        code, out, _ = self.run_tool()
        self.assertEqual(code, 0)
        self.assertEqual(out.count("텍스트 일치"), len(self.guides))

        run.return_value = cli_output(dict(self.report, ai={"chars": 999, "sha256": "b" * 64}))
        code, out, _ = self.run_tool()
        self.assertEqual(code, 1)
        self.assertIn(self.guides["ai"]["label"] + " · 본문 변경", out)
        code, out, _ = self.run_tool("--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["results"]["ai"], {"status": "changed", "chars": 999, "sha256": "b" * 64})

        # The CLI prints its connection error and exits with a code, or it hangs.
        for error in (FileNotFoundError(), subprocess.CalledProcessError(1, "aside"),
                      subprocess.TimeoutExpired("aside", 120)):
            run.side_effect = error
            code, out, err = self.run_tool()
            self.assertEqual((code, out), (2, ""))
            self.assertIn("확인 실패", err)

    def test_a_console_without_korean_shows_escapes(self):
        for encoding in ("ascii", "cp1252"):
            raw = io.BytesIO()
            with self.subTest(encoding=encoding), contextlib.redirect_stdout(io.TextIOWrapper(raw, encoding=encoding)) as out:
                with self.assertRaises(SystemExit) as stop:
                    guides.main(["--help"])
                out.flush()
                self.assertEqual(stop.exception.code, 0)
                self.assertIn(rb"\u", raw.getvalue())

    @patch("check_guides.subprocess.run")
    def test_broken_baseline_is_not_reported_as_same(self, run):
        run.return_value = cli_output(self.report)
        no_label = {name: {k: v for k, v in g.items() if k != "label"} for name, g in self.guides.items()}
        bad_hash = dict(self.guides, ai=dict(self.guides["ai"], sha256="0"))
        with tempfile.TemporaryDirectory() as folder:
            for sub in ("docs", "scripts"):
                (Path(folder) / sub).mkdir()
            (Path(folder) / "scripts/read-guides.js").write_text("", encoding="utf8")
            for baseline in ({}, [], no_label, bad_hash):
                (Path(folder) / "docs/guides.json").write_text(
                    json.dumps({"reviewed": "2026-12-24", "guides": baseline}), encoding="utf8")
                with patch.object(guides, "ROOT", Path(folder)):
                    self.assertEqual(self.run_tool()[:2], (2, ""))
