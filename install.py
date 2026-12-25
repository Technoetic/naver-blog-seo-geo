"""Install, verify, remove or restore the Naver Blog skill in an existing Aside profile."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys


NAME = "naver-blog"
# SHA-256 of every released SKILL.md (LF line ends). Only these count as untouched and may be replaced.
# Before SKILL.md changes, add the release people have now, here and in tests/fixtures/install.
RELEASED = {
    "v0.1.0": {
        NAME: "597926b0e094b265d577f1afef998633e7a8b7a3b1c3ca6817a039c382755577",
        "naver-review": "a9d5c512dcec0590fc2c5f8ccb5736d69aace026b6980afaa2f796ac539a87c1",
        "naver-measure": "7ba5ec132ddfd573b6bacd8c08e3740487c9d15b9d6ebad5e8b281e72c79e9af",
    },
    "v0.2.0": {NAME: "55f885e0dbb24a981c4426a46eecd16f7f0b997f4c132bd185ad6e463368a05d"},
    "v0.3.0": {NAME: "df867a19905c57f68b12db683854fa32f8fb3e50710145f6aecdc5d5b320167d"},
    "v0.4.0": {NAME: "12ffbb4970e2f7cf4deca4cc7e4624977741eabe3262aba29088e55d61e85689"},
    "v0.4.1": {NAME: "e66585ec3623f77e28fc43a11c2bf953c43d31b87e1112969a2095fc545cd120"},
}
# Every folder name a release has used.
NAMES = tuple(dict.fromkeys(name for skills in RELEASED.values() for name in skills))
# Finder and Explorer add these by themselves. They are nobody's edit.
SYSTEM_FILES = {".DS_Store", "desktop.ini", "Thumbs.db"}
# naver-blog-skill.zip carries the licence beside the skill, so Import may bring it along.
SKILL_FILES = SYSTEM_FILES | {"SKILL.md", "LICENSE.txt"}
SOURCE_ROOT = Path(__file__).resolve().parent / "skills"
ACCOUNT_NUMBER = r"(?:0|[1-9][0-9]*)"


def python_name():
    """The word that starts Python on this computer. Python from python.org brings py to Windows."""
    if os.name != "nt":
        return "python3"
    return "py -3" if shutil.which("py") else "python"


COMMAND = python_name() + " install.py"


class InstallError(Exception):
    """A stop before harm. Readers are bloggers: say what happened, where, and what to do next."""

    def __init__(self, what, where=None, then=None):
        parts = [what, where and f"위치: {where}", then and f"다음: {then}"]
        super().__init__("\n".join(part for part in parts if part))


def reject_links(path):
    """Reject symbolic links and Windows reparse points, including junctions."""
    for part in (*reversed(path.parents), path):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise InstallError("다른 폴더로 이어지는 링크가 경로에 있어, 엉뚱한 곳을 바꾸지 않도록 멈췄습니다.", part,
                               "링크가 아닌 실제 폴더를 --skills-dir로 지정하거나, Aside의 가져오기(Import)로 설치해 주세요.")


def account_skills(profiles, account):
    reject_links(profiles)
    if account is not None and not re.fullmatch("u" + ACCOUNT_NUMBER, account):
        raise InstallError(f"계정을 알아볼 수 없습니다: {account}", None,
                           f"u0처럼 u 뒤에 숫자를 붙여 적어 주세요. 예: {COMMAND} --account u0")
    existing = sorted((entry.name for entry in profiles.iterdir()
                       if re.fullmatch(ACCOUNT_NUMBER, entry.name) and entry.is_dir()),
                      key=int) if profiles.is_dir() else []
    if not existing:
        raise InstallError("이 컴퓨터에서 Aside 계정을 찾지 못했습니다.", profiles,
                           "Aside를 열어 로그인한 뒤 같은 명령을 다시 실행해 주세요.")
    choices = ", ".join("u" + name for name in existing)
    if account is None and len(existing) > 1:
        raise InstallError(f"Aside 계정이 여러 개 있습니다: {choices}", profiles,
                           f"쓸 계정을 골라 명령 뒤에 붙여 주세요. 예: {COMMAND} --account u{existing[0]}")
    number = existing[0] if account is None else account[1:]
    if number not in existing:
        raise InstallError(f"{account} 계정이 이 컴퓨터에 없습니다. 있는 계정: {choices}", profiles,
                           "있는 계정을 골라 다시 실행해 주세요.")
    user = profiles / number / "skills" / "user"
    reject_links(user)
    return user


def strangers(directory):
    """Names in a skill folder that neither a release nor the system puts there."""
    known = {directory / name for name in SKILL_FILES}
    return sorted(entry.name for entry in directory.iterdir() if entry not in known)


def identify(directory, name, current):
    """'missing', 'current', the release it came from, or None when somebody else wrote it."""
    reject_links(directory)
    if not directory.exists():
        return "missing"
    if not directory.is_dir():
        return None
    file = directory / "SKILL.md"
    reject_links(file)
    if not file.is_file() or strangers(directory):
        return None
    info = file.stat()
    if info.st_nlink != 1 or info.st_size > max(len(current) * 2, 65536):
        return None
    content = file.read_bytes().replace(b"\r\n", b"\n")
    if name == NAME and content == current.replace(b"\r\n", b"\n"):
        return "current"
    digest = hashlib.sha256(content).hexdigest()
    return next((version for version, skills in RELEASED.items() if skills.get(name) == digest), None)


def conflict(directory, action="install"):
    """'You changed it' is only one of the reasons. List the others before giving advice."""
    whole = (directory / "SKILL.md").is_file()
    move = "이 폴더를 바탕 화면 같은 곳으로 옮겨 보관한 뒤, 같은 명령을 다시 실행해 주세요."
    if action == "uninstall":  # Moving the folder is the removal, unless other skills are left.
        rest = [name for name in NAMES if name != directory.name and (directory.parent / name).exists()]
        move = "이 폴더를 바탕 화면 같은 곳으로 옮기면 제거됩니다." + (
            f" 그다음에 같은 명령을 다시 실행하면 남은 스킬도 제거합니다: {', '.join(rest)}" if rest else "")
    elif action == "check":
        move = (("직접 고친 것이면 그대로 쓰셔도 됩니다. " if whole else "") +
                "배포한 파일로 바꾸려면 이 폴더를 바탕 화면 같은 곳으로 옮긴 뒤, --check를 빼고 실행해 주세요.")
    if not whole:
        return InstallError(f"'{directory.name}' 폴더가 이미 있는데 안에 SKILL.md가 없어 손대지 않았습니다.\n"
                            "설치가 도중에 끊겼거나, 다른 일로 만든 폴더일 수 있습니다.", directory, move)
    lines = [f"'{directory.name}' 스킬이 이미 있는데, 배포한 파일과 달라서 손대지 않았습니다."]
    if strangers(directory):
        lines.append("SKILL.md 말고 들어 있는 것: " + ", ".join(strangers(directory)))
    lines += ["이런 때에 생깁니다.",
              "- 스킬을 직접 고쳤거나 폴더에 파일을 더했습니다.",
              "- 이름만 같고, 다른 곳에서 받은 스킬입니다.",
              "- Aside의 가져오기(Import)로 넣을 때 파일의 모양이 바뀌었습니다.",
              "- 더 새로운 버전이 이미 설치돼 있습니다."]
    return InstallError("\n".join(lines), directory, move)


def skill_version(directory, name, current, action="install"):
    """Only a released skill with its original directory contents can be retired."""
    version = identify(directory, name, current)
    if version is None:
        raise conflict(directory, action)
    return version


def create_temp(folder):
    """Open a new file under an unused name. tempfile is avoided on purpose: when the folder refuses
    files, Python 3.12 on Windows takes that for a used name and tries other names for ever."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    for _ in range(8):
        path = folder / f".naver-{secrets.token_hex(8)}"
        try:
            return path, os.open(path, flags, 0o600)
        except FileExistsError:
            continue  # Only a used name is worth another try.
    raise InstallError("임시 파일을 만들지 못했습니다.", folder, "같은 명령을 다시 실행해 주세요.")


