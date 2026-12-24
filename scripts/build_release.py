"""Build the release files from committed files only. One commit gives the same bytes on every computer."""

import argparse
import hashlib
import io
from pathlib import Path
import re
import subprocess
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
# docs/installation.md links to these names. The folder inside is the one people pick with Import.
SKILL_ZIP = "naver-blog-skill.zip"
SKILL_FOLDER = "naver-blog"
SKILL_FILE = "skills/naver-blog/SKILL.md"
PACKAGE = "naver-blog-seo-geo-"
SUMS = "SHA256SUMS.txt"
VERSION = r"v[0-9]+\.[0-9]+\.[0-9]+"


class ReleaseError(Exception):
    """The files would not be what their names promise."""


def git(root, *args, data=b""):
    done = subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True, timeout=120)
    if done.returncode:
        raise ReleaseError(f"git {' '.join(args)} 실패: " + done.stderr.decode("utf-8", "replace").strip())
    return done.stdout


def find_commit(root, ref):
    if not (root / ".git").exists():
        # git would look further up and build somebody else's repository.
        raise ReleaseError("이 폴더에 git 기록이 없습니다. 내려받은 ZIP이 아니라 복제한 저장소에서 실행해 주세요.")
    if ref == "HEAD":
        # Only here can uncommitted work be mistaken for a part of the release.
        changed = git(root, "--no-optional-locks", "status", "--porcelain", "--untracked-files=no")
        if changed.strip():
            raise ReleaseError("커밋하지 않은 변경이 있습니다. 커밋한 뒤 다시 실행하거나 --ref로 태그나 커밋을 지정해 주세요.\n"
                               + changed.decode("utf-8", "replace").rstrip())
    return git(root, "rev-parse", "--verify", ref + "^{commit}").decode("ascii").strip()


def pick_version(root, commit, wanted):
    """Use the tag on this commit or the version asked for. A guess would publish a wrong name."""
    tags = [tag for tag in git(root, "tag", "--points-at", commit).decode("utf-8").split()
            if re.fullmatch(VERSION, tag)]
    if wanted is None and len(tags) != 1:
        raise ReleaseError("이 커밋에서 버전을 정할 수 없습니다. --version v0.4.0처럼 적어 주세요.")
    version = tags[0] if wanted is None else wanted
    if not re.fullmatch(VERSION, version):
        raise ReleaseError(f"버전은 v0.4.0처럼 적어 주세요: {version}")
    if tags and version not in tags:
        raise ReleaseError(f"이 커밋의 태그는 {', '.join(tags)}입니다. {version}로는 만들지 않습니다.")
    return version


def committed_files(root, commit):
    """Map every path to its stored bytes. A checkout or git archive may change the line ends."""
    blobs = {}
    for entry in git(root, "ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0")[:-1]:
        about, _, path = entry.partition(b"\t")
        mode, _, blob = about.split()
        if mode not in (b"100644", b"100755"):
            raise ReleaseError("링크나 다른 저장소는 담을 수 없습니다: " + path.decode("utf-8", "replace"))
        blobs[path.decode("utf-8")] = blob
    stream = io.BytesIO(git(root, "cat-file", "--batch", data=b"\n".join(blobs.values()) + b"\n"))
    files = {}
    for path in blobs:
        size = int(stream.readline().split()[2])
        files[path] = stream.read(size)
        stream.read(1)
    return files


def pack(files):
    """Write a ZIP whose bytes depend on names and contents alone."""
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", zipfile.ZIP_STORED) as archive:
        for name in sorted(files):
            item = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            item.create_system = 3  # zipfile would note whether Windows built it.
            item.external_attr = 0o100644 << 16
            archive.writestr(item, files[name])
    return result.getvalue()


def build(root, commit, version):
    files = committed_files(root, commit)
    if SKILL_FILE not in files:
        raise ReleaseError(f"이 커밋에 {SKILL_FILE}가 없습니다.")
    skill = {f"{SKILL_FOLDER}/SKILL.md": files[SKILL_FILE]}
    if "LICENSE" in files:
        skill[f"{SKILL_FOLDER}/LICENSE.txt"] = files["LICENSE"]  # Windows opens .txt by itself.
    top = PACKAGE + version
    result = {SKILL_ZIP: pack(skill), f"{top}.zip": pack({f"{top}/{path}": files[path] for path in files})}
    sums = "".join(f"{hashlib.sha256(result[name]).hexdigest()}  {name}\n" for name in sorted(result))
    return {**result, SUMS: sums.encode("ascii")}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="커밋한 파일로 릴리스에 올릴 파일 세 개를 만듭니다.", allow_abbrev=False)
    parser.add_argument("out", type=Path, metavar="OUT_DIR", help="만든 파일을 둘 폴더")
    parser.add_argument("--version", metavar="vX.Y.Z", help="버전. 커밋에 버전 태그가 있으면 생략할 수 있습니다")
    parser.add_argument("--ref", default="HEAD", help="담을 태그나 커밋. 기본값은 HEAD")
    args = parser.parse_args(argv)
    try:
        commit = find_commit(ROOT, args.ref)
        version = pick_version(ROOT, commit, args.version)
        files = build(ROOT, commit, version)
        args.out.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (args.out / name).write_bytes(content)
    except (ReleaseError, OSError, subprocess.SubprocessError) as error:
        print(f"릴리스 파일을 만들지 못했습니다.\n{error}", file=sys.stderr)
        return 1
    print(f"{version} ({commit[:12]}) 파일을 만들었습니다: {args.out}")
    print(files[SUMS].decode("ascii"), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
