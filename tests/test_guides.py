import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import check_guides as guides


class PublicGuidesTest(unittest.TestCase):
    def setUp(self):
        self.ref = json.loads((guides.ROOT / "docs/guides.json").read_text(encoding="utf8"))["guides"]

    def test_approved_bodies_and_urls(self):
        self.assertEqual(guides.compare(self.ref, self.ref)[0], 0)
        skill = (guides.ROOT / "skills/naver-blog/SKILL.md").read_text(encoding="utf8")
        reader = (guides.ROOT / "scripts/read-guides.js").read_text(encoding="utf8")
        for url in ("https://m.blog.naver.com/naver_search/224296857688",
                    "https://help.naver.com/service/23038/contents/14624?lang=ko",
                    "https://help.naver.com/service/30056/contents/25217?lang=ko"):
            self.assertIn(url, skill)
            self.assertIn(url, reader)

    def test_change_and_unavailable_are_distinct(self):
        changed = dict(self.ref, citation={"sha256": "a" * 64, "chars": 400})
        self.assertEqual(guides.compare(self.ref, changed)[0], 1)
        for unavailable in (None, {}, {"chars": 200, "sha256": "invalid"}):
            code, result = guides.compare(self.ref, dict(changed, writing=unavailable))
            self.assertEqual(code, 2)
            self.assertEqual(result["citation"]["status"], "changed")
            self.assertEqual(result["writing"], {"status": "unavailable"})
        self.assertEqual(guides.compare(self.ref, {})[0], 2)

    @patch("check_guides.subprocess.run")
    def test_only_one_report_accepted(self, run):
        report = json.dumps({"guides": self.ref}).encode()
        run.return_value = subprocess.CompletedProcess([], 0, b"opened\n" + report + b"\nclosed\n")
        self.assertEqual(guides.fetch(), self.ref)
        for output in (b"timeout", report + b"\n" + report):
            run.return_value = subprocess.CompletedProcess([], 0, output)
            with self.assertRaises(ValueError):
                guides.fetch()