def install_new(directory, content):
    # Publish the complete file exclusively; an independent writer wins a collision.
    staged, handle = create_temp(directory.parent)
    try:
        with os.fdopen(handle, "wb") as temp:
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


def require_way_back(user):
    """Windows can let a folder out and then refuse to take it back. Find out before moving any."""
    probe = user / f".naver-{secrets.token_hex(8)}"
    probe.mkdir()
    probe.rmdir()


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
                raise InstallError("옮길 자리에 같은 이름의 폴더가 이미 있습니다.", target,
                                   "그 폴더를 확인한 뒤 같은 명령을 다시 실행해 주세요.")
            origin.rename(target)
            moved.append((origin, target))
            if identify(target, name, current) != expected:
                raise InstallError("옮기는 도중에 스킬 내용이 바뀌었습니다.", origin,
                                   "이 스킬을 열어 둔 Aside나 편집기를 닫고 같은 명령을 다시 실행해 주세요.")
        if install:
            install_new(source / NAME, current)
    except (OSError, InstallError) as error:
        retained = []
        for origin, target in reversed(moved):
            try:
                reject_links(origin)
                reject_links(target)
                if os.path.lexists(origin):
                    raise FileExistsError(origin)
                target.rename(origin)
            except (OSError, InstallError):
                retained.append(str(target))
        if retained:
            raise InstallError("옮긴 스킬을 제자리로 돌려놓지 못했습니다. 지워진 것은 없습니다.", ", ".join(retained),
                               f"위 폴더를 {source} 안으로 직접 옮겨 주세요.\n처음 생긴 문제: {error}") from error
        raise


