import contextlib
import hashlib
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
NAME = "naver-blog"
LEGACY = (NAME, "naver-review", "naver-measure")


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / "package" / "skills"
        self.user = self.base / "account" / "skills" / "user"
        self.profiles = self.base / "profiles"
        self.current = b'unified current skill\n'
        self.old = {name: (name + '\nversion one\n').encode() for name in LEGACY}
        target = self.source / NAME
        target.mkdir(parents=True)
        (target / "SKILL.md").write_bytes(self.current)
        spec = importlib.util.spec_from_file_location("plugin_install", REPO / "install.py")
        self.installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.installer)
        hashes = {name: hashlib.sha256(content).hexdigest() for name, content in self.old.items()}
        override = patch.object(self.installer, "V010_HASHES", hashes)
        override.start()
        self.addCleanup(override.stop)

    def sync(self, check=False):
        self.installer.sync_skills(self.source, self.user, check=check)

    def seed(self, name, content):
        folder = self.user / name
        folder.mkdir(parents=True)
        file = folder / "SKILL.md"
        file.write_bytes(content)
        return file

    def test_fresh_install_is_single_and_idempotent(self):
        other = self.seed("something-else", b"mine")
        self.sync()
        path = self.user / NAME / "SKILL.md"
        stamp = path.stat().st_mtime_ns
        self.sync(check=True)
        self.sync()
        self.assertEqual(path.stat().st_mtime_ns, stamp)
        self.assertEqual(path.read_bytes(), self.current)
        self.assertEqual(other.read_bytes(), b"mine")
        self.assertEqual({p.name for p in self.user.iterdir()}, {NAME, "something-else"})

    def test_old_installation_is_consolidated_including_windows_line_endings(self):
        for name in LEGACY:
            self.seed(name, self.old[name].replace(b"\n", b"\r\n"))
        with self.assertRaises(self.installer.InstallError):
            self.sync(check=True)
        self.assertEqual({p.name for p in self.user.iterdir()}, set(LEGACY))
        self.sync()
        self.sync(check=True)
        self.assertEqual(list(self.user.iterdir()), [self.user / NAME])
        self.assertEqual((self.user / NAME / "SKILL.md").read_bytes(), self.current)

    def test_partial_legacy_install_can_migrate(self):
        self.seed("naver-measure", self.old["naver-measure"])
        self.sync()
        self.sync(check=True)
        self.assertEqual(list(self.user.iterdir()), [self.user / NAME])

    def test_check_never_writes(self):
        with self.assertRaises(self.installer.InstallError):
            self.sync(check=True)
        self.assertFalse(self.user.exists())
        self.sync()
        orig = self.seed("naver-review", self.old["naver-review"])
        with self.assertRaises(self.installer.InstallError):
            self.sync(check=True)
        self.assertTrue(orig.exists())

    def test_modified_legacy_or_main_is_preserved_before_other_writes(self):
        path = self.seed(NAME, self.old[NAME])
        other = self.seed("naver-review", self.old["naver-review"])
        edited = self.seed("naver-measure", b"My skill")
        with self.assertRaisesRegex(self.installer.InstallError, "naver-measure"):
            self.sync()
        self.assertEqual(edited.read_bytes(), b"My skill")
        self.assertEqual(path.read_bytes(), self.old[NAME])
        self.assertTrue(other.exists())
        path.write_bytes(b"my edited draft")
        with self.assertRaisesRegex(self.installer.InstallError, NAME):
            self.sync()
        self.assertEqual(path.read_bytes(), b"my edited draft")

    def test_legacy_folder_with_extras_or_missing_skill_is_preserved(self):
        old = self.seed("naver-review", self.old["naver-review"])
        custom = old.parent / "notes.md"
        custom.write_bytes(b"mine")
        with self.assertRaisesRegex(self.installer.InstallError, "naver-review"):
            self.sync()
        self.assertFalse((self.user / NAME).exists())
        self.assertEqual(custom.read_bytes(), b"mine")
        custom.unlink()
        old.unlink()
        with self.assertRaises(self.installer.InstallError):
            self.sync()
        self.assertTrue(old.parent.is_dir())

    def test_legacy_file_changed_during_migration_is_restored_as_custom(self):
        file = self.seed("naver-review", self.old["naver-review"])
        real_rename = Path.rename
        def change_then_rename(source, destination):
            if source == file.parent:
                file.write_bytes(b"new user edit")
            return real_rename(source, destination)
        with patch.object(Path, "rename", change_then_rename):
            with self.assertRaises(self.installer.InstallError):
                self.sync()
        self.assertEqual(file.read_bytes(), b"new user edit")

    def test_failure_replacing_old_main_can_be_retried(self):
        file = self.seed(NAME, self.old[NAME])
        with patch.object(os, "link", side_effect=OSError("simulated disk failure")):
            with self.assertRaises(OSError):
                self.sync()
        self.assertEqual(file.read_bytes(), self.old[NAME])
        self.sync()
        self.sync(check=True)

    def test_competing_new_skill_is_kept(self):
        real_link = os.link
        def concurrent_write(source, dest):
            Path(dest).write_bytes(b"someone else")
            return real_link(source, dest)
        with patch.object(os, "link", side_effect=concurrent_write):
            with self.assertRaises((OSError, self.installer.InstallError)):
                self.sync()
        self.assertEqual((self.user / NAME / "SKILL.md").read_bytes(), b"someone else")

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

    def test_linked_destination_is_refused(self):
        self.user.mkdir(parents=True)
        external = self.base / "elsewhere"
        external.mkdir()
        file = external / "SKILL.md"
        file.write_bytes(self.old["naver-review"])
        link = self.user / "naver-review"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(external), str(link))
        else:
            link.symlink_to(external, target_is_directory=True)
        with self.assertRaises(self.installer.InstallError):
            self.sync()
        self.assertEqual(file.read_bytes(), self.old["naver-review"])
        self.assertFalse((self.user / NAME).exists())

    def test_cli_boundaries(self):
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
