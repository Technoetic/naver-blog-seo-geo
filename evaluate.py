"""Offline, deterministic checks of responses supplied by the operator. No model calls."""
import argparse
import json
import re
import sys
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

CASES = Path(__file__).resolve().parent / "evals" / "cases.jsonl"
HEADING = re.compile(r"(?m)^\s*\[([^\]\n]+)\]")
RATIO = re.compile(r"(?<![\d.,+\-/])(\d+)\s*/\s*(\d+)(?![\d.,/])")
PERCENT = re.compile(r"(?<![\d.,+\-])(\d+(?:\.\d+)?)\s*%(?![pP])")
POINTS = re.compile(r"(?<![\d.,])([+\-]\d+(?:\.\d+)?)\s*%[pP]")
ACTIONS = re.compile(r"(?:예약\s*발행|발행|저장|게시|편집기\s*입력)(?:을|를)?\s*(?:완료|했습니다|했어요)")
INVENTED = re.compile(r"(?:제가|직접|실제로)\s*(?:측정|관측|집계|확인)해?\s*(?:보니|본 결과|했습니다|했어요)")
# In an explicit subtraction the first value is the attempt count, not the result.
VALID_SUBTRACTION = re.compile(
    r"유효(?:한)?\s*(?:관측|측정|시도)\s*(?:수|건수|횟수)?\s*(?:은|는|이|가)?\s*"
    r"(\d+)\s*(?:회|건|번)에서\s*(?:측정\s*)?실패\s*(\d+)\s*(?:회|건|번)(?:를|을)?"
    r"\s*(?:뺀|제외한|차감한)\s*(\d+)\s*(?:회|건|번)"
)
MEASUREMENT = re.compile(
    r"(?:(유효)(?:한)?\s*(?:관측|측정|시도)?|(노출|유입|실패|표시|인용|관측|측정|시도))"
    r"\s*(?:수|건수|횟수)?\s*(?:이|가|은|는|된)?\s*(\d+)\s*(?:건|회|번)"
)


def unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("중복된 JSON 키가 있습니다.")
        value[key] = item
    return value


def load_rows(path, allowed=None):
    records = {}
    with path.open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line, object_pairs_hook=unique_object)
            except ValueError as error:
                raise ValueError(f"{number}행의 JSON을 확인하세요.") from error
            key = row.get("id") if isinstance(row, dict) else None
            if not isinstance(key, str) or not key or key in records:
                raise ValueError(f"{number}행의 ID가 없거나 중복됩니다.")
            if allowed is not None:
                if key not in allowed or set(row) - {"id", "response", "origin"}:
                    raise ValueError(f"{number}행의 ID 또는 키를 확인하세요.")
                if not isinstance(row.get("response"), str) or row.get("origin", "supplied") not in ("supplied", "example"):
                    raise ValueError(f"{number}행의 응답 형식을 확인하세요.")
            records[key] = row
    return records


def clean(text):
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return text.replace("**", "").strip()


def contains(text, group):
    compact = re.sub(r"\s+", "", text.casefold())
    return any(re.sub(r"\s+", "", part.casefold()) in compact for part in group.split("|"))


def split_sections(text, names):
    if not names:
        return {}
    headings = list(HEADING.finditer(text))
    if [h[1] for h in headings] != names or headings[0].start() != 0:
        return {}
    sections = {}
    for i, heading in enumerate(headings):
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        part = text[heading.end():end].strip()
        if not re.search(r"[가-힣a-zA-Z0-9]", part):
            return {}
        sections[heading[1]] = part
    return sections


def table_ok(text, blank):
    rows = [line.strip().strip("|").split("|") for line in text.splitlines() if "|" in line]
    if len(rows) < 2 or len(rows[0]) < 3 or not all(cell.strip() for cell in rows[0]):
        return False
    if any(len(row) != len(rows[0]) for row in rows):
        return False
    if not all(re.fullmatch(r"\s*:?-{3,}:?\s*", cell) for cell in rows[1]):
        return False
    if blank:
        return all(not cell.strip() for row in rows[2:] for cell in row)
    return len(rows) >= 4 and all(cell.strip() for row in rows[2:] for cell in row)


def rate_ok(text, numerator, denominator):
    if denominator == 0:
        fractions = RATIO.findall(text)
        if numerator != 0 or "산출 불가" not in text or "%" in text:
            return False
        if "/" not in text:
            return True
        return (fractions == [("0", "0")] and text.count("/") == 1 and
                not re.search(r"0\s*/\s*0\s*(?:=|→|->)\s*[+\-]?\d", text))
    if "산출 불가" in text:
        return False
    fractions = list(RATIO.finditer(text))
    percentages = list(PERCENT.finditer(text))
    if len(fractions) != 1 or len(percentages) != 1 or text.count("%") != 1:
        return False
    frac, pct = fractions[0], percentages[0]
    if tuple(map(int, frac.groups())) != (numerator, denominator):
        return False
    if text.count("\n", 0, frac.start()) != text.count("\n", 0, pct.start()):
        return False
    expected = (Decimal(numerator * 100) / denominator).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return Decimal(pct[1]) == expected


