"""Install the bundled Korean writing commands in an existing Aside profile."""

import argparse
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


NAMES = ("naver-blog", "naver-review", "naver-measure")
SOURCE_ROOT = Path(__file__).resolve().parent / "skills"
ACCOUNT_NUMBER = r"(?:0|[1-9][0-9]*)"


class InstallError(Exception):
    """An installation could not be completed without changing existing data."""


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


def already_installed(directory, content):
    path = directory / "SKILL.md"
    reject_links(path)
    if not directory.exists():
        return False
    if path.is_file() and path.stat().st_size == len(content) and path.read_bytes() == content:
        return True
    raise InstallError(f"Name conflict at {directory}. Back up or rename your existing skill first.")


def install_one(user, name, content):
    # Stage on the destination filesystem, then publish the complete file without
    # replacing a file installed or edited by a concurrent process.
    directory = user / name
    temp = tempfile.NamedTemporaryFile(dir=user, prefix=".naver-", suffix=".tmp", delete=False)
    staged = Path(temp.name)
    try:
        with temp:
            temp.write(content)
        reject_links(directory)
        try:
            directory.mkdir()
        except FileExistsError:
            if already_installed(directory, content):
                return
            raise
        try:
            reject_links(directory)
            os.link(staged, directory / "SKILL.md")
        except OSError:
            # Only an empty directory made by this invocation is eligible for cleanup.
            # Files owned by a concurrent writer are always left in place.
            reject_links(directory)
            try:
                directory.rmdir()
            except OSError:
                pass
            raise
    finally:
        staged.unlink()


def sync_skills(source_root, user, *, check):
    user = Path(os.path.abspath(user))
    reject_links(user)
    if user.exists() and not user.is_dir():
        raise InstallError(f"Expected a user skills directory: {user}")
    pending = {}
    for name in NAMES:
        source = source_root / name / "SKILL.md"
        content = source.read_bytes()
        if not already_installed(user / name, content):
            pending[name] = content
    if check and pending:
        raise InstallError("Missing skills: " + ", ".join(pending))
    if pending:
        user.mkdir(parents=True, exist_ok=True)
        for name, content in pending.items():
            install_one(user, name, content)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--account", metavar="uN", help="existing Aside account, for example u0")
    group.add_argument("--skills-dir", type=Path, metavar="DIR",
                       help="destination user skills directory itself (the skills/user folder)")
    parser.add_argument("--check", action="store_true", help="verify installed bytes without writing")
    args = parser.parse_args(argv)
    try:
        user = args.skills_dir if args.skills_dir is not None else account_skills(
            Path.home() / ".aside" / "u", args.account)
        sync_skills(SOURCE_ROOT, user, check=args.check)
    except (InstallError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(f"{'Verified' if args.check else 'Installed'} {len(NAMES)} skills: {user}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
