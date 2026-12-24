import contextlib
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


REPO = Path(__file__).resolve().parents[1]
GIT = shutil.which("git")


def load(path):
    spec = importlib.util.spec_from_file_location("release_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = load(REPO / "scripts" / "build_release.py")


def contents(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


class PackTests(unittest.TestCase):
    def test_bytes_are_the_same_on_every_computer(self):
        # A fixed answer, because two builds on one computer share its clock and its habits.
        # If a new Python fails here, fix pack(): people compare these values with SHA256SUMS.txt.
        data = release.pack({"b/한글.txt": "둘\n".encode("utf-8"), "a.txt": b"one\n", "B.txt": b""})
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         "7604e53a38edc15164468b5a646e9f769d38b4e36c03a91d23cdd9d10aecb7bd")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.namelist(), ["B.txt", "a.txt", "b/한글.txt"])
            for item in archive.infolist():
                self.assertEqual((item.date_time, item.compress_type, item.create_system, item.external_attr >> 16),
                                 ((1980, 1, 1, 0, 0, 0), zipfile.ZIP_STORED, 3, 0o100644))


class BuiltFiles:
    """Checks for any finished set of release files."""

    def check_sums(self, files, folder):
        self.assertEqual(len(files), 3)
        sums = files[release.SUMS]
        self.assertEqual(sums.decode("ascii").splitlines(keepends=True),
                         [f"{hashlib.sha256(files[name]).hexdigest()}  {name}\n"
                          for name in sorted(files) if name != release.SUMS])
        for name, data in files.items():
            (folder / name).write_bytes(data)
        # The real tools, where this computer has them.
        for tool in (["sha256sum", "-c"], ["shasum", "-a", "256", "-c"]):
            if os.name != "nt" and shutil.which(tool[0]):
                done = subprocess.run([*tool, release.SUMS], cwd=folder, capture_output=True, timeout=60)
                self.assertEqual(done.returncode, 0, done.stderr)

    def check_names(self, data, top):
        names = list(contents(data))
        self.assertEqual(names, sorted(set(names)))
        for name in names:
            # Safe to unpack anywhere: below one folder, and no name that Windows reads differently.
            self.assertTrue(name.startswith(top + "/"), name)
            self.assertNotRegex(name, r'[\\:*?"<>|\x00-\x1f]|//|/$|[. ](/|$)')
            self.assertFalse({".", ".."} & set(name.split("/")), name)
        self.assertEqual(len({name.lower() for name in names}), len(names))


