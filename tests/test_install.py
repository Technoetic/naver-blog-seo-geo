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
NAME = "naver-blog"
LEGACY = (NAME, "naver-review", "naver-measure")


def released_skill(version, name):
    # Git blobs from 39acd8e (v0.1.0) and 25a8a3a (v0.2.0), kept out of discovery.
    data = (REPO / 'tests' / 'fixtures' / 'install' / version / (name + '.txt')).read_bytes()
    return data.replace(b'\r\n', b'\n')


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / "package" / "skills"
        self.user = self.base / "account" / "skills" / "user"
        self.profiles = self.base / "profiles"
        self.current = b'unified current skill\n'
        self.old = {name: released_skill('v0.1.0', name) for name in LEGACY}
        target = self.source / NAME
        target.mkdir(parents=True)
        (target / "SKILL.md").write_bytes(self.current)
        spec = importlib.util.spec_from_file_location("plugin_install", REPO / "install.py")
        self.installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.installer)

    def sync(self, check=False, **kwargs):
        return self.installer.sync_skills(self.source, self.user, check=check, **kwargs)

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

    def test_v020_upgrade_preserves_bytes_for_rollback(self):
        original = released_skill('v0.2.0', NAME).replace(b'\n', b'\r\n')
        path = self.seed(NAME, original)
        with self.assertRaises(self.installer.InstallError):
            self.sync(check=True)
        backup = self.sync()
        self.assertEqual(path.read_bytes(), self.current)
        self.assertEqual((backup / NAME / 'SKILL.md').read_bytes(), original)
        with self.assertRaises(self.installer.InstallError):
            self.sync(restore=backup.name)
        self.sync(uninstall=True)
        self.sync(restore=backup.name)
        self.assertEqual(path.read_bytes(), original)

    def test_current_line_endings_are_accepted_without_rewriting(self):
        for data in (self.current, self.current.replace(b'\n', b'\r\n')):
            with self.subTest(newline=data[-2:]):
                file = self.seed(NAME, data)
                self.sync(check=True)
                self.sync()
                self.assertEqual(file.read_bytes(), data)
                self.sync(uninstall=True)

    def test_uninstall_and_restore_do_not_touch_other_skills(self):
        self.assertIsNone(self.sync(uninstall=True))
        self.assertFalse(self.user.exists())
        other = self.seed('other', b'mine')
        self.sync()
        file = self.user / NAME / 'SKILL.md'
        backup = self.sync(uninstall=True)
        self.assertFalse(file.exists())
        self.assertIsNone(self.sync(uninstall=True))
        with self.assertRaises(self.installer.InstallError):
            self.sync(check=True)
        self.sync(restore=backup.name)
        self.sync(check=True)
        self.assertFalse(backup.exists())
        self.assertEqual(other.read_bytes(), b'mine')

    def test_uninstall_refuses_modified_file_and_extras_even_on_current(self):
        file = self.seed(NAME, self.current)
        aux = self.seed('naver-measure', self.old['naver-measure'])
        extra = file.parent / 'notes.txt'
        extra.write_bytes(b'mine')
        with self.assertRaises(self.installer.InstallError):
            self.sync(uninstall=True)
        self.assertEqual(extra.read_bytes(), b'mine')
        self.assertEqual(file.read_bytes(), self.current)
        extra.unlink()
        file.write_bytes(self.current + b'edited')
        with self.assertRaises(self.installer.InstallError):
            self.sync(uninstall=True)
        self.assertEqual(file.read_bytes(), self.current + b'edited')
        self.assertTrue(aux.exists())

    def test_uninstall_legacy_set_and_restore_stops_on_edited_backup(self):
        for name, content in self.old.items():
            self.seed(name, content)
        backup = self.sync(uninstall=True)
        self.assertFalse(any(self.user.iterdir()))
        edited = backup / 'naver-review' / 'SKILL.md'
        edited.write_bytes(b'custom')
        with self.assertRaises(self.installer.InstallError):
            self.sync(restore=backup.name)
        self.assertFalse(any(self.user.iterdir()))
        self.assertEqual(edited.read_bytes(), b'custom')
        edited.write_bytes(self.old['naver-review'])
        self.sync(restore=backup.name)
        for name in LEGACY:
            self.assertEqual((self.user / name / 'SKILL.md').read_bytes(), self.old[name])

    def test_transfer_rolls_back_earlier_moves_on_later_failure(self):
        for name, content in self.old.items():
            self.seed(name, content)
        real_rename = Path.rename
        def fail_last(source, dest):
            if source == self.user / 'naver-measure':
                raise PermissionError("in use")
            return real_rename(source, dest)
        for uninstall in (False, True):
            with self.subTest(uninstall=uninstall), patch.object(Path, 'rename', fail_last):
                with self.assertRaises(PermissionError):
                    self.sync(uninstall=uninstall)
                for name in LEGACY:
                    self.assertEqual((self.user / name / 'SKILL.md').read_bytes(), self.old[name])

    def test_restore_rejects_unrelated_id_or_other_profile(self):
        self.sync()
        backup = self.sync(uninstall=True)
        other = self.base / 'second' / 'skills' / 'user'
        for user, identifier in ((other, backup.name), (self.user, '../' + backup.name)):
            with self.assertRaises(self.installer.InstallError):
                self.installer.sync_skills(self.source, user, check=False, restore=identifier)
        self.assertTrue(backup.exists())
        self.assertFalse(other.exists())

    def test_command_line_lifecycle_with_real_skill_in_disposable_profile(self):
        def invoke(*args):
            return subprocess.run(
                [sys.executable, '-B', str(REPO / "install.py"), "--skills-dir", str(self.user), *args],
                capture_output=True, check=False,
            )
        self.assertEqual(invoke("--un").returncode, 2)
        self.assertEqual(invoke("--check", "--uninstall").returncode, 2)
        self.assertEqual(invoke("--check", "--restore", "000000000000").returncode, 2)
        for name, content in self.old.items():
            self.seed(name, content)
        self.assertEqual(invoke().returncode, 0)
        self.assertEqual(invoke("--check").returncode, 0)
        self.assertEqual(list(self.user.iterdir()), [self.user / NAME])
        self.assertEqual((self.user / NAME / "SKILL.md").read_bytes(),
                         (REPO / "skills" / NAME / "SKILL.md").read_bytes())
        removed = invoke("--uninstall")
        self.assertEqual(removed.returncode, 0)
        identifier = removed.stdout.split(b"--restore ")[1][:12].decode("ascii")
        self.assertEqual(invoke("--restore", identifier).returncode, 0)
        self.assertEqual(invoke("--check").returncode, 0)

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

    def test_check_after_publication_reports_intervening_edit_without_overwrite(self):
        self.seed(NAME, self.old[NAME])
        real_install = self.installer.install_new
        def edit_after_publish(directory, content):
            real_install(directory, content)
            (directory / 'SKILL.md').write_bytes(b'edited')
        with patch.object(self.installer, 'install_new', edit_after_publish):
            with self.assertRaisesRegex(self.installer.InstallError, "Preserved previous contents"):
                self.sync()
        self.assertEqual((self.user / NAME / 'SKILL.md').read_bytes(), b'edited')
        saved, = self.installer.backup_root(self.user).iterdir()
        self.assertEqual((saved / NAME / 'SKILL.md').read_bytes(), self.old[NAME])

    def test_partial_restore_rolls_back_on_collision(self):
        for name, content in self.old.items():
            self.seed(name, content)
        backup = self.sync(uninstall=True)
        real_rename = Path.rename
        def late_writer(source, dest):
            if source == backup / NAME:
                self.seed('naver-review', b'new file')
            return real_rename(source, dest)
        with patch.object(Path, 'rename', late_writer), self.assertRaises(self.installer.InstallError):
            self.sync(restore=backup.name)
        self.assertEqual((self.user / 'naver-review' / 'SKILL.md').read_bytes(), b'new file')
        for name, content in self.old.items():
            self.assertEqual((backup / name / 'SKILL.md').read_bytes(), content)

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
