#!/usr/bin/env python3
"""제공한 검색 통계와 AI 답변 관측을 로컬에서 계산한다. 네트워크 요청은 하지 않는다."""
import argparse
import csv
from datetime import datetime
from fractions import Fraction
import json
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import parse_qs, unquote, urlsplit


COLUMNS = ("target_url", "period", "service", "question", "device", "login",
           "status", "shown", "source_urls")
OPTIONAL = ("observed_at", "match")
CONDITIONS = ("target_url", "service", "question", "device", "login")
NOTICE = "제공한 표본과 관측 조건에 한정한 값입니다. 순위, 전체 인용 확률이나 편집 효과를 입증하지 않습니다."


def _counts(*values):
    if any(type(n) is not int or n < 0 for n in values):
        raise ValueError("모든 건수는 0 이상의 정수로 입력하세요.")


def _percent(numerator, denominator):
    return Fraction(100 * numerator, denominator) if denominator else None


def _round(value):
    return None if value is None else float(round(value, 2))


def _rate(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "percent": _round(_percent(numerator, denominator))}


def geo(attempts, failures, shown, cited):
    _counts(attempts, failures, shown, cited)
    valid = attempts - failures
    if failures > attempts or not cited <= shown <= valid:
        raise ValueError("직접 인용 ≤ 답변 표시 ≤ 유효 관측(전체 시도 − 측정 실패)을 확인하세요.")
    return {
        "attempts": attempts, "failures": failures, "valid": valid,
        "shown": shown, "cited": cited,
        "failure_rate": _rate(failures, attempts),
        "valid_rate": _rate(cited, valid),
        "shown_rate": _rate(cited, shown),
    }


def seo(impressions, visits):
    _counts(impressions, visits)
    if visits > impressions:
        raise ValueError("유입 수가 노출 수를 초과합니다. 기간·검색면·기기·집계 단위를 확인하세요.")
    return {"impressions": impressions, "visits": visits, "visit_rate": _rate(visits, impressions)}


def _changes(before, after):
    if before is None or after is None:
        return None
    result = {}
    for key in ("valid", "shown"):
        a = _percent(before["cited"], before[key])
        b = _percent(after["cited"], after[key])
        result[key] = _round(b - a) if a is not None and b is not None else None
    return result


def post_url(text):
    """Return a canonical post URL or None for another page. Never follow links."""
    if not text or re.search(r"\s|[\x00-\x1f\\]", text):
        raise ValueError("주소 형식을 확인하세요.")
    parts = urlsplit(text)
    if (parts.scheme not in ("http", "https") or not parts.hostname
            or parts.username is not None or parts.port is not None):
        raise ValueError("로그인 정보나 포트 없는 전체 웹 주소를 입력하세요.")
    if parts.hostname not in ("blog.naver.com", "m.blog.naver.com"):
        return None
    path = unquote(parts.path).rstrip("/")
    if path in ("/PostView.naver", "/PostView.nhn"):
        query = parse_qs(parts.query, keep_blank_values=True)
        if any(len(query.get(key, [])) != 1 for key in ("blogId", "logNo")):
            raise ValueError("blogId와 logNo가 각각 한 번 필요합니다.")
        name, number = query["blogId"][0], query["logNo"][0]
    else:
        match = re.fullmatch(r"/([^/]+)/([0-9]+)", path)
        if not match:
            return None
        name, number = match.groups()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name) or not re.fullmatch(r"[1-9][0-9]*", number):
        raise ValueError("블로그 ID와 글 번호를 확인하세요.")
    return f"https://blog.naver.com/{name.lower()}/{number}"


def _observation(raw):
    if None in raw or None in raw.values():
        raise ValueError("열 개수가 헤더와 다릅니다.")
    row = {key: unicodedata.normalize("NFC", value.strip()) for key, value in raw.items()}
    if any(re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", value) for value in row.values()):
        raise ValueError("지원하지 않는 제어 문자가 있습니다.")
    missing = [key for key in CONDITIONS if not row[key]]
    if missing:
        raise ValueError("필수 값 누락 " + ", ".join(missing))
    target = post_url(row["target_url"])
    if target is None:
        raise ValueError("target_url에 네이버 블로그 개별 글 주소가 필요합니다.")
    row["target_url"] = target
    for key, choices in (("period", ("before", "after")), ("device", ("pc", "mobile")),
                         ("login", ("in", "out")), ("status", ("ok", "error"))):
        if row[key] not in choices:
            raise ValueError(f"{key} 값은 {' 또는 '.join(choices)} 중 하나여야 합니다.")
    failed = row["status"] == "error"
    if failed and row["shown"]:
        raise ValueError("측정 실패 시 shown을 비워 두세요.")
    if not failed and row["shown"] not in ("0", "1"):
        raise ValueError("정상 관측에는 shown 값 0 또는 1이 필요합니다.")
    shown = row["shown"] == "1"
    links = row["source_urls"]
    if links and not shown:
        raise ValueError("답변이 표시되지 않은 관측에 출처 링크가 있습니다.")
    linked = {post_url(url.strip()) for url in links.split("|")} if links else set()
    cited = target in linked
    match = row.get("match") or "unknown"
    if match not in ("yes", "no", "unknown") or (not cited and match != "unknown"):
        raise ValueError("직접 연결된 글만 match를 yes/no/unknown으로 검토하세요.")
    stamp = None
    if "observed_at" in row:
        value = row["observed_at"]
        instant = re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.(\d{1,6}))?)?"
            r"(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)", value, re.ASCII)
        if not instant:
            raise ValueError("observed_at에 시간대 포함 ISO 8601 일시가 필요합니다.")
        if instant[1]:  # Python 3.9 accepts fractional seconds of length 3 or 6 only.
            value = value[:instant.start(1)] + instant[1].ljust(6, "0") + value[instant.end(1):]
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("observed_at 날짜 또는 시각을 확인하세요.") from None
    key = tuple(row[field] for field in CONDITIONS)
    return key, row["period"], (1, int(failed), int(shown), int(cited)), stamp, match


