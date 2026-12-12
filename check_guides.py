"""Compare the bodies of three public Naver guides using the local Aside CLI."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
NAMES = {"writing": "콘텐츠 작성", "exposure": "검색 노출 분석", "citation": "AI 브리핑 인용수"}


def fetch():
    # Source is the reviewed local script. Web text never becomes a command.
    script = (ROOT / "scripts" / "read-guides.js").read_text(encoding="utf-8")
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


def compare(baseline, current):
    if set(baseline) != set(NAMES) or not all(valid(v) for v in baseline.values()):
        raise ValueError("invalid baseline")
    results = {}
    for name, label in NAMES.items():
        observed = current.get(name)
        if not valid(observed):
            results[name] = {"status": "unavailable"}
        else:
            status = "same" if observed == baseline[name] else "changed"
            results[name] = {"status": status, **observed}
    states = {row["status"] for row in results.values()}
    code = 2 if "unavailable" in states else int("changed" in states)
    return code, results


def main(argv=None):
    parser = argparse.ArgumentParser(description="Aside로 네이버 공식 안내 3편의 본문 변경을 확인합니다.")
    parser.add_argument("--json", action="store_true", help="JSON 형식으로 출력")
    args = parser.parse_args(argv)
    try:
        data = json.loads((ROOT / "docs" / "guides.json").read_text(encoding="utf-8"))
        code, result = compare(data["guides"], fetch())
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        print("공식 안내 확인 실패. Aside CLI 실행 상태와 기준 파일을 확인하세요.", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"reviewed": data["reviewed"], "results": result}, ensure_ascii=False))
    else:
        print("기준일", data["reviewed"])
        for name, item in result.items():
            status = {"same": "텍스트 일치", "changed": "본문 변경 · 검토 필요", "unavailable": "확인 실패"}
            print(NAMES[name], "·", status[item["status"]])
    return code


if __name__ == "__main__":
    sys.exit(main())