def find_backup(user, identifier):
    root = backup_root(user)
    if not re.fullmatch(r"[0-9a-f]{12}", identifier):
        raise InstallError(f"백업 ID가 아닙니다: {identifier}", root,
                           "업데이트하거나 제거할 때 나온 12자리를 적어 주세요. 잊었다면 위 폴더 안에 있는 폴더의 이름이 ID입니다.")
    backup = root / identifier
    reject_links(backup)
    if not backup.is_dir():
        raise InstallError(f"이 ID의 백업이 없습니다: {identifier}", root,
                           "위 폴더 안에 있는 폴더의 이름을 적어 주세요. 계정이 여러 개라면 --account도 확인해 주세요.")
    return backup


def restore_backup(user, backup, current):
    names = {entry.name for entry in backup.iterdir()} - SYSTEM_FILES
    if not names:
        raise InstallError("백업 폴더가 비어 있어 복구할 스킬이 없습니다.", backup,
                           "이 폴더와 나란히 있는 다른 폴더의 이름을 ID로 적어 주세요.")
    if not names.issubset(NAMES):
        raise InstallError("백업 폴더에 이 스킬이 아닌 것이 섞여 있습니다: " + ", ".join(sorted(names - set(NAMES))),
                           backup, "그것만 다른 곳으로 옮긴 뒤 같은 명령을 다시 실행해 주세요.")
    versions = {name: identify(backup / name, name, current) for name in sorted(names)}
    changed = [name for name, version in versions.items() if version is None]
    if changed:
        raise InstallError("백업한 스킬의 내용이 바뀌어 자동으로 복구하지 않았습니다.", backup / changed[0],
                           f"내용을 확인하고, 그대로 쓰려면 이 폴더를 {user} 안으로 직접 옮겨 주세요.")
    user.mkdir(parents=True, exist_ok=True)
    transfer(backup, user, versions, current)
    # A late addition belongs to someone else. Never delete it.
    try:
        backup.rmdir()
    except OSError:
        print(f"스킬은 복구했습니다. 백업 폴더에 남은 것이 있으니 확인해 주세요: {backup}", file=sys.stderr)


