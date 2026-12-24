import ast
import contextlib
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures" / "install"
NAME = "naver-blog"
LEGACY = (NAME, "naver-review", "naver-measure")


def released_skill(version, name):
    # Copies of skills/<name>/SKILL.md at each tag, named .txt so that no agent takes them for skills.
    return (FIXTURES / version / (name + '.txt')).read_bytes().replace(b'\r\n', b'\n')


def load_installer():
    spec = importlib.util.spec_from_file_location("plugin_install", REPO / "install.py")
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    return installer


class InstallerCase(unittest.TestCase):
    """A package and a profile that exist only while one test runs."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        # macOS keeps temporary files behind a link (/var), and the installer refuses links.
        self.base = Path(self.temp.name).resolve()
        self.source = self.base / "package" / "skills"
        self.user = self.base / "account" / "skills" / "user"
        self.profiles = self.base / "profiles"
        self.current = b'unified current skill\n'
        self.old = {name: released_skill('v0.1.0', name) for name in LEGACY}
        target = self.source / NAME
        target.mkdir(parents=True)
        (target / "SKILL.md").write_bytes(self.current)
        self.installer = load_installer()

    def command(self, *args):
        """Run main() here. Return the exit code, then what people read on success and on failure."""
        out, err = io.StringIO(), io.StringIO()
        with patch.object(self.installer, "SOURCE_ROOT", self.source), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = self.installer.main([str(arg) for arg in args])
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def sync(self, check=False, **kwargs):
        return self.installer.sync_skills(self.source, self.user, check=check, **kwargs)

    def seed(self, name, content):
        folder = self.user / name
        folder.mkdir(parents=True)
        file = folder / "SKILL.md"
        file.write_bytes(content)
        return file

    def link(self, place, folder):
        """A link that everybody may make: a junction on Windows, a symbolic link elsewhere."""
        place.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(folder), str(place))
        else:
            place.symlink_to(folder, target_is_directory=True)


class InstallTests(InstallerCase):
    def test_fresh_install_is_single_and_idempotent(self):
        other = self.seed("something-else", b"mine")
        self.sync()
        path = self.user / NAME / "SKILL.md"
        stamp = path.stat().st_mtime_ns
        self.sync(check=True)
        with patch.object(self.installer, "create_temp", side_effect=AssertionError("nothing to write")):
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
        # git on Windows may give the download CRLF. An installation from the ZIP is still the same skill.
        self.seed(NAME, self.current)
        (self.source / NAME / "SKILL.md").write_bytes(self.current.replace(b'\n', b'\r\n'))
        self.sync(check=True)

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
                self.assertEqual(list(self.installer.backup_root(self.user).iterdir()), [])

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
        self.link(self.user / "naver-review", external)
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
            with self.assertRaisesRegex(self.installer.InstallError, "이전 스킬의 백업") as caught:
                self.sync()
        self.assertEqual((self.user / NAME / 'SKILL.md').read_bytes(), b'edited')
        saved, = self.installer.backup_root(self.user).iterdir()
        self.assertIn(str(saved), str(caught.exception))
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

    def test_links_above_the_skills_and_to_the_backups_are_refused(self):
        def refused(call=self.sync, *args, **options):
            with self.subTest(options=options), self.assertRaisesRegex(self.installer.InstallError, "링크"):
                call(*args, **options)

        elsewhere = self.base / "elsewhere"
        file = elsewhere / "user" / NAME / "SKILL.md"
        file.parent.mkdir(parents=True)
        file.write_bytes(self.old[NAME])
        self.link(self.user.parent, elsewhere)
        for options in ({}, {"check": True}, {"uninstall": True}):
            refused(**options)
        self.link(self.profiles, elsewhere)
        refused(self.installer.account_skills, self.profiles, None)
        (elsewhere / "0").mkdir()
        refused(self.installer.account_skills, self.profiles, None)

        self.user = self.base / "second" / "skills" / "user"
        old = self.seed(NAME, self.old[NAME])
        drive = self.base / "drive"
        drive.mkdir()
        self.link(self.installer.backup_root(self.user), drive)
        drive.rmdir()  # Not connected at first.
        for connect in (None, drive.mkdir):
            if connect:
                connect()
            refused()
            refused(uninstall=True)
        self.assertEqual(old.read_bytes(), self.old[NAME])
        self.assertEqual(list(drive.iterdir()), [])
        old.unlink()
        old.parent.rmdir()
        refused(restore="0123456789ab")
        (elsewhere / "user").rename(drive / "0123456789ab")
        refused(restore="0123456789ab")
        self.assertTrue((drive / "0123456789ab" / NAME / "SKILL.md").is_file())
        self.assertEqual(list(self.user.iterdir()), [])

    def test_symbolic_link_in_place_of_the_file_is_refused(self):
        # Windows lets few people make such a link, so the answer of the system is imitated.
        file = self.seed(NAME, self.old[NAME])
        real_lstat = Path.lstat

        def lstat(path):
            return types.SimpleNamespace(st_mode=stat.S_IFLNK) if path == file else real_lstat(path)

        with patch.object(Path, "lstat", lstat):
            for options in ({}, {"check": True}, {"uninstall": True}):
                with self.assertRaisesRegex(self.installer.InstallError, "링크"):
                    self.sync(**options)
        self.assertEqual(file.read_bytes(), self.old[NAME])

    def test_folder_that_appears_meanwhile_is_not_filled(self):
        # Aside or its sync may make the same folder between our look and our write.
        real_create = self.installer.create_temp
        for number, content in enumerate((None, b"someone else", self.current)):
            def create_temp(folder):
                (folder / NAME).mkdir()
                if content is not None:
                    (folder / NAME / "SKILL.md").write_bytes(content)
                return real_create(folder)

            with self.subTest(content=content), patch.object(self.installer, "create_temp", create_temp):
                self.user = self.base / str(number) / "user"
                self.assertEqual(self.command("--skills-dir", self.user)[0], 0 if content == self.current else 1)
                self.assertEqual({entry.name: entry.read_bytes() for entry in (self.user / NAME).iterdir()},
                                 {} if content is None else {"SKILL.md": content})
                self.assertEqual([entry.name for entry in self.user.iterdir()], [NAME])

    def test_skill_that_cannot_be_put_back_is_named(self):
        for name, content in self.old.items():
            self.seed(name, content)
        real_rename = Path.rename

        def rename(source, target):
            if source == self.user / "naver-measure":
                (self.user / NAME).mkdir()  # Another program was faster than the rollback.
                raise PermissionError(13, "in use")
            if target.is_dir() and not any(target.iterdir()):
                target.rmdir()  # Everywhere but on Windows an empty folder is replaced without a question.
            return real_rename(source, target)

        with patch.object(Path, "rename", rename):
            code, _, message = self.command("--skills-dir", self.user)
        saved, = self.installer.backup_root(self.user).iterdir()
        self.assertEqual(code, 1)
        self.assertIn(f"위치: {saved / NAME}\n", message)
        self.assertIn(f"{self.user} 안으로", message)
        self.assertEqual((saved / NAME / "SKILL.md").read_bytes(), self.old[NAME])
        self.assertEqual(list((self.user / NAME).iterdir()), [])
        for name in ("naver-review", "naver-measure"):
            self.assertEqual((self.user / name / "SKILL.md").read_bytes(), self.old[name])

    def test_hard_linked_skill_is_somebody_elses(self):
        elsewhere = self.base / "notes.md"
        elsewhere.write_bytes(self.old[NAME])
        file = self.seed(NAME, b"")
        file.unlink()
        os.link(elsewhere, file)
        for options in ({}, {"uninstall": True}, {"check": True}):
            with self.subTest(options=options), self.assertRaises(self.installer.InstallError):
                self.sync(**options)
        self.assertEqual(file.read_bytes(), self.old[NAME])

    def test_files_of_the_download_or_the_system_do_not_block_an_update(self):
        # Import may bring LICENSE.txt along; Finder and Explorer add the other three.
        beside = ("LICENSE.txt", ".DS_Store", "desktop.ini", "Thumbs.db")
        old = self.seed(NAME, released_skill("v0.3.0", NAME))
        for name in beside:
            (old.parent / name).write_bytes(b"beside " + name.encode())
        backup = self.sync()
        self.assertEqual([entry.name for entry in (self.user / NAME).iterdir()], ["SKILL.md"])
        for name in beside:
            self.assertEqual((backup / NAME / name).read_bytes(), b"beside " + name.encode())
            (self.user / NAME / name).write_bytes(b"again")
        self.sync(check=True)
        self.sync(uninstall=True)
        # Looking into the backup with Finder must not make it useless.
        (backup / ".DS_Store").write_bytes(b"seen")
        with contextlib.redirect_stderr(io.StringIO()) as note:
            self.sync(restore=backup.name)
        self.assertEqual(old.read_bytes(), released_skill("v0.3.0", NAME))
        self.assertEqual((backup / ".DS_Store").read_bytes(), b"seen")
        self.assertIn(str(backup), note.getvalue())

    def test_restore_accepts_only_an_untouched_backup_of_this_profile(self):
        self.sync()
        backup = self.sync(uninstall=True)
        root = self.installer.backup_root(self.user)
        # Both lead to an existing folder, so only the shape of the ID can stop them.
        for identifier in (f"../{root.name}/{backup.name}", backup.name + "/."):
            with self.subTest(identifier=identifier), self.assertRaises(self.installer.InstallError):
                self.sync(restore=identifier)
        (root / "00000000000a").mkdir()
        stranger = backup / "something-else"
        stranger.mkdir()
        for identifier, reason in (("00000000000a", "비어"), (backup.name, "섞여 있습니다: something-else\n")):
            with self.subTest(identifier=identifier), self.assertRaisesRegex(self.installer.InstallError, reason):
                self.sync(restore=identifier)
        self.assertFalse((self.user / NAME).exists())
        stranger.rmdir()
        self.user.rmdir()
        self.sync(restore=backup.name)
        self.sync(check=True)

    def test_damaged_package_changes_nothing(self):
        old = self.seed(NAME, self.old[NAME])
        source = self.source / NAME / "SKILL.md"
        for damage in (lambda: source.write_bytes(b" \r\n"), source.unlink):
            damage()
            for options in ({}, {"uninstall": True}):
                with self.assertRaises(self.installer.InstallError) as caught:
                    self.sync(**options)
                self.assertIn(str(source), str(caught.exception))
            self.assertEqual(old.read_bytes(), self.old[NAME])
        self.assertFalse(self.installer.backup_root(self.user).exists())


class RefusedFolderTests(InstallerCase):
    """skills/user exists, but nothing can be created in it."""

    @contextlib.contextmanager
    def refusing(self):
        real_open, real_mkdir, real_rename = os.open, Path.mkdir, Path.rename
        self.attempts = 0

        def refuse(path):
            if Path(path).parent == self.user:
                self.attempts += 1
                if self.attempts > 20:
                    # On Windows tempfile would go on for hours. End the test instead.
                    raise AssertionError("the refusal was not taken for an answer")
                raise PermissionError(13, "Permission denied", str(path))

        def open_file(path, *args, **kwargs):
            refuse(path)
            return real_open(path, *args, **kwargs)

        def mkdir(path, *args, **kwargs):
            if not path.is_dir():
                refuse(path)
            return real_mkdir(path, *args, **kwargs)

        def rename(path, target):
            refuse(target)
            return real_rename(path, target)

        with patch.object(os, "open", open_file), patch.object(Path, "mkdir", mkdir), \
                patch.object(Path, "rename", rename):
            yield

    def test_first_refusal_ends_a_new_installation(self):
        self.user.mkdir(parents=True)
        with self.refusing():
            code, _, message = self.command("--skills-dir", self.user)
        self.assertEqual((code, self.attempts), (1, 1))
        self.assertIn("권한", message)
        self.assertIn(f"위치: {self.user}\n", message)
        self.assertEqual(list(self.user.iterdir()), [])

    def test_skill_in_use_is_not_moved_when_it_could_not_come_back(self):
        old = self.seed(NAME, self.old[NAME])
        for option in ((), ("--uninstall",)):
            with self.subTest(option=option), self.refusing():
                self.assertEqual(self.command("--skills-dir", self.user, *option)[0], 1)
            self.assertEqual(old.read_bytes(), self.old[NAME])
        self.assertFalse(self.installer.backup_root(self.user).exists())

    def test_write_protection_of_this_system(self):
        old = self.seed(NAME, self.old[NAME])
        if os.name == "nt":
            everyone = "*S-1-1-0"  # The name of this group depends on the language of Windows.
            subprocess.run(["icacls", str(self.user), "/deny", everyone + ":(AD,WD)"],
                           capture_output=True, check=True, timeout=60)
            self.addCleanup(subprocess.run, ["icacls", str(self.user), "/remove:d", everyone],
                            capture_output=True, check=True, timeout=60)
        else:
            self.user.chmod(0o500)
            self.addCleanup(self.user.chmod, 0o700)
        try:
            (self.user / "probe").mkdir()
        except PermissionError:
            pass
        else:
            self.skipTest("this account may write everywhere")
        # A separate process with a limit: this is the case that never ended.
        done = subprocess.run([sys.executable, "-B", str(REPO / "install.py"), "--skills-dir", str(self.user)],
                              capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 1)
        self.assertNotIn(b"Traceback", done.stderr)
        self.assertEqual(old.read_bytes(), self.old[NAME])

    def test_only_a_used_name_is_tried_again(self):
        self.user.mkdir(parents=True)
        used = self.user / ".naver-used"
        used.write_bytes(b"mine")
        with patch.object(self.installer.secrets, "token_hex", return_value="used") as token:
            with self.assertRaises(self.installer.InstallError):
                self.sync()
            self.assertLess(token.call_count, 20)
        self.assertEqual([entry.name for entry in self.user.iterdir()], [used.name])
        with patch.object(self.installer.secrets, "token_hex", side_effect=["used", "free"]):
            self.sync()
        self.sync(check=True)
        self.assertEqual(used.read_bytes(), b"mine")


class ReleaseHistoryTests(InstallerCase):
    """People can only update when install.py knows the SKILL.md they have."""

    def fingerprint(self, content):
        return hashlib.sha256(content.replace(b"\r\n", b"\n")).hexdigest()

    def test_fixtures_and_table_name_the_same_files(self):
        fixtures = {folder.name: {file.stem: self.fingerprint(file.read_bytes()) for file in folder.glob("*.txt")}
                    for folder in FIXTURES.glob("v*")}
        self.assertEqual(fixtures, self.installer.RELEASED)

    def test_every_release_updates_with_a_backup(self):
        for folder in sorted(FIXTURES.glob("v*")):
            for newline in (b"\n", b"\r\n"):
                with self.subTest(version=folder.name, newline=newline):
                    self.user = self.base / folder.name / str(len(newline)) / "skills" / "user"
                    files = {file.stem: released_skill(folder.name, file.stem).replace(b"\n", newline)
                             for file in folder.glob("*.txt")}
                    for name, content in files.items():
                        self.seed(name, content)
                    with self.assertRaisesRegex(self.installer.InstallError, "이전 버전 " + folder.name):
                        self.sync(check=True)
                    backup = self.sync()
                    self.sync(check=True)
                    self.assertEqual([entry.name for entry in self.user.iterdir()], [NAME])
                    self.assertEqual((self.user / NAME / "SKILL.md").read_bytes(), self.current)
                    self.assertEqual({entry.name: (entry / "SKILL.md").read_bytes() for entry in backup.iterdir()},
                                     files)

    def test_no_released_tag_was_forgotten(self):
        def stop(reason):
            # CI sets REQUIRE_RELEASE_TAGS, so that a clone without tags cannot pass unnoticed.
            (self.fail if os.environ.get("REQUIRE_RELEASE_TAGS") else self.skipTest)(reason)

        def git(*args):
            return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, check=True, timeout=120).stdout

        if shutil.which("git") is None:
            stop("git is not installed")
        if not (REPO / ".git").exists():
            stop("no git history here, as in a downloaded ZIP")
        tags = git("tag", "--list", "v*").decode("utf-8").split()
        if not tags:
            stop("this clone has no v* tags; run git fetch --tags, or use fetch-depth: 0 in CI")
        known = {(name, digest) for skills in self.installer.RELEASED.values() for name, digest in skills.items()}
        known.add((NAME, self.fingerprint((REPO / "skills" / NAME / "SKILL.md").read_bytes())))
        forgotten = []
        for tag in tags:
            with tarfile.open(fileobj=io.BytesIO(git("archive", "--format=tar", tag, "skills"))) as archive:
                skills = {Path(item.name).parent.name: self.fingerprint(archive.extractfile(item).read())
                          for item in archive if item.name.endswith("/SKILL.md")}
            self.assertIn(NAME, skills, tag)
            forgotten += [(tag, *skill) for skill in skills.items() if skill not in known]
        self.assertEqual(forgotten, [], "add these to RELEASED in install.py and to tests/fixtures/install")


class MessageTests(InstallerCase):
    """The readers are bloggers: what happened, where, and what to do next."""

    def test_plain_command_finds_the_profile(self):
        home = self.base / "home"
        profile = home / ".aside" / "u"
        # Both variables: Path.home() reads one on Windows and the other elsewhere.
        with patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}):
            code, _, message = self.command()
            self.assertEqual(code, 1)
            self.assertIn("로그인", message)
            (profile / "0").mkdir(parents=True)
            code, message, _ = self.command()
            self.assertEqual(code, 0)
            place = profile / "0" / "skills" / "user" / NAME
            self.assertEqual((place / "SKILL.md").read_bytes(), self.current)
            self.assertIn(f"위치: {place}\n", message)
            (profile / "1").mkdir()
            code, _, message = self.command("--check")
            self.assertEqual(code, 1)
            self.assertIn("u0, u1", message)
            self.assertIn("--account u0", message)
            self.assertEqual(self.command("--check", "--account", "u0")[0], 0)
            self.assertEqual(self.command("--check", "--account", "u1")[0], 1)
            for number in ("10", "2"):
                (profile / number).mkdir()
            self.assertIn("u0, u1, u2, u10", self.command("--account", "u5")[2])
        # The page gives this place to people without the installer.
        path = "/.aside/u/0/skills/user/" + NAME
        self.assertTrue(place.as_posix().endswith(path))
        self.assertIn(f"`~{path}`", InstallationPageTests.page)
        self.assertIn("`%USERPROFILE%" + path.replace("/", "\\") + "`", InstallationPageTests.page)

    def test_printed_commands_undo_an_update(self):
        home = self.base / "home"
        (home / ".aside" / "u" / "0").mkdir(parents=True)
        (home / ".aside" / "u" / "1").mkdir()
        start = re.escape("  " + self.installer.COMMAND)
        for target in (("--skills-dir", self.base / "with space" / "user"), ("--account", "u1")):
            with self.subTest(target=target), \
                    patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}):
                self.user = target[1] if target[0] == "--skills-dir" else home / ".aside" / "u" / "1" / "skills" / "user"
                file = self.seed(NAME, self.old[NAME])
                code, message, _ = self.command(*target)
                self.assertEqual((code, file.read_bytes()), (0, self.current))
                undo = re.findall(rf"^{start} (.+)$", message, re.M)
                self.assertEqual(len(undo), 2)
                for line in undo:
                    code, message, _ = self.command(*shlex.split(line))
                    self.assertEqual(code, 0)
                self.assertEqual(file.read_bytes(), self.old[NAME])
                self.assertIn(str(self.user), message)

    def test_shown_commands_start_python_here(self):
        # docs/installation.md sends people without py to python. The way back has to work for them too.
        for system, launcher, name in (("nt", "C:/Windows/py.exe", "py -3"), ("nt", None, "python"),
                                       ("posix", None, "python3"), ("posix", "/usr/bin/py", "python3")):
            with self.subTest(system=system, launcher=launcher), patch.object(self.installer.os, "name", system), \
                    patch.object(self.installer.shutil, "which", return_value=launcher):
                self.assertEqual(self.installer.python_name(), name)
        self.assertEqual(self.installer.COMMAND, self.installer.python_name() + " install.py")

    def test_typed_folder_is_shown_in_full(self):
        # The lines that undo an update must work from any folder.
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.base)
        self.seed(NAME, self.old[NAME])
        code, message, _ = self.command("--skills-dir", os.path.relpath(self.user))
        self.assertEqual(code, 0)
        self.assertIn(f"위치: {self.user / NAME}\n", message)
        self.assertEqual(message.count(f'--skills-dir "{self.user}"'), 2)

    def test_a_folder_that_was_not_there_is_mentioned(self):
        # A mistyped folder would otherwise look like a finished installation.
        hint = "적어 주신 폴더가 없어 새로 만들었습니다"
        code, message, _ = self.command("--skills-dir", self.user)
        self.assertEqual(code, 0)
        self.assertIn(hint, message.splitlines()[2])
        self.assertNotIn(hint, self.command("--skills-dir", self.user)[1])
        for option in ("--check", "--uninstall"):
            self.assertNotIn(hint, self.command("--skills-dir", self.user, option)[1])

    def test_an_empty_folder_name_is_not_the_current_folder(self):
        here = self.base / "here"
        here.mkdir()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(here)
        for empty in ("", " ", "\t"):
            with self.subTest(empty=empty):
                code, _, message = self.command("--skills-dir", empty)
                self.assertNotEqual(code, 0)
                self.assertIn("폴더 이름이 비어 있습니다", message)
        self.assertEqual(list(here.iterdir()), [])

    def test_places_that_cannot_hold_skills_are_refused(self):
        file = self.base / "file"
        file.write_bytes(b"mine")
        for place in (self.source, file):
            for options in ((), ("--uninstall",)):
                with self.subTest(place=place, options=options):
                    code, _, message = self.command("--skills-dir", place, *options)
                    self.assertEqual(code, 1)
                    self.assertIn("Aside의 skills/user 폴더를 적어 주세요", message)
        self.assertEqual((self.source / NAME / "SKILL.md").read_bytes(), self.current)

    def test_conflict_explains_reasons_place_and_next_step(self):
        file = self.seed(NAME, self.current + b"my own line")
        for option, heading in (("--check", "설치 상태 확인을 통과하지 못했습니다."), ("--uninstall", "제거하지 못했습니다."),
                                (None, "설치하지 못했습니다.")):
            code, _, message = self.command("--skills-dir", self.user, *([option] if option else []))
            self.assertEqual((code, message.splitlines()[0]), (1, heading))
            for part in ("직접 고쳤거나", "다른 곳에서 받은", "가져오기", "새로운 버전", f"위치: {file.parent}\n", "다음: ", "옮"):
                self.assertIn(part, message)
            # Moving the folder away is the whole removal. After it the same command has nothing left to do.
            self.assertEqual("같은 명령을 다시 실행해 주세요" in message, option is None)
            self.assertEqual("옮기면 제거됩니다" in message, option == "--uninstall")
            self.assertEqual("직접 고친 것이면 그대로 쓰셔도 됩니다" in message, option == "--check")
        file.write_bytes(self.current)
        (file.parent / "내 메모.txt").write_bytes(b"mine")
        (file.parent / ".DS_Store").write_bytes(b"system")
        message = self.command("--skills-dir", self.user)[2]
        self.assertIn("SKILL.md 말고 들어 있는 것: 내 메모.txt\n", message)
        for entry in list(file.parent.iterdir()):
            entry.unlink()
        # This is what a killed installation leaves. Nobody edited anything.
        for option in ((), ("--check",), ("--uninstall",)):
            message = self.command("--skills-dir", self.user, *option)[2]
            self.assertIn("SKILL.md가 없어", message)
            self.assertNotIn("고쳤거나", message)
            self.assertNotIn("그대로 쓰셔도", message)

    def test_a_removal_by_hand_names_what_is_left(self):
        # v0.1.0 had three skills. An edited one stops the removal of the others.
        for name in LEGACY[1:]:
            self.seed(name, self.old[name])
        mine = self.seed(NAME, self.current + b"my own line")
        message = self.command("--skills-dir", self.user, "--uninstall")[2]
        self.assertIn("옮기면 제거됩니다", message)
        self.assertIn(f"같은 명령을 다시 실행하면 남은 스킬도 제거합니다: {', '.join(LEGACY[1:])}", message)
        mine.parent.rename(self.base / "kept")
        self.assertEqual(self.command("--skills-dir", self.user, "--uninstall")[0], 0)
        self.assertEqual([entry.name for entry in self.user.iterdir()], [])

    def test_every_action_says_how_it_ended(self):
        def ends(options, code, *parts):
            result = self.command("--skills-dir", self.user, *options)
            self.assertEqual(result[0], code, result)
            text = result[2 if code else 1]
            self.assertEqual(result[1 if code else 2], "")
            for part in parts:
                self.assertIn(part, text)
            return text

        ends(["--check"], 1, "설치되지 않음", str(self.user), "--check를 빼고")
        ends(["--uninstall"], 0, "바꾼 것은 없습니다")
        self.assertNotIn("백업", ends([], 0, "설치를 마쳤습니다", "/naver-blog", "Tab"))
        ends(["--check"], 0, "확인했습니다")
        identifier = ends(["--uninstall"], 0, "제거했습니다", "백업 위치").split("--restore ")[1].strip()
        ends(["--restore", "0" * 12], 1, "복구하지 못했습니다", "백업이 없습니다", str(self.installer.backup_root(self.user)))
        ends(["--restore", "0"], 1, "12자리")
        ends([], 0, "설치를 마쳤습니다")
        ends(["--restore", identifier], 1, "--uninstall")
        ends(["--uninstall"], 0)
        ends(["--restore", identifier], 0, "복구했습니다", str(self.user))

    def test_wrong_options_are_answered_in_korean(self):
        for options in (["--chek"], ["--restore"], ["--check", "--uninstall"], ["--account", "u0", "--skills-dir", "x"]):
            with self.subTest(options=options):
                code, _, message = self.command(*options)
                self.assertEqual(code, 2)
                self.assertIn("아무것도 하지 않았습니다", message)
                self.assertIn("--help", message)
        code, text, _ = self.command("--help")
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("사용법: "))
        self.assertNotRegex(text, "usage|options|optional|show this")

    def test_console_without_korean_does_not_stop_the_work(self):
        def run(*options):
            raw = io.BytesIO()
            console = io.TextIOWrapper(raw, encoding="ascii", write_through=True)
            with patch.object(self.installer, "SOURCE_ROOT", self.source), \
                    contextlib.redirect_stdout(console), contextlib.redirect_stderr(console):
                try:
                    code = self.installer.main(["--skills-dir", str(self.user), *options])
                except SystemExit as stop:
                    code = stop.code
            self.assertIn(rb"\u", raw.getvalue())
            return code

        self.assertEqual([run(), run("--check"), run("--help"), run("--wrong")], [0, 0, 0, 2])
        (self.user / NAME / "SKILL.md").write_bytes(b"mine")
        self.assertEqual(run(), 1)

    def test_no_text_in_the_program_is_left_in_english(self):
        tree = ast.parse((REPO / "install.py").read_text(encoding="utf-8"))
        notes = {id(node.body[0].value) for node in ast.walk(tree)
                 if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and isinstance(node.body[0], ast.Expr)}
        texts = [node.value for node in ast.walk(tree)
                 if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in notes]
        korean = [text for text in texts if re.search("[가-힣]", text)]
        self.assertGreater(len(korean), 50)
        self.assertEqual([text for text in texts if re.search("[A-Za-z]{2,} [A-Za-z]{2,}", text)], [])
        for text in korean:
            text.encode("cp949")  # The code page of Korean Windows, used when output goes to a file.


class InstallationPageTests(InstallerCase):
    """docs/installation.md promises only what install.py does."""

    page = (REPO / "docs" / "installation.md").read_text(encoding="utf-8")

    def test_shown_commands_are_accepted(self):
        commands = {name: re.findall(rf"^{name} install\.py(.*)$", self.page, re.M) for name in ("py -3", "python3")}
        self.assertEqual(commands["py -3"], commands["python3"])
        parser = self.installer.build_parser()
        for line in commands["py -3"]:
            with self.subTest(line=line):
                options = parser.parse_args(shlex.split(line))
                if options.restore is not None:
                    self.assertRegex(options.restore, r"\A[0-9a-f]{12}\Z")
        option = r"--[a-z][a-z-]*"
        self.assertEqual(set(re.findall(option, self.page)), set(re.findall(option, parser.format_help())) - {"--help"})

    def test_quoted_messages_versions_and_folders_are_real(self):
        source = (REPO / "install.py").read_text(encoding="utf-8")
        rows = self.page.split("| 화면에 나온 말 |")[1].split("\n\n")[0].splitlines()[2:]
        self.assertGreaterEqual(len(rows), 4)
        for row in rows:
            self.assertIn(row.split("|")[1].strip(), source)
        versions = list(self.installer.RELEASED)  # Oldest first; sorting would put v0.10.0 before v0.2.0.
        self.assertIn(f"{versions[0]}부터 {versions[-1]}까지", self.page)
        for name in self.installer.NAMES:
            self.assertIn(f"`{name}`", self.page)
        self.assertIn(f"`{self.installer.backup_root(self.user).name}`", self.page)

    def test_text_to_paste_is_where_the_page_says(self):
        text = (REPO / "skills" / NAME / "SKILL.md").read_text(encoding="utf-8")
        start, head, body = text.split("---\n", 2)
        self.assertEqual(start, "")
        self.assertRegex(head, rf'(?m)^name: "?{NAME}"?$')
        self.assertRegex(head, r'(?m)^description: ".+"$')
        self.assertTrue(body.strip())
        for part in (f"`{NAME}`", "파일 위쪽 `description:` 뒤에 있는 큰따옴표 안의 문장", "두 번째 `---` 줄 아래의 내용 전부"):
            self.assertIn(f"| {part} |", self.page)

    def test_unverified_steps_are_marked_and_sources_linked(self):
        for text in ("https://docs.aside.com/help/connectors-and-skills", "https://docs.aside.com/help/devices", "바뀌는지는 확인하지 못했습니다"):
            self.assertIn(text, self.page)
        # The two screens, and calling the installed skill, are named one by one until somebody has tried them.
        self.assertIn("**가져오기(1번)와 붙여 넣기(2번) 화면을 직접 눌러 보는 시험, 설치한 새 스킬을 Aside에서 `/naver-blog`로 불러 보는 시험은 아직 하지 못했습니다.**", self.page)
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        self.assertIn("**가져오기 단추를 직접 눌러 보는 시험과, 설치한 새 스킬을 Aside에서 `/naver-blog`로 불러 보는 시험은 아직 하지 못했습니다.**", readme)

    def test_menu_names_stand_in_both_languages(self):
        # Aside follows the language of the computer. Somebody with a Korean screen never sees "Import".
        for korean, english in (("설정", "Settings"), ("기능 > 스킬", "Capabilities > Skills"), ("가져오기", "Import"),
                                ("설정 > 기능 > 스킬", "Settings > Capabilities > Skills"), ("만들기", "Create"),
                                ("스킬 옵션 더보기", "More skill actions"), ("새 스킬 만들기", "Create new skill"),
                                ("활성화", "Activation"), ("설정 > 기기 > 동기화", "Settings > Devices > Sync"),
                                ("스킬 및 지침", "Skills and instructions")):
            self.assertIn(f"**{korean}**({english})", self.page)
        for name in ("이름(Name)", "설명(Description)", "지침(Instructions)"):
            self.assertIn(f"\n| {name} | ", self.page)
        # No English name may stand alone.
        for english in ("Import", "Settings", "Capabilities", "Create", "Sync", "Devices"):
            for line in self.page.splitlines():
                bare = re.sub(r"\([^)]*\)|<a name=.*", "", line)
                self.assertNotIn(english, bare)


if __name__ == "__main__":
    unittest.main()
