import contextlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
NAMES = ("naver-blog", "naver-review", "naver-measure")


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / "package" / "skills"
        self.user = self.base / "account" / "skills" / "user"
        self.profiles = self.base / "profiles"
        for name in NAMES:
            directory = self.source / name
            directory.mkdir(parents=True)
            (directory / "SKILL.md").write_bytes(("테스트 " + name + "\n").encode())
        self.assertTrue((REPO / "install.py").is_file(), "install.py must implement the installation CLI")
        spec = importlib.util.spec_from_file_location("plugin_install", REPO / "install.py")
        self.installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.installer)

    def sync(self, check=False):
        self.installer.sync_skills(self.source, self.user, check=check)

    def test_install_verify_and_repeat_preserve_custom_files_and_identical_skills(self):
        unrelated = self.user / "something-else"
        unrelated.mkdir(parents=True)
        (unrelated / "note.md").write_text("mine")
        self.sync()
        path = self.user / "naver-blog" / "SKILL.md"
        old_time = path.stat().st_mtime_ns
        self.sync(check=True)
        self.sync()
        self.assertEqual(path.stat().st_mtime_ns, old_time)
        for name in NAMES:
            self.assertEqual((self.user / name / "SKILL.md").read_bytes(),
                             (self.source / name / "SKILL.md").read_bytes())
        self.assertEqual((unrelated / "note.md").read_text(), "mine")

    def test_check_is_read_only_for_missing_and_changed_files(self):
        with self.assertRaises(self.installer.InstallError):
            self.sync(check=True)
        self.assertFalse(self.user.exists())
        self.sync()
        edited = self.user / NAMES[-1] / "SKILL.md"
        edited.write_text("my version")
        with self.assertRaises(self.installer.InstallError):
            self.sync(check=True)
        self.assertEqual(edited.read_text(), "my version")

    def test_last_name_conflict_is_detected_before_any_install(self):
        custom = self.user / NAMES[-1]
        custom.mkdir(parents=True)
        (custom / "SKILL.md").write_text("custom")
        with self.assertRaises(self.installer.InstallError):
            self.sync()
        self.assertEqual(list(self.user.iterdir()), [custom])
        self.assertEqual((custom / "SKILL.md").read_text(), "custom")
        (custom / "SKILL.md").unlink()
        with self.assertRaises(self.installer.InstallError):
            self.sync()
        self.assertEqual(list(self.user.iterdir()), [custom])

    def test_link_publish_failure_can_be_retried(self):
        original_link = os.link
        def fail_second(source, destination, *args, **kwargs):
            if Path(destination).parent.name == NAMES[1]:
                raise OSError("simulated full disk")
            return original_link(source, destination, *args, **kwargs)
        with patch.object(self.installer.os, "link", side_effect=fail_second):
            with self.assertRaises(OSError):
                self.sync()
        self.assertFalse((self.user / NAMES[1]).exists())
        self.sync()
        self.sync(check=True)

    def test_competing_file_cannot_be_overwritten(self):
        original_link = os.link
        def concurrent_write(source, destination, *args, **kwargs):
            if Path(destination).parent.name == NAMES[0]:
                Path(destination).write_text("someone else")
            return original_link(source, destination, *args, **kwargs)
        with patch.object(self.installer.os, "link", side_effect=concurrent_write):
            with self.assertRaises((OSError, self.installer.InstallError)):
                self.sync()
        self.assertEqual((self.user / NAMES[0] / "SKILL.md").read_text(), "someone else")

    def test_default_profile_requires_existing_unambiguous_account(self):
        choose = self.installer.account_skills
        with self.assertRaises(self.installer.InstallError):
            choose(self.profiles, None)
        (self.profiles / "0").mkdir(parents=True)
        expected = self.profiles / "0" / "skills" / "user"
        self.assertEqual(choose(self.profiles, None), expected)
        (self.profiles / "1").mkdir()
        with self.assertRaisesRegex(self.installer.InstallError, "--account"):
            choose(self.profiles, None)
        self.assertEqual(choose(self.profiles, "u0"), expected)
        for account in ("u2", "../1", "u01", "U0", "0"):
            with self.subTest(account=account), self.assertRaises(self.installer.InstallError):
                choose(self.profiles, account)
        self.assertFalse((self.profiles / "2").exists())

    def test_linked_destination_parent_is_refused(self):
        self.user.parent.parent.mkdir(parents=True)
        external = self.base / "elsewhere"
        external.mkdir()
        if os.name == "nt":
            # CPython can make a junction without Windows Developer Mode.
            import _winapi
            _winapi.CreateJunction(str(external), str(self.user.parent))
        else:
            self.user.parent.symlink_to(external, target_is_directory=True)
        with self.assertRaises(self.installer.InstallError):
            self.sync()
        self.assertFalse((external / "user").exists())

    def test_cli_boundaries(self):
        # --skills-dir designates the user directory itself; --check never creates it.
        with patch.object(self.installer, "SOURCE_ROOT", self.source):
            args = ["--skills-dir", str(self.user)]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(self.installer.main([*args, "--check"]), 1)
                self.assertEqual(self.installer.main(args), 0)
                self.assertEqual(self.installer.main([*args, "--check"]), 0)
        result = subprocess.run([sys.executable, str(REPO / "install.py"), "--account", "u0",
                                 "--skills-dir", str(self.user)], capture_output=True)
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