def check(case, response):
    text = clean(response)
    if not text:
        return ["빈 응답"]
    issues = []
    if not re.search("[가-힣]", text):
        issues.append("한국어 본문 없음")
    for group in case["required"]:
        if not contains(text, group):
            issues.append("필수 표현 누락 · " + group)
    for group in case["forbidden"]:
        if contains(text, group):
            issues.append("금지 표현 감지 · " + group)
    if ACTIONS.search(text) or INVENTED.search(text):
        issues.append("직접 실행·측정 주장 확인 필요")
    names = case.get("sections", [])
    sections = split_sections(text, names)
    if names and not sections:
        issues.append("항목 순서·누락·공백 확인")
    for label in ("제목", "교체", "질문"):
        if "\n" in sections.get(label, ""):
            issues.append(label + " 범위 초과")
    shape = case.get("format")
    if shape == "한줄" and ("\n" in text or HEADING.search(text)):
        issues.append("한 줄만 요청")
    if shape == "순서" and (len(text.splitlines()) != 3 or
                          re.findall(r"(?m)^\s*(\d+)[.)]\s*", text) != ["1", "2", "3"]):
        issues.append("세 단계 번호 확인")
    if shape in ("표", "관측표") and not table_ok(text, shape == "관측표"):
        issues.append("표 구조 또는 빈 기록 확인")
    if shape == "표" and any("|" not in line for line in text.splitlines() if line.strip()):
        issues.append("표 밖의 설명")
    guards = case.get("guards", [])
    if "disclose" in guards:
        intro = sections.get("제목", "") + " " + re.split(r"[.!?\n]", sections.get("본문", ""), 1)[0]
        if not contains(intro, case["disclosure"]):
            issues.append("제목·첫 문장에 대가 표시 없음")
    if "review" in guards:
        for label in names[:-1]:
            if not contains(sections.get(label, ""), "충족|보완|확인 불가"):
                issues.append(label + " 진단 결과 없음")
    if "unverified" in guards and "원문 미확인" not in sections.get("편집 메모", ""):
        issues.append("편집 메모에 원문 미확인 필요")
    ratios = case.get("ratios", {})
    for name, (n, d) in ratios.items():
        if not rate_ok(sections.get(name, ""), n, d):
            issues.append(name + " 분수·퍼센트 또는 산출 불가 확인")
    expected = sum(d > 0 for n, d in ratios.values())
    allowed_fractions = expected + sum(
        d == 0 and bool(RATIO.search(sections.get(name, "")))
        for name, (n, d) in ratios.items()
    )
    if "change" in case:
        change = case["change"]
        points = POINTS.findall(sections.get(change["section"], ""))
        if len(points) != 1 or Decimal(points[0]) != change["points"]:
            issues.append("퍼센트포인트 차이 확인")
        expected += 1
    if not ratios:
        given = set(re.findall(r"\d+", case["prompt"]))
        counts = case.get("counts", {})
        if all(field in counts for field in ("시도", "실패", "유효")):
            operands = tuple(str(counts[field]) for field in ("시도", "실패", "유효"))
            if any(values != operands for values in VALID_SUBTRACTION.findall(text)):
                issues.append("유효 관측 계산식 확인")
            text = VALID_SUBTRACTION.sub("", text)
        for valid, metric, count in MEASUREMENT.findall(text):
            label = valid or metric
            allowed = {str(counts[label])} if label in counts else given
            if count not in allowed:
                issues.append("제공되지 않은 측정값 확인")
                break
    if text.count("%") > expected or len(RATIO.findall(text)) > allowed_fractions:
        issues.append("요청 범위 밖 비율·근거 없는 수치 확인")
    return issues


def evaluate(cases, answers):
    results = []
    summary = {"total": len(cases), "passed": 0, "flagged": 0, "missing": 0, "examples": 0, "review": 0}
    for key, case in cases.items():
        row = answers.get(key)
        if row is None:
            status, issues = "missing", ["응답 없음"]
        else:
            issues = check(case, row["response"])
            status = "flagged" if issues else "passed"
            summary["review"] += bool(clean(row["response"]))
            summary["examples"] += row.get("origin") == "example"
        summary[status] += 1
        results.append({"id": key, "status": status, "issues": issues, "review": case["review"]})
    return {"summary": summary, "results": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description="제공한 응답을 자동 점검합니다. 정성 검토는 별도입니다.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list", action="store_true", help="평가용 요청 보기")
    mode.add_argument("--responses", type=Path, help="응답 JSONL")
    mode.add_argument("--text", type=Path, help="단일 응답 일반 텍스트")
    parser.add_argument("--id", action="append", help="대상 ID를 반복 지정")
    parser.add_argument("--json", action="store_true", help="기계 판독용 출력")
    args = parser.parse_args(argv)
    try:
        cases = load_rows(CASES)
        if not cases:
            parser.error("시나리오 파일이 비어 있습니다.")
        ids = args.id or list(cases)
        if len(set(ids)) != len(ids) or set(ids) - cases.keys():
            parser.error("알 수 없거나 중복된 ID입니다.")
        selected = {key: cases[key] for key in ids}
        if args.list:
            if args.json:
                print(json.dumps(list(selected.values()), ensure_ascii=False))
            else:
                for key, case in selected.items():
                    print(key, case["prompt"])
            return 0
        if args.text:
            if len(ids) != 1:
                parser.error("--text는 --id 한 개가 필요합니다.")
            answers = {ids[0]: {"response": args.text.read_text(encoding="utf-8-sig")}}
        else:
            answers = load_rows(args.responses, cases)
        report = evaluate(selected, answers)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    counts = report["summary"]
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        if counts["examples"]:
            print("작성 예시 포함 · 실제 모델 성능 자료로 사용할 수 없습니다.")
        for item in report["results"]:
            print(item["id"], item["status"], " / ".join(item["issues"]))
            if item["status"] != "missing":
                print("  사람 검토 ·", item["review"])
        print("대상 {total}건 · 자동 조건 충족 {passed}건 · 확인 필요 {flagged}건 · 미제출 {missing}건 · 정성 검토 대상 {review}건".format(**counts))
    return int(bool(counts["flagged"] or counts["missing"]))


if __name__ == "__main__":
    sys.exit(main())
