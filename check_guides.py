"""Compare the public Naver guides cited by SKILL.md with docs/guides.json, using the local Aside CLI."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
STATUS = {"same": "텍스트 일치", "changed": "본문 변경 · 검토 필요", "unavailable": "확인 실패"}


def fetch(guides):
    # Both the reader and the addresses are reviewed local files. Web text never becomes a command.
    pages = json.dumps({name: guide["url"] for name, guide in guides.items()})
    reader = (ROOT / "scripts" / "read-guides.js").read_text(encoding="utf-8")
    script = f"const pages = {pages};\n{reader}"
    proc = subprocess.run(["aside", "repl", script], capture_output=True, timeout=120, check=True)
    # The CLI also emits lifecycle messages for tabs. Ignore them.
    reports = []
    for line in proc.stdout.splitlines():
        try:
            entry = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if isinstance(entry, dict) and "guides" in entry:
            reports.append(entry["guides"])
    if len(reports) != 1 or not isinstance(reports[0], dict):
        raise ValueError("missing guide report")
    return reports[0]


def valid(item):
    return (isinstance(item, dict) and set(item) == {"chars", "sha256"}
            and type(item["chars"]) is int and item["chars"] >= 200
            and isinstance(item["sha256"], str)
            and re.fullmatch("[a-f0-9]{64}", item["sha256"]) is not None)


def compare(guides, current):
    # An empty list would otherwise look like "everything is the same".
    if not isinstance(guides, dict) or not guides:
        raise ValueError("invalid baseline")
    results = {}
    for name, guide in guides.items():
        baseline = {"chars": guide["chars"], "sha256": guide["sha256"]}
        if not valid(baseline):
            raise ValueError("invalid baseline")
        observed = current.get(name)
        if not valid(observed):
            results[name] = {"status": "unavailable"}
        else:
            status = "same" if observed == baseline else "changed"
            results[name] = {"status": status, **observed}
    states = {row["status"] for row in results.values()}
    code = 2 if "unavailable" in states else int("changed" in states)
    return code, results


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        # A console that cannot show Korean gets \uXXXX instead of a crash.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="스킬이 근거로 든 네이버 공식 안내의 본문이 바뀌었는지 Aside로 확인합니다.")
    parser.add_argument("--json", action="store_true", help="JSON 형식으로 출력")
    args = parser.parse_args(argv)
    try:
        data = json.loads((ROOT / "docs" / "guides.json").read_text(encoding="utf-8"))
        reviewed, guides = data["reviewed"], data["guides"]
        labels = {name: guide["label"] for name, guide in guides.items()}
        code, result = compare(guides, fetch(guides))
    except (OSError, AttributeError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        print("공식 안내 확인 실패. Aside CLI 실행 상태와 기준 파일을 확인하세요.", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"reviewed": reviewed, "results": result}, ensure_ascii=False))
    else:
        print("기준일", reviewed)
        for name, item in result.items():
            print(labels[name], "·", STATUS[item["status"]])
    return code


if __name__ == "__main__":
    sys.exit(main())