def ledger(stream):
    """Pair only the same post, question, service, device and sign-in state."""
    reader = csv.DictReader(stream, strict=True)
    headers = reader.fieldnames or []
    if len(headers) != len(set(headers)) or not set(COLUMNS) <= set(headers) <= set(COLUMNS + OPTIONAL):
        raise ValueError("CSV 헤더를 확인하세요. " + ",".join(COLUMNS))
    groups, ranges = {}, {}
    for raw in reader:
        try:
            key, period, observation, stamp, match = _observation(raw)
        except ValueError as error:
            raise ValueError(f"CSV {reader.line_num}행 오류. {error}") from None
        totals = groups.setdefault(key, {}).setdefault(period, {
            "counts": [0, 0, 0, 0], "match": {"yes": 0, "no": 0, "unknown": 0},
        })
        for i, value in enumerate(observation):
            totals["counts"][i] += value
        if observation[-1]:
            totals["match"][match] += 1
        if stamp:
            post = ranges.setdefault(key[0], {})
            start, end = post.get(period, (stamp, stamp))
            post[period] = (min(start, stamp), max(end, stamp))
            if len(post) == 2 and post["before"][1] >= post["after"][0]:
                raise ValueError(f"CSV {reader.line_num}행에서 게시글 전후 기간이 겹치거나 순서가 바뀌었습니다.")
    if not groups:
        raise ValueError("관측 행이 한 건 이상 필요합니다.")
    result = []
    for key, periods in sorted(groups.items()):
        row = dict(zip(CONDITIONS, key))
        for period in ("before", "after"):
            if period not in periods:
                row[period] = None
                continue
            row[period] = geo(*periods[period]["counts"])
            if "match" in headers:
                row[period]["match"] = periods[period]["match"]
            if key[0] in ranges:
                span = ranges[key[0]][period]
                row[period]["post_period"] = [stamp.isoformat() for stamp in span]
        row["change_pp"] = _changes(row["before"], row["after"])
        result.append(row)
    return {"groups": result}


def _text(rate):
    value = rate["percent"]
    label = "산출 불가" if value is None else f"{value:g}%"
    return f"{rate['numerator']}/{rate['denominator']} = {label}"


def _summary(row):
    return (f"유효 관측 기준 {_text(row['valid_rate'])} · 답변 표시 기준 {_text(row['shown_rate'])}"
            f" · 측정 실패 {_text(row['failure_rate'])}")


def _delta(value):
    return "산출 불가" if value is None else f"{value:+g}%p"


def display(report):
    if report["mode"] == "seo":
        print("검색 유입률", _text(report["visit_rate"]))
    elif report["mode"] == "geo":
        print(_summary(report))
    else:
        for row in report["groups"]:
            print(" · ".join(row[key] for key in CONDITIONS))
            for period, label in (("before", "변경 전"), ("after", "변경 후")):
                result = row[period]
                if result is None:
                    print(label, "관측 없음")
                    continue
                print(label, _summary(result))
                if "post_period" in result:
                    print("  게시글 관측 범위", " ~ ".join(result["post_period"]))
                if "match" in result:
                    counts = result["match"]
                    print(f"  내용 일치 {counts['yes']}건 · 불일치 {counts['no']}건 · 미확인 {counts['unknown']}건")
            diff = row["change_pp"]
            if diff is None:
                print("동일 조건의 전후 자료가 없어 비교할 수 없습니다.")
            else:
                print(f"전후 변화 · 유효 관측 {_delta(diff['valid'])} · 답변 표시 {_delta(diff['shown'])}")
    print(NOTICE)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--csv", type=Path, help="UTF-8 관측 원장을 읽습니다.")
    parser.add_argument("--json", action="store_true", help="JSON으로 출력합니다.")
    inputs = {"geo": ("attempts", "failures", "shown", "cited"), "seo": ("impressions", "visits")}
    for mode, keys in inputs.items():
        group = parser.add_argument_group(mode.upper())
        for key in keys:
            group.add_argument("--" + key, type=int)
    args = parser.parse_args(argv)
    provided = [mode for mode, keys in inputs.items() if any(getattr(args, key) is not None for key in keys)]
    try:
        if len(provided) + int(args.csv is not None) != 1:
            raise ValueError("GEO 건수, SEO 건수, CSV 중 하나만 입력하세요.")
        if args.csv is not None:
            mode = "csv"
            with args.csv.open("r", encoding="utf-8-sig", newline="") as stream:
                result = ledger(stream)
        else:
            mode, = provided
            values = {key: getattr(args, key) for key in inputs[mode]}
            missing = ["--" + key for key, value in values.items() if value is None]
            if missing:
                raise ValueError("누락된 건수 " + ", ".join(missing))
            result = (geo if mode == "geo" else seo)(**values)
    except (OSError, UnicodeError, csv.Error):
        parser.error("UTF-8 CSV 파일과 쉼표·따옴표 형식을 확인하세요.")
    except ValueError as error:
        parser.error(str(error))
    report = {"mode": mode, **result, "notice": NOTICE}
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        display(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
