"""Install the unified Naver Blog writing skill in an existing Aside profile."""

import argparse
import hashlib
import os
from pathlib import Path
import re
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
        if file.is_file() and file.stat().st_size <= max(len(current), 65536):
            content = file.read_bytes()
            if name == NAME and content == current:
                return "current"
            digest = hashlib.sha256(content.replace(b"\r\n", b"\n")).hexdigest()
            if (digest == V010_HASHES[name] and file.stat().st_nlink == 1
                    and list(directory.iterdir()) == [file]):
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


def migrate_legacy(directory, name, current):
    # Claim the whole directory by rename so late edits and extra files move together.
    # A crash leaves a recoverable copy outside the discoverable skill layout.
    work = Path(tempfile.mkdtemp(prefix=".naver-migration-", dir=directory.parent))
    backup = work / "previous"
    try:
        reject_links(directory)
        directory.rename(backup)
        if skill_version(backup, name, current) != "legacy":
            raise InstallError(f"Skill changed during migration: {directory}")
        if name == NAME:
            install_new(directory, current)
            if skill_version(backup, name, current) != "legacy":
                raise InstallError(f"Previous skill changed during migration: {directory}")
        (backup / "SKILL.md").unlink()
        backup.rmdir()
    except (OSError, InstallError) as error:
        if os.path.lexists(backup):
            if not os.path.lexists(directory):
                try:
                    backup.rename(directory)
                except OSError:
                    pass
            if os.path.lexists(backup):
                raise InstallError(f"Migration interrupted at {directory}. "
                                   f"Preserved previous contents at {backup}: {error}") from error
        raise
    finally:
        if not os.path.lexists(backup):
            work.rmdir()


def sync_skills(source_root, user, *, check):
    user = Path(os.path.abspath(user))
    reject_links(user)
    if user.exists() and not user.is_dir():
        raise InstallError(f"Expected a user skills directory: {user}")
    current = (source_root / NAME / "SKILL.md").read_bytes()
    # Preflight all three names before changing the profile.
    versions = {name: skill_version(user / name, name, current) for name in V010_HASHES}
    expected = {name: ("current" if name == NAME else "missing") for name in versions}
    if versions == expected:
        return
    if check:
        pending = ", ".join(f"{name} ({ver})" for name, ver in versions.items() if ver != expected[name])
        raise InstallError("Install or migrate with the same arguments without --check: " + pending)

    if versions[NAME] == "missing":
        user.mkdir(parents=True, exist_ok=True)
        install_new(user / NAME, current)
    for name, version in versions.items():
        if version == "legacy":
            migrate_legacy(user / name, name, current)

    for name, version in expected.items():
        if skill_version(user / name, name, current) != version:
            raise InstallError(f"Profile changed during installation: {name}. Run installation again.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--account", metavar="uN", help="existing Aside account, for example u0")
    group.add_argument("--skills-dir", type=Path, metavar="DIR",
                       help="destination user skills directory itself (the skills/user folder)")
    parser.add_argument("--check", action="store_true", help="verify the unified installation without writing")
    args = parser.parse_args(argv)
    try:
        user = args.skills_dir if args.skills_dir is not None else account_skills(
            Path.home() / ".aside" / "u", args.account)
        sync_skills(SOURCE_ROOT, user, check=args.check)
    except (InstallError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(f"{'Verified' if args.check else 'Installed'} /{NAME}: {user}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
