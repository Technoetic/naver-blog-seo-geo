"""The pages and settings around the tools: one version everywhere, links that lead somewhere, and a release that is checked."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import build_release
import install

PAGES = [*sorted(ROOT.glob("*.md")), *sorted((ROOT / "docs").glob("*.md")), ROOT / "skills" / "naver-blog" / "SKILL.md"]
HERE = "https://github.com/Technoetic/naver-blog-seo-geo/"


def read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


class VersionTest(unittest.TestCase):
    versions = re.findall(r"^## (v\d+\.\d+\.\d+) \((\d{4}-\d\d-\d\d)\)$", read("CHANGELOG.md"), re.M)

    def test_every_place_names_the_newest_version(self):
        places = {"CHANGELOG.md": [self.versions[0][0]], "badge-release.svg": re.findall(build_release.VERSION, read("docs", "art", "badge-release.svg")),
                  "README.md": re.findall(f'alt="({build_release.VERSION}) 릴리스"', read("README.md"))}
        self.assertTrue(all(places.values()), places)
        self.assertEqual(len({version for found in places.values() for version in found}), 1, places)

    def test_the_change_log_holds_every_release(self):
        numbers = [tuple(map(int, version[1:].split("."))) for version, _ in self.versions]
        self.assertEqual(numbers, sorted(numbers, reverse=True))
        self.assertEqual([date for _, date in self.versions], sorted((date for _, date in self.versions), reverse=True))
        # install.py knows the released texts. The newest version is the one that is not among them yet.
        self.assertEqual([version for version, _ in self.versions[1:]], list(install.RELEASED)[::-1])
        self.assertIn(f"{next(iter(install.RELEASED))}부터 {self.versions[1][0]}까지의 스킬을 알아보고", read("docs", "installation.md"))


class LinkTest(unittest.TestCase):
    """A dead link is found by the reader who needed it."""

    def anchors(self, page):
        text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.S)
        headings = {re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-") for heading in re.findall(r"^#+ (.*)$", text, re.M)}
        return headings | set(re.findall(r'<a name="([^"]+)"', text))

    def test_every_link_inside_the_repository(self):
        count = 0
        for page in PAGES:
            text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.S)
            links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|href)="([^"]+)"', text)
            for link in links:
                link = link.replace(HERE + "blob/main/", "/")  # The skill itself is read outside of the repository.
                if re.match(r"https?:", link):
                    continue
                path, _, anchor = link.partition("#")
                target = (ROOT / path[1:] if path.startswith("/") else page.parent / path).resolve() if path else page
                with self.subTest(page=page.name, link=link):
                    self.assertTrue(target.exists())
                    if anchor:
                        self.assertIn(anchor, self.anchors(target))
                count += 1
        self.assertGreater(count, 80)

    def test_the_forms_that_the_pages_open(self):
        forms = {path.name for path in (ROOT / ".github" / "ISSUE_TEMPLATE").glob("*.yml")} - {"config.yml"}
        opened = {name for page in PAGES for name in re.findall(re.escape(HERE) + r"issues/new\?template=([\w.]+)", page.read_text(encoding="utf-8"))}
        self.assertEqual(opened, forms)
        for name in forms:
            text = read(".github", "ISSUE_TEMPLATE", name)
            self.assertNotIn("\t", text)
            self.assertRegex(text, r"(?m)^name: .+\ndescription: .+\ntitle: .+\nbody:$")
            self.assertIn("이슈는 누구나 볼 수 있습니다", text)
            self.assertRegex(text, r"개인정보를 지웠습니다\.\n +required: true")
            # GitHub picks the first option when nobody chooses, so the first one must not be an answer.
            first = re.findall(r"^  - type: dropdown\n(?:    .*\n)*?      options:\n        - (.+)$", text, re.M)
            self.assertEqual(first, ["골라 주세요"] * text.count("type: dropdown"))
            self.assertTrue(first)
            names = re.findall(r"^    id: (\w+)$", text, re.M)
            self.assertEqual(len(names), len(set(names)))


class WorkflowTest(unittest.TestCase):
    def test_both_workflows_use_the_same_fixed_actions(self):
        used = [sorted(set(re.findall(r"uses: (\S+)", read(".github", "workflows", name)))) for name in ("verify.yml", "release-check.yml")]
        self.assertEqual(used[0], used[1])
        for action in used[0]:
            self.assertRegex(action, r"@[0-9a-f]{40}$")

    def test_the_check_before_a_merge(self):
        """The protected branch waits for one name. It may only turn green when every computer passed."""
        text = read(".github", "workflows", "verify.yml")
        self.assertEqual(re.findall(r"^ *permissions:.*\n(?:  .+\n)*", text, re.M), ["permissions:\n  contents: read\n"])
        gate = text.partition("\n  all-passed:\n")[2]
        for line in ("    if: always()", "    needs: verify", "          RESULT: ${{ needs.verify.result }}", '        run: test "$RESULT" = success'):
            self.assertIn(line + "\n", gate)
        self.assertNotIn("continue-on-error", text)
        self.assertNotIn("pull_request_target", text)

    def test_the_release_check_builds_what_people_download(self):
        text = read(".github", "workflows", "release-check.yml")
        self.assertIn('python scripts/build_release.py ../built --ref "$TAG"', text)
        self.assertIn("diff -r ../built ../published", text)
        self.assertIn("types: [published]", text)
        self.assertIn(f"^{build_release.VERSION}$", text)
        self.assertRegex(text, r"(?m)^permissions:\n  contents: read$")
        self.assertNotRegex(text, r"run:.*\$\{\{")  # A tag name must not become a part of a command.


if __name__ == "__main__":
    unittest.main()