def package_skill(source_root):
    file = source_root / NAME / "SKILL.md"
    try:
        content = file.read_bytes()
    except FileNotFoundError:
        raise InstallError("설치할 스킬 파일을 찾지 못했습니다.", file,
                           "ZIP의 압축을 모두 푼 다음, 풀린 폴더 안에 있는 install.py를 실행해 주세요.") from None
    if not content.strip():
        raise InstallError("설치할 스킬 파일이 비어 있습니다.", file, "ZIP을 다시 내려받아 주세요.")
    return content


def sync_skills(source_root, user, *, check, uninstall=False, restore=None):
    if sum((check, uninstall, restore is not None)) > 1:
        raise InstallError("확인, 제거, 복구는 한 번에 하나만 할 수 있습니다.")
    current = package_skill(source_root)
    reject_links(user)
    if user.exists() and not user.is_dir():
        raise InstallError("폴더가 있어야 할 자리에 파일이 있습니다.", user,
                           "--skills-dir에는 Aside의 skills/user 폴더를 적어 주세요.")
    if user == source_root.resolve() or (user.exists() and user.samefile(source_root)):
        raise InstallError("내려받은 폴더 안에는 설치할 수 없습니다.", user,
                           "--skills-dir에는 Aside의 skills/user 폴더를 적어 주세요.")
    # Preflight the complete destination before any mutation.
    action = "check" if check else "uninstall" if uninstall else "install"
    versions = {name: skill_version(user / name, name, current, action) for name in NAMES}
    if restore is not None:
        backup = find_backup(user, restore)
        present = ", ".join(name for name, version in versions.items() if version != "missing")
        if present:
            raise InstallError(f"지금 설치된 스킬이 있어 복구하지 않았습니다: {present}", user,
                               "먼저 --uninstall로 제거한 뒤 같은 명령을 다시 실행해 주세요.")
        restore_backup(user, backup, current)
        return

    expected = {name: ("current" if name == NAME else "missing") for name in versions}
    if check:
        pending = [f"- {name}: " + ("설치되지 않음" if version == "missing" else f"이전 버전 {version}")
                   for name, version in versions.items() if version != expected[name]]
        if pending:
            raise InstallError("\n".join(pending), user, "--check를 빼고 같은 명령을 실행하면 내려받은 버전을 설치합니다.")
        return

    remove = {name: ver for name, ver in versions.items()
              if ver not in ("missing", "current") or (uninstall and ver == "current")}
    install = not uninstall and versions[NAME] != "current"
    backup = None
    if remove:
        require_way_back(user)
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
            if identify(user / name, name, current) != ("missing" if uninstall else version):
                raise InstallError("작업하는 사이에 다른 프로그램이 스킬을 바꿨습니다.", user / name,
                                   "Aside나 편집기를 닫고, 내용을 확인한 뒤 같은 명령을 다시 실행해 주세요.")
    except (OSError, InstallError) as error:
        if backup:
            raise InstallError(f"{error}\n이전 스킬의 백업: {backup}") from error
        raise
    return backup


def explain(error, folder):
    """The system reports a code. Say in words what to try, and keep the code for whoever helps."""
    if isinstance(error, PermissionError):
        what = "파일을 만들거나 옮길 권한이 없거나, 다른 프로그램이 파일을 쓰고 있습니다."
        then = ("Aside를 완전히 끄고 같은 명령을 다시 실행해 주세요. 그래도 같으면 이 폴더의 쓰기 권한과 "
                "보안 프로그램을 확인하거나, Aside의 가져오기(Import)로 설치해 주세요.")
    else:
        what = "파일을 읽거나 쓰는 중에 문제가 생겨 멈췄습니다."
        then = "디스크에 빈 공간이 있는지 확인하고 같은 명령을 다시 실행해 주세요."
    return InstallError(what, folder or error.filename, f"{then}\n자세한 내용: {error}")