@unittest.skipIf(GIT is None, "git is not installed")
class TemporaryRepositoryTests(BuiltFiles, unittest.TestCase):
    """A small repository of our own, so that a dirty state, tags and links can be tried out."""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name).resolve()
        cls.root = cls.base / "clone"
        cls.empty = cls.base / "empty"
        cls.empty.write_bytes(b"")
        # Variables of a surrounding git hook would lead these commands to the real repository.
        clean = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
        clean.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(cls.empty), HOME=str(cls.base),
                     GIT_AUTHOR_NAME="test", GIT_AUTHOR_EMAIL="test@example.com",
                     GIT_COMMITTER_NAME="test", GIT_COMMITTER_EMAIL="test@example.com")
        environment = patch.dict(os.environ, clean, clear=True)
        environment.start()
        cls.addClassCleanup(environment.stop)
        cls.files = {
            ".gitattributes": b"* text=auto\n",
            "LICENSE": b"license text\n",
            "docs/한글 이름.md": "문서\n".encode("utf-8"),
            "picture.png": b"\x89PNG\r\n\x1a\n\x00\r\n",
            "scripts/build_release.py": (REPO / "scripts" / "build_release.py").read_bytes().replace(b"\r\n", b"\n"),
            "skills/naver-blog/SKILL.md": b"---\nname: \"naver-blog\"\n---\n\ncommitted\n",
        }
        cls.git("init", "--quiet", str(cls.root))
        for name, data in cls.files.items():
            (cls.root / name).parent.mkdir(parents=True, exist_ok=True)
            # As on a Windows computer: CRLF in the folder, LF in the commit.
            (cls.root / name).write_bytes(data if name.endswith(".png") else data.replace(b"\n", b"\r\n"))
        cls.git("-c", "core.autocrlf=true", "add", ".")
        cls.git("update-index", "--chmod=+x", "scripts/build_release.py")
        cls.git("commit", "--quiet", "-m", "first")
        cls.git("config", "core.autocrlf", "true")
        cls.git("config", "core.filemode", "false")
        cls.commit = cls.git("rev-parse", "HEAD").strip()

    @classmethod
    def git(cls, *args):
        place = ["-C", str(cls.root)] if cls.root.exists() else []
        return subprocess.run([GIT, *place, *args], capture_output=True, check=True, timeout=120).stdout.decode("utf-8")

    def run_script(self, out, *options):
        """The command itself, from another folder and in another time zone."""
        done = subprocess.run([sys.executable, "-B", str(self.root / "scripts" / "build_release.py"), str(out), *options],
                              cwd=self.base, env=dict(os.environ, TZ="Asia/Seoul", PYTHONIOENCODING="ascii"),
                              capture_output=True, timeout=120)
        return done.returncode, done.stdout + done.stderr

    def folder(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(temp.name)

    def test_command_writes_three_files_from_the_commit(self):
        out = self.folder() / "new" / "folder"
        code, text = self.run_script(out, "--version", "v1.2.3")
        self.assertEqual(code, 0, text)
        files = {path.name: path.read_bytes() for path in out.iterdir()}
        self.assertEqual(set(files), {"naver-blog-skill.zip", "naver-blog-seo-geo-v1.2.3.zip", "SHA256SUMS.txt"})
        self.assertEqual(files, release.build(self.root, self.commit, "v1.2.3"))
        self.check_sums(files, self.folder())
        self.assertIn(files["SHA256SUMS.txt"].split()[0], text)
        # LICENSE gets an ending that Windows can open. Nothing else is added or changed.
        self.assertEqual(contents(files["naver-blog-skill.zip"]),
                         {"naver-blog/LICENSE.txt": self.files["LICENSE"],
                          "naver-blog/SKILL.md": self.files["skills/naver-blog/SKILL.md"]})
        self.assertEqual(contents(files["naver-blog-seo-geo-v1.2.3.zip"]),
                         {"naver-blog-seo-geo-v1.2.3/" + name: data for name, data in self.files.items()})

    def test_installer_knows_the_unpacked_skill_folder(self):
        # As far as Import copies the folder as it is. What Aside really stores is not known yet.
        installer = load(REPO / "install.py")
        user = self.folder().resolve() / "skills" / "user"
        user.mkdir(parents=True)
        with zipfile.ZipFile(io.BytesIO(release.build(self.root, self.commit, "v1.2.3")["naver-blog-skill.zip"])) as archive:
            archive.extractall(user)
        self.assertTrue((user / "naver-blog" / "LICENSE.txt").is_file())
        installer.sync_skills(self.root / "skills", user, check=True)

    def test_uncommitted_work_stops_only_a_build_of_head(self):
        out = self.folder() / "out"
        skill = self.root / "skills" / "naver-blog" / "SKILL.md"
        (self.root / "untracked.txt").write_bytes(b"x")
        self.addCleanup((self.root / "untracked.txt").unlink)
        self.addCleanup(skill.write_bytes, skill.read_bytes())
        self.assertEqual(release.find_commit(self.root, "HEAD"), self.commit)
        skill.write_bytes(b"not committed")
        code, text = self.run_script(out, "--version", "v1.2.3")
        self.assertEqual(code, 1)
        self.assertIn(b"SKILL.md", text)
        self.assertNotIn(b"Traceback", text)
        self.assertFalse(out.exists())
        # A named commit is complete, whatever the folder looks like now.
        code, text = self.run_script(out, "--version", "v1.2.3", "--ref", self.commit[:12])
        self.assertEqual(code, 0, text)
        files = contents((out / "naver-blog-skill.zip").read_bytes())
        self.assertEqual(files["naver-blog/SKILL.md"], self.files["skills/naver-blog/SKILL.md"])

    def test_version_comes_from_the_tag_or_the_option(self):
        def refused(wanted):
            with self.assertRaises(release.ReleaseError):
                release.pick_version(self.root, self.commit, wanted)

        refused(None)
        for wanted in ("1.2.3", "v1.2", "v1.2.3-x", "v1.2.3/..", "v1.2.3\n", ""):
            with self.subTest(wanted=wanted):
                refused(wanted)
        self.assertEqual(release.pick_version(self.root, self.commit, "v1.2.3"), "v1.2.3")
        for tag, kind in (("v1.2.3", ["-a", "-m", "with a message"]), ("vacation", []), ("v1.2.4", [])):
            self.git("tag", *kind, tag)
            self.addCleanup(self.git, "tag", "-d", tag)
            self.assertEqual(release.find_commit(self.root, tag), self.commit)
            if tag != "v1.2.4":
                self.assertEqual(release.pick_version(self.root, self.commit, None), "v1.2.3")
        refused(None)
        refused("v2.0.0")
        self.assertEqual(release.pick_version(self.root, self.commit, "v1.2.4"), "v1.2.4")

    def test_links_missing_skill_and_missing_history_are_refused(self):
        def commit_index(*change):
            # Its own index and no branch: the clone stays as it was.
            with patch.dict(os.environ, {"GIT_INDEX_FILE": str(self.base / "other-index")}):
                self.git("read-tree", self.commit)
                self.git("update-index", *change)
                return self.git("commit-tree", self.git("write-tree").strip(), "-m", "other").strip()

        blob = self.git("rev-parse", self.commit + ":LICENSE").strip()
        for change in (("--add", "--cacheinfo", f"120000,{blob},link"),
                       ("--add", "--cacheinfo", f"160000,{self.commit},module"),
                       ("--force-remove", "skills/naver-blog/SKILL.md")):
            with self.subTest(change=change), self.assertRaises(release.ReleaseError):
                release.build(self.root, commit_index(*change), "v1.2.3")
        plain = release.build(self.root, commit_index("--force-remove", "LICENSE"), "v1.2.3")
        self.assertEqual(list(contents(plain["naver-blog-skill.zip"])), ["naver-blog/SKILL.md"])
        with self.assertRaises(release.ReleaseError):
            release.find_commit(self.root, "no-such-tag")
        # A downloaded ZIP inside somebody's repository must not build that repository.
        with self.assertRaises(release.ReleaseError):
            release.find_commit(self.root / "docs", "HEAD")


@unittest.skipIf(GIT is None, "git is not installed")
@unittest.skipUnless((REPO / ".git").exists(), "no git history here, as in a downloaded ZIP")
class ThisRepositoryTests(BuiltFiles, unittest.TestCase):
    def test_current_commit_can_be_released(self):
        def git(*args):
            return subprocess.run([GIT, "-C", str(REPO), *args], capture_output=True, check=True, timeout=120).stdout

        # The full name of the commit, because other files may be in the middle of a change.
        commit = git("rev-parse", "HEAD").decode("ascii").strip()
        files = release.build(REPO, release.find_commit(REPO, commit), "v0.0.0")
        self.assertEqual(files, release.build(REPO, commit, "v0.0.0"))
        with tempfile.TemporaryDirectory() as folder:
            self.check_sums(files, Path(folder))
        paths = set(git("ls-tree", "-r", "-z", "--name-only", commit).decode("utf-8").split("\0")) - {""}
        skill = contents(files["naver-blog-skill.zip"])
        expected = {"naver-blog/SKILL.md"} | ({"naver-blog/LICENSE.txt"} if "LICENSE" in paths else set())
        self.assertEqual(set(skill), expected)
        self.assertEqual(skill["naver-blog/SKILL.md"], git("cat-file", "blob", commit + ":skills/naver-blog/SKILL.md"))
        self.assertNotIn(b"\r", skill["naver-blog/SKILL.md"])
        package = contents(files["naver-blog-seo-geo-v0.0.0.zip"])
        self.assertEqual(set(package), {"naver-blog-seo-geo-v0.0.0/" + path for path in paths})
        self.assertEqual(package["naver-blog-seo-geo-v0.0.0/skills/naver-blog/SKILL.md"], skill["naver-blog/SKILL.md"])
        self.check_names(files["naver-blog-skill.zip"], "naver-blog")
        self.check_names(files["naver-blog-seo-geo-v0.0.0.zip"], "naver-blog-seo-geo-v0.0.0")


class DownloadNameTests(unittest.TestCase):
    """docs/installation.md links to the files that build_release.py makes."""

    page = (REPO / "docs" / "installation.md").read_text(encoding="utf-8")

    def test_page_names_the_built_files(self):
        base = "https://github.com/Technoetic/naver-blog-seo-geo/releases/latest"
        self.assertEqual(set(re.findall(re.escape(base + "/download/") + r"([^)\s]+)", self.page)),
                         {release.SKILL_ZIP, release.SUMS})
        self.assertIn(f"`{release.PACKAGE}v`", self.page)
        # Names with a version would be wrong after the next release.
        self.assertEqual(set(re.findall(r"[\w.-]+\.zip\b", self.page)), {release.SKILL_ZIP})

    def test_page_checks_a_file_that_is_in_the_sums(self):
        for command in (f"Get-FileHash {release.SKILL_ZIP} -Algorithm SHA256", f"shasum -a 256 {release.SKILL_ZIP}"):
            self.assertRegex(self.page, rf"(?m)^{re.escape(command)}$")
        self.assertIn("Source code (zip)", self.page)


if __name__ == "__main__":
    unittest.main()
