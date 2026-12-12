"""Install, verify, remove or restore the Naver Blog skill in an existing Aside profile."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile


NAME = "naver-blog"
# SHA-256 of the LF source files shipped in v0.1.0, commit 39acd8e.
V010_HASHES = {
    NAME: "597926b0e094b265d577f1afef998633e7a8b7a3b1c3ca6817a039c382755577",
    "naver-review": "a9d5c512dcec0590fc2c5f8ccb5736d69aace026b6980afaa2f796ac539a87c1",
    "naver-measure": "7ba5ec132ddfd573b6bacd8c08e3740487c9d15b9d6ebad5e8b281e72c79e9af",
}
# Unified skill in v0.2.0, commit 25a8a3a (LF source).
V020_HASH = "55f885e0dbb24a981c4426a46eecd16f7f0b997f4c132bd185ad6e463368a05d"
SOURCE_ROOT = Path(__file__).resolve().parent / "skills"
ACCOUNT_NUMBER = r"(?:0|[1-9][0-9]*)"


class InstallError(Exception):
    """A profile needs attention before installation can continue."""


def reject_links(path):
    """Reject symbolic links and Windows reparse points, including junctions."""
    for part in (*reversed(path.parents), path):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise InstallError(f"Linked paths are not supported: {part}")


def account_skills(profiles, account):
    reject_links(profiles)
    if account is not None and not re.fullmatch("u" + ACCOUNT_NUMBER, account):
        raise InstallError("Use --account uN with an existing account, for example --account u0.")
    if not profiles.is_dir():
        raise InstallError("No Aside profiles found. Open Aside and sign in first.")
    existing = sorted(entry.name for entry in profiles.iterdir()
                      if re.fullmatch(ACCOUNT_NUMBER, entry.name) and entry.is_dir())
    if account is not None:
        number = account[1:]
        if number not in existing:
            raise InstallError(f"Aside account {account} does not exist.")
    elif len(existing) == 1:
        number = existing[0]
    elif existing:
        choices = ", ".join("u" + name for name in existing)
        raise InstallError(f"Multiple Aside accounts found ({choices}). Select one with --account uN.")
    else:
        raise InstallError("No Aside accounts found. Open Aside and sign in first.")
    user = profiles / number / "skills" / "user"
    reject_links(user)
    return user


def skill_version(directory, name, current):
    """Only a released skill with its original directory contents can be retired."""
    reject_links(directory)
    if not directory.exists():
        return "missing"
    file = directory / "SKILL.md"
    if directory.is_dir():
        reject_links(file)
        if (file.is_file() and file.stat().st_nlink == 1
                and file.stat().st_size <= max(len(current) * 2, 65536)
                and list(directory.iterdir()) == [file]):
            content = file.read_bytes().replace(b"\r\n", b"\n")
            if name == NAME and content == current.replace(b"\r\n", b"\n"):
                return "current"
            digest = hashlib.sha256(content).hexdigest()
            if digest == V010_HASHES[name] or (name == NAME and digest == V020_HASH):
                return "legacy"
    raise InstallError(f"Name conflict at {directory}. Back up or rename your custom skill first.")


def install_new(directory, content):
    # Publish the complete file exclusively; an independent writer wins a collision.
    temp = tempfile.NamedTemporaryFile(dir=directory.parent, prefix=".naver-", delete=False)
    staged = Path(temp.name)
    try:
        with temp:
            temp.write(content)
        reject_links(directory)
        try:
            directory.mkdir()
        except FileExistsError:
            if skill_version(directory, NAME, content) == "current":
                return
            raise
        try:
            reject_links(directory)
            os.link(staged, directory / "SKILL.md")
        except OSError:
            reject_links(directory)
            try:
                directory.rmdir()
            except OSError:
                pass  # Another writer populated the directory.
            raise
    finally:
        staged.unlink()


def backup_root(user):
    # Keep snapshots out of Aside's searchable skills/user directory.
    return user.parent / f".{user.name}.naver-blog-backups"


def transfer(source, destination, versions, current, *, install=False):
    """Move checked folders as one group, rolling back earlier moves on failure."""
    moved = []
    try:
        for name, expected in versions.items():
            origin, target = source / name, destination / name
            reject_links(origin)
            reject_links(target)
            if os.path.lexists(target):
                raise InstallError(f"Destination already exists: {target}")
            origin.rename(target)
            moved.append((origin, target))
            if skill_version(target, name, current) != expected:
                raise InstallError(f"Skill changed during transfer: {origin}")
        if install:
            install_new(source / NAME, current)
    except (OSError, InstallError) as error:
        retained = []
        for origin, target in reversed(moved):
            try:
                reject_links(origin)
                reject_links(target)
                if os.path.lexists(origin):
                    raise InstallError("Destination has changed")
                target.rename(origin)
            except (OSError, InstallError):
                retained.append(str(target))
        if retained:
            raise InstallError("Could not restore every folder. Preserved contents at "
                               + ", ".join(retained) + f": {error}") from error
        raise


def restore_backup(user, identifier, current):
    if not re.fullmatch(r"[0-9a-f]{12}", identifier):
        raise InstallError("Use the 12-character backup ID printed during removal or migration.")
    backup = backup_root(user) / identifier
    reject_links(backup)
    if not backup.is_dir():
        raise InstallError(f"No such backup: {backup}")
    names = {entry.name for entry in backup.iterdir()}
    if not names or not names.issubset(V010_HASHES):
        raise InstallError(f"Unexpected backup contents: {backup}")
    versions = {name: skill_version(backup / name, name, current) for name in sorted(names)}
    user.mkdir(parents=True, exist_ok=True)
    transfer(backup, user, versions, current)
    # A late addition belongs to someone else. Never delete it.
    try:
        backup.rmdir()
    except OSError:
        print(f"Restored. Check remaining backup contents: {backup}", file=sys.stderr)


def sync_skills(source_root, user, *, check, uninstall=False, restore=None):
    if sum((check, uninstall, restore is not None)) > 1:
        raise InstallError("Choose only one action.")
    user = Path(os.path.abspath(user))
    reject_links(user)
    if user.exists() and not user.is_dir():
        raise InstallError(f"Expected a user skills directory: {user}")
    if user == source_root.resolve() or (user.exists() and user.samefile(source_root)):
        raise InstallError("Choose a user skills directory separate from the source package.")
    current = (source_root / NAME / "SKILL.md").read_bytes()
    if not current.strip():
        raise InstallError("Empty package skill. Download the release again.")
    # Preflight the complete destination before any mutation.
    versions = {name: skill_version(user / name, name, current) for name in V010_HASHES}
    if restore is not None:
        if any(value != "missing" for value in versions.values()):
            raise InstallError("Restore needs an empty destination for all three Naver skill names.")
        restore_backup(user, restore, current)
        return

    expected = {name: ("current" if name == NAME else "missing") for name in versions}
    if check:
        pending = ", ".join(f"{name} ({ver})" for name, ver in versions.items() if ver != expected[name])
        if pending:
            raise InstallError("Install or migrate without --check: " + pending)
        return

    remove = {name: ver for name, ver in versions.items()
              if ver == "legacy" or (uninstall and ver == "current")}
    install = not uninstall and versions[NAME] != "current"
    backup = None
    if remove:
        backup = backup_root(user) / secrets.token_hex(6)
        reject_links(backup)
        backup.mkdir(parents=True)
        try:
            transfer(user, backup, remove, current, install=install)
        except (OSError, InstallError):
            try:
                backup.rmdir()
            except OSError:
                pass  # A conflicting writer may have prevented rollback.
            raise
    elif install:
        user.mkdir(parents=True, exist_ok=True)
        install_new(user / NAME, current)
    else:
        return

    # After publication never overwrite an intervening edit to roll back.
    try:
        for name, version in expected.items():
            if skill_version(user / name, name, current) != ("missing" if uninstall else version):
                raise InstallError(f"Profile changed during operation: {name}")
    except (OSError, InstallError) as error:
        if backup:
            raise InstallError(f"{error}. Preserved previous contents at {backup}") from error
        raise
    return backup


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--account", metavar="uN", help="existing Aside account, for example u0")
    group.add_argument("--skills-dir", type=Path, metavar="DIR",
                       help="destination user skills directory itself (the skills/user folder)")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="verify the unified installation without writing")
    action.add_argument("--uninstall", action="store_true", help="move unmodified skills to a recovery folder")
    action.add_argument("--restore", metavar="ID", help="restore a backup to unoccupied skill names")
    args = parser.parse_args(argv)
    try:
        user = args.skills_dir if args.skills_dir is not None else account_skills(
            Path.home() / ".aside" / "u", args.account)
        backup = sync_skills(SOURCE_ROOT, user, check=args.check,
                             uninstall=args.uninstall, restore=args.restore)
    except (InstallError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    if backup:
        print(f"Backup: {backup} (restore with --restore {backup.name})")
    operation = "Verified" if args.check else "Installed"
    if args.uninstall:
        operation = "Uninstalled" if backup else "Already absent"
    elif args.restore is not None:
        operation = "Restored"
    print(f"{operation} /{NAME}: {user}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