def report(args, user, backup, made=False):
    """Say where things are now and give the exact line that undoes it."""
    again = COMMAND + (f" --account {args.account}" if args.account else
                       f' --skills-dir "{user}"' if args.skills_dir else "")
    if args.check:
        lines = [f"확인했습니다. /{NAME}가 내려받은 버전 그대로 설치돼 있습니다.", f"위치: {user / NAME}"]
    elif args.restore is not None:
        lines = ["백업한 스킬을 복구했습니다.", f"위치: {user}"]
    elif args.uninstall and backup:
        lines = [f"/{NAME}를 제거했습니다. 파일은 지우지 않고 백업했습니다.", f"백업 위치: {backup}",
                 f"다시 쓰려면: {again} --restore {backup.name}"]
    elif args.uninstall:
        lines = [f"제거할 /{NAME}가 없습니다. 바꾼 것은 없습니다.", f"위치: {user}"]
    else:
        lines = [f"/{NAME} 설치를 마쳤습니다.", f"위치: {user / NAME}",
                 f"다음: Aside에서 새 채팅을 열고 /{NAME}를 입력한 뒤 Tab을 눌러 주세요."]
        if made:
            lines.insert(2, "적어 주신 폴더가 없어 새로 만들었습니다. Aside의 skills/user 폴더가 맞는지 확인해 주세요.")
        if backup:
            lines += [f"이전 스킬은 지우지 않고 백업했습니다: {backup}",
                      "이전 스킬로 돌아가려면 두 명령을 차례로 실행해 주세요.",
                      f"  {again} --uninstall", f"  {again} --restore {backup.name}"]
    print("\n".join(lines))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "명령의 옵션이 맞지 않아 아무것도 하지 않았습니다.\n"
                     f"다음: {COMMAND} --help로 쓸 수 있는 옵션을 확인해 주세요.\n자세한 내용: {message}\n")


class Help(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix="사용법: "):
        super().add_usage(usage, actions, groups, prefix)


def folder(text):
    if not text.strip():
        raise argparse.ArgumentTypeError("폴더 이름이 비어 있습니다")  # Path("") would be the current folder.
    return Path(text)


def build_parser():
    parser = Parser(prog=COMMAND, description="네이버 블로그 스킬을 Aside에 설치합니다. 옵션으로 확인, 제거, 복구도 할 수 있습니다.",
                    allow_abbrev=False, add_help=False, formatter_class=Help)
    options = parser.add_argument_group("옵션")
    target = options.add_mutually_exclusive_group()
    target.add_argument("--account", metavar="u0", help="Aside 계정이 여러 개일 때 쓸 계정")
    target.add_argument("--skills-dir", type=folder, metavar="폴더", help="스킬을 둘 skills/user 폴더를 직접 지정")
    action = options.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="아무것도 바꾸지 않고 설치 상태만 확인")
    action.add_argument("--uninstall", action="store_true", help="스킬을 백업 폴더로 옮겨 제거")
    action.add_argument("--restore", metavar="ID", help="업데이트하거나 제거할 때 백업한 스킬을 복구")
    options.add_argument("-h", "--help", action="help", help="이 도움말 보기")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        # A console that cannot show Korean gets \uXXXX instead of a crash half-way.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    args = build_parser().parse_args(argv)
    # The full path: people have to find it, and a link above the current folder counts as well.
    user = args.skills_dir and Path(os.path.abspath(args.skills_dir))
    try:
        if user is None:
            user = account_skills(Path.home() / ".aside" / "u", args.account)
        made = args.skills_dir is not None and not user.exists()
        backup = sync_skills(SOURCE_ROOT, user, check=args.check,
                             uninstall=args.uninstall, restore=args.restore)
    except (InstallError, OSError) as error:
        heading = ("설치 상태 확인을 통과하지 못했습니다." if args.check else
                   "제거하지 못했습니다." if args.uninstall else
                   "복구하지 못했습니다." if args.restore is not None else "설치하지 못했습니다.")
        if isinstance(error, OSError):
            error = explain(error, user)
        print(f"{heading}\n{error}", file=sys.stderr)
        return 1
    report(args, user, backup, made)
    return 0


if __name__ == "__main__":
    sys.exit(main())
