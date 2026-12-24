#!/usr/bin/env python3
"""AI 답변에 내 블로그 글이 걸린 비율과 검색 유입률을 계산합니다. 인터넷에 접속하지 않습니다."""
import argparse
import codecs
from collections import namedtuple
import csv
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from io import StringIO
from itertools import islice
import json
import os
from pathlib import Path
import re
import shutil
import sys
import unicodedata
from urllib.parse import parse_qs, parse_qsl, unquote, urlsplit


# The record table in its fixed order: name in the output, name in the file.
COLUMNS = {
    "observed_at": "일시", "target_url": "글 주소", "period": "기간", "service": "서비스",
    "question": "질문", "device": "기기", "login": "로그인", "status": "정상·실패",
    "shown": "답변 표시", "source_urls": "출처 주소", "match": "내용 일치",
}
# Names in the table of v0.3.0. One of its columns holds the device and the sign-in state together.
OLD_NAMES = {
    "목표 글 URL": "target_url", "서비스·검색면": "service", "기기·로그인": "device_login",
    "출처 URL": "source_urls", "원문 일치": "match",
}
CONDITIONS = ("target_url", "service", "question", "device", "login")
PERIODS = ("before", "after", "single")
SMALL = 30  # Below this many valid checks the report says how much one check moves the rate.
UNSET = "미기록"
KOREA = timezone(timedelta(hours=9))

SHOWN_RATE = "AI 답변이 나왔을 때 내 글이 걸린 비율(표시 기준)"
VALID_RATE = "확인할 때마다 내 글이 걸린 비율(유효 기준)"
NOTICE = "적어 준 기록에서만 나온 값입니다. 검색 순위, 전체 인용 확률, 글을 고친 효과를 증명하지 않습니다."
SAVE_AS = "엑셀에서 [다른 이름으로 저장]을 눌러 'CSV UTF-8(쉼표로 분리)'로 저장한 파일을 넣어 주세요."


def python_name():
    """The word that starts Python on this computer. Python from python.org brings py to Windows."""
    if os.name != "nt":
        return "python3"
    return "py -3" if shutil.which("py") else "python"


START = python_name() + " measure.py"
HOW_TO = (f"기록 파일은 이렇게 계산합니다: {START} 기록.csv\n"
          "파일 이름에 띄어쓰기가 있으면 큰따옴표로 감싸 주세요.")

Check = namedtuple("Check", "row post service question device login period failed shown cited match "
                            "moment unread flags")


# ---- Counts and rates -------------------------------------------------------------------------

def _counts(*values):
    if any(type(n) is not int or n < 0 for n in values):
        raise ValueError("횟수는 모두 0 이상의 정수로 적어 주세요.")


def _percent(numerator, denominator):
    return Fraction(100 * numerator, denominator) if denominator else None


def _round(value):
    """Round a half away from zero, as Excel and evaluate.py do."""
    if value is None:
        return None
    hundredths = int(abs(value) * 100 + Fraction(1, 2))
    return float(Fraction(hundredths if value > 0 else -hundredths, 100))


def _rate(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "percent": _round(_percent(numerator, denominator))}


def geo(attempts, failures, shown, cited):
    _counts(attempts, failures, shown, cited)
    valid = attempts - failures
    if failures > attempts or not cited <= shown <= valid:
        raise ValueError("횟수의 앞뒤가 맞지 않습니다. 실패 횟수는 확인 횟수보다 많을 수 없습니다. "
                         "내 글이 걸린 횟수, AI 답변이 나온 횟수, 실패를 뺀 확인 횟수는 이 순서로 커지거나 같아야 합니다.")
    return {
        "attempts": attempts, "failures": failures, "valid": valid,
        "shown": shown, "cited": cited,
        "failure_rate": _rate(failures, attempts),
        "valid_rate": _rate(cited, valid),
        "shown_rate": _rate(cited, shown),
        "one_check_pp": _round(_percent(1, valid)) if valid < SMALL else None,
    }


def seo(impressions, visits):
    _counts(impressions, visits)
    if visits > impressions:
        raise ValueError("유입 수가 노출 수보다 많습니다. 두 숫자의 기간, 검색 화면, 기기가 같은지 확인해 주세요.")
    return {"impressions": impressions, "visits": visits, "visit_rate": _rate(visits, impressions)}


def _changes(before, after):
    """Percentage points between two results. Subtract exact fractions first and round last."""
    if before is None or after is None:
        return None
    result = {}
    for key in ("valid", "shown"):
        a = _percent(before["cited"], before[key])
        b = _percent(after["cited"], after[key])
        result[key] = _round(b - a) if a is not None and b is not None else None
    return result


def _alone(pairs):
    """Average the changes of single conditions, and say which totals are touched by other numbers of checks.

    A question that was checked more often after the edit pulls the total towards its own rate. The
    total can then rise although no question has risen.
    """
    mean, uneven = {}, {}
    for key in ("valid", "shown"):
        before, after = (sum(pair[period][key] for pair in pairs) for period in ("before", "after"))
        uneven[key] = any(pair["before"][key] * after != pair["after"][key] * before for pair in pairs)
        changes = [_percent(pair["after"]["cited"], pair["after"][key])
                   - _percent(pair["before"]["cited"], pair["before"][key])
                   for pair in pairs if pair["before"][key] and pair["after"][key]]
        mean[key] = _round(sum(changes) / len(changes)) if changes else None
    return {"mean_change_pp": mean if pairs else None, "uneven_counts": uneven if pairs else None}


# ---- Addresses --------------------------------------------------------------------------------

BLOG_HOSTS = ("blog.naver.com", "m.blog.naver.com")
SHORT_HOSTS = ("naver.me", "me2.do", "m.site.naver.com", "bit.ly", "t.co", "tinyurl.com", "han.gl",
               "url.kr", "vo.la", "buly.kr", "goo.gl", "g.co", "share.google", "search.app", "kko.to")
HOME_HOSTS = ("in.naver.com", "m.in.naver.com")  # Pages of a Naver influencer.
# Links that only count a click and pass the reader on: Naver services and the result links of Google.
HOPS = re.compile(r"(?:cr\d*|cc|adcr|ader|link|l|url)\.(?:[\w-]+\.)?naver\.com/"
                  r"|(?:m\.)?search\.naver\.com/p/|openapi\.naver\.com/l\b"
                  r"|google\.(?:com|co\.kr)/url\b", re.I)
# Addresses of these hosts can lead to the post, also when they stand inside another address.
INNER = re.compile(r"blog\.naver\.com/.*", re.I)
HOST = r"(?<![a-z0-9_.-])(?:www\.)?(?:{})".format("|".join(map(re.escape, BLOG_HOSTS + SHORT_HOSTS + HOME_HOSTS)))
NESTED = re.compile(HOST + "/", re.I)
# Spaces and bars part addresses. A comma can belong to one, so it parts only in front of the next. A
# second https:// begins another address, except behind a mark that makes it a part of the first. The same
# marks count when they are written as %20, %2C or %3D, but not a closing bracket (%29) or a Korean letter.
GAPS = re.compile(r"[|｜\s]+|[,;，、](?=(?:[\w-]+\.)+[a-z]{2,}/)"
                  r"|(?<![/=?&#+])(?<!%0[9ad])(?<!%2[036bcf])(?<!%3[df])(?=https?://)", re.I)
MARKS = re.compile(r"[\W_]*(?:\d{1,2}[.)][\W_]*)?")  # A bracket, a dash or the number of a list.
ADDRESS = re.compile(r"https?://.|(?:[\w-]+\.)+[a-z]{2,}(?:[/?#:]|$)", re.I)
BEGINS = re.compile(rf"https?://|{HOST}(?![\w.-])", re.I)  # An address behind a title that touches it.
DOUBTS = {
    "short": "짧은 주소라서 어느 글인지 알 수 없습니다.",
    "influencer": "인플루언서 홈 주소라서 어느 블로그 글인지 알 수 없습니다.",
    "hop": "다른 곳으로 넘겨 주는 중간 주소라서 어느 글인지 알 수 없습니다.",
    "inside": "다른 주소 안에 블로그로 가는 주소가 들어 있어 내 글로 이어지는지 알 수 없습니다.",
    "number": "글 번호를 읽을 수 없는 블로그 주소입니다.",
    "broken": "주소 모양이 올바르지 않습니다.",
    "words": "주소 없이 글자만 적혀 있습니다.",
}
OPEN_IT = "출처를 직접 열어 보고, 내 글이면 출처 주소 칸에 내 글 주소를 적은 뒤 다시 계산하세요. 내 글이 아니면 그대로 두어도 됩니다."
COPY_ADDRESS = "글을 열어 주소창에 나온 주소를 적어 주세요. 예: https://blog.naver.com/내아이디/글번호"


def _post(parts):
    """Read the blog ID and the post number from every form of a blog address that names both."""
    path, _, more = unquote(parts.path).partition("?")
    folders = [name for name in path.split("/") if name]
    query = {}
    for name, values in parse_qs(parts.query + "&" + more).items():
        query.setdefault(name.lower(), set()).update(values)
    # Two different values for one name do not name a post.
    query = {name: values.pop() for name, values in query.items() if len(values) == 1}
    blog, number = folders if len(folders) == 2 else ("".join(folders[:1]), "")
    if folders and re.search(r"\.(?:naver|nhn)$", folders[-1], re.I):  # PostView, PostList and others
        blog, number = query.get("blogid", ""), query.get("logno", "")
    elif len(folders) == 1 and query.get("redirect", "").lower() == "log":
        number = query.get("logno", "")
    blog = blog.lower() if re.fullmatch(r"[A-Za-z0-9_-]+", blog) else None
    return blog, number if blog and re.fullmatch(r"[1-9][0-9]*", number) else None


def locate(text):
    """Name the post behind an address as (blog, number, doubt). Never open the link.

    A doubt is the reason why an address may lead to a post that it does not name. Pages that
    cannot lead to one, such as other sites, have neither a post nor a doubt.
    """
    address = text if re.match(r"https?://", text, re.I) else "https://" + text
    try:
        parts = urlsplit(address.replace("&amp;", "&"))
        host = re.sub(r"^www\.|\.$", "", parts.hostname or "")
        odd = parts.username is not None or parts.port not in (None, 80, 443)
    except ValueError:
        return None, None, "broken"
    values = [unquote(parts.path), unquote(parts.fragment),
              *(text for pair in parse_qsl(parts.query, keep_blank_values=True) for text in pair)]
    nested = any(map(NESTED.search, values))
    if host in BLOG_HOSTS:
        blog, number = _post(parts)
        if odd:
            return blog, None, "broken"
        return (None, None, "inside") if nested and not number else (blog, number, None if number else "number")
    if host in SHORT_HOSTS:
        return None, None, "short"
    if host in HOME_HOSTS:
        return None, None, "influencer"
    if host.endswith(".blog.me"):  # The old address of a blog.
        return None, None, "number"
    inner = {_post(urlsplit("https://" + found[0])) for found in map(INNER.search, values) if found}
    hop = HOPS.match(host + parts.path)
    if len(inner) == 1:
        blog, number = inner.pop()
        return blog, number, None if hop and number else "inside"
    return None, None, "hop" if hop else "inside" if inner or nested else None


def _addresses(cell):
    """Split a cell into addresses. Words beside an address are its title, not another source."""
    found = []
    for piece in GAPS.split(cell):
        piece = piece[MARKS.match(piece).end():]
        begin = BEGINS.search(piece)
        if begin and not ADDRESS.match(piece[:begin.start()]):
            piece = piece[begin.start():]
        piece = piece.rstrip(">)]}\"'”’.,;，、!！」』》〉】")
        if ADDRESS.match(piece):
            found.append(piece)
    return list(dict.fromkeys(found))


# ---- Reading a table --------------------------------------------------------------------------

def _key(text):
    """Compare names and answers without spaces, middle dots, slashes, width and letter case."""
    text = unicodedata.normalize("NFKC", text.replace("ㆍ", ""))
    return re.sub(r"[\s·・•‧∙⋅/_-]+", "", text).casefold()


def _words(**answers):
    return {_key(word): answer for answer, words in answers.items() for word in words.split("|")}


NAMES = {_key(name): field for name, field in
         [*((name, field) for field, name in COLUMNS.items()), *((field, field) for field in COLUMNS),
          *OLD_NAMES.items()]}
WORDS = {
    "period": _words(before="전|이전|수정 전|변경 전|before", after="후|이후|수정 후|변경 후|after"),
    "device": _words(pc="PC|컴퓨터|데스크톱|데스크탑|노트북", mobile="모바일|휴대폰|핸드폰|스마트폰|mobile"),
    "login": _words(**{"in": "로그인|in", "out": "로그아웃|비로그인|out"}),
    "status": _words(ok="정상|성공|ok", error="실패|오류|에러|error"),
    "shown": _words(yes="예|네|O|ㅇ|○|1|TRUE|있음|표시", no="아니오|아니요|X|×|0|FALSE|없음|미표시"),
    "match": _words(yes="예|네|O|ㅇ|○|1|TRUE|yes|일치", no="아니오|아니요|X|×|0|FALSE|no|불일치",
                    unknown="모름|미확인|?|unknown"),
}
CHOICES = {
    "period": "'전' 또는 '후'로 고치거나, 비교하지 않으면 비워 주세요.",
    "device": "'PC' 또는 '모바일'로 고쳐 주세요.",
    "login": "'로그인' 또는 '로그아웃'으로 고쳐 주세요.",
    "status": "'정상' 또는 '실패'로 고쳐 주세요.",
    "shown": "'예' 또는 '아니오'로 고쳐 주세요.",
    "match": "'예', '아니오', '모름' 중 하나로 고쳐 주세요.",
}
NO_SOURCE = {_key(word) for word in ("", "없음", "출처 없음", "해당 없음", "X", "none", "N/A")}
STAMP = re.compile(
    r"((?:19|20)\d\d) ?[-./년] ?(\d{1,2}) ?[-./월] ?(\d{1,2})(?: ?[.일])?"
    r"(?:[ T](?:(오전|오후|AM|PM) ?)?(\d{1,2}):(\d\d)(?::(\d\d)(?:\.(\d{1,6}))?)?(?: ?(AM|PM))?"
    r" ?(?:(Z)|([+-])(\d\d):(\d\d))?)?", re.ASCII | re.I)


def _clean(cell):
    """Tidy one cell. Excel and web pages leave line breaks, double spaces and invisible marks."""
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", cell):
        raise ValueError("화면에 보이지 않는 문자가 섞여 있습니다. 이 행의 내용을 지우고 다시 적어 주세요.")
    visible = (mark for mark in unicodedata.normalize("NFC", cell) if unicodedata.category(mark) != "Cf")
    return " ".join("".join(visible).split())


def _shorten(text, limit=60):
    return text if len(text) <= limit else text[:limit] + "…"


def decode(data):
    """Excel saves CSV as UTF-8 with a mark or as CP949, and Unicode text as UTF-16 with a mark."""
    if data.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")):
        raise ValueError("엑셀 파일은 바로 읽지 못합니다. " + SAVE_AS)
    wide = data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    for encoding in ("utf-16",) if wide else ("utf-8-sig", "cp949"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise ValueError("글자를 읽지 못했습니다. " + SAVE_AS)


def _records(text, mark):
    return csv.reader(StringIO(text, newline=""), delimiter=mark, skipinitialspace=True, strict=True)


def _layout(text):
    """Find the separator and the header row. A title or empty rows may stand above the header."""
    best = 0, ",", 0
    for mark in ",\t;":
        try:
            for index, record in enumerate(islice(_records(text, mark), 20)):
                known = sum(_key(cell) in NAMES for cell in record)
                if known > best[0]:
                    best = known, mark, index
                if known > 2:
                    break
        except csv.Error:
            pass  # The reader below reports broken quotes with their row.
    return best[1:]


def _read(text):
    """Return the header and the rows under it, numbered as Excel numbers them."""
    mark, top = _layout(text)
    rows = []
    try:
        for record in _records(text, mark):
            rows.append(record)
    except csv.Error as error:
        if "field limit" in str(error):
            raise ValueError(f"{len(rows) + 1}행의 한 칸에 글이 너무 많습니다(13만 자 넘음). 질문이나 주소만 남겨 주세요.") from None
        raise ValueError(f"{len(rows) + 1}행의 큰따옴표가 맞지 않습니다. 엑셀에서 파일을 열어 다시 저장해 주세요.") from None
    return rows[top] if rows else [], list(enumerate(rows, 1))[top + 1:]


def _columns(header):
    """Find the place of every known column and stop when a needed one is missing or doubled."""
    places = {}
    for index, name in enumerate(header):
        field = NAMES.get(_key(name))
        if field:
            places.setdefault(field, []).append(index)
    halves = places.get("device", []) + places.get("login", [])
    for found in [*places.values(), places["device_login"] + halves if "device_login" in places else []]:
        if len(found) > 1:
            names = ", ".join(_shorten(header[index].strip()) for index in found)
            raise ValueError(f"같은 내용의 열이 여러 개 있습니다: {names}. 하나만 남겨 주세요.")
    needed = {"target_url": "글 주소", "service": "서비스", "question": "질문",
              "shown": "답변 표시(또는 정상·실패)", "source_urls": "출처 주소"}
    missing = [name for field, name in needed.items()
               if field not in places and not (field == "shown" and "status" in places)]
    if missing:
        raise ValueError(f"꼭 필요한 열이 없습니다: {', '.join(missing)}. 첫 줄에 이 이름을 그대로 적어 주세요.")
    return {field: found[0] for field, found in places.items()}


# ---- One row, one check -----------------------------------------------------------------------

FLAGS = {
    "blank": ("답변 표시가 비어 있어 AI 답변이 안 나온 것으로 셌습니다.", "답변이 나왔다면 '예'라고 적고 다시 계산하세요."),
    "failed": ("'실패'로 적혀 있어 확인 실패로 셌습니다.", "화면은 열렸는데 AI 답변만 없었다면 '정상'으로 고치고 다시 계산하세요."),
    "match": ("내 글 주소가 없는 행이라 내용 일치는 세지 않았습니다.", "내 글이 걸렸던 행이면 출처 주소를 확인하세요."),
    "date": ("일시를 읽지 못해 전후 순서를 확인할 때 뺐습니다.", "2026-12-24 15:05처럼 연도까지 적으면 함께 확인합니다."),
}


def _answer(field, text):
    """Translate a Korean or English answer. An empty cell or a dash stays empty."""
    key = _key(text)
    if key and key not in WORDS[field]:
        raise ValueError(f"{COLUMNS[field]} 칸의 '{_shorten(text)}' → {CHOICES[field]}")
    return WORDS[field].get(key, "")


def _condition(cells):
    """Read device and sign-in state from two cells, or from one old cell such as 모바일·로그아웃."""
    both = _key(re.sub(r"[,()+]", " ", cells["device_login"]))
    if not both:
        return _answer("device", cells["device"]) or UNSET, _answer("login", cells["login"]) or UNSET
    for device, code in {**WORDS["device"], "": UNSET}.items():
        for login, state in {**WORDS["login"], "": UNSET}.items():
            if both in (device + login, login + device):
                return code, state
    raise ValueError(f"기기·로그인 칸의 '{_shorten(cells['device_login'])}' → '모바일·로그아웃'처럼 고쳐 주세요.")


def _moment(text):
    """Read a date as its first and last possible instant. A day without a time covers all of it.

    Unknown wording gives None and an impossible date is an error. No zone means Korean time.
    """
    found = STAMP.fullmatch(text)
    if not found:
        return None
    year, month, day, half, hour, minute, second, part, late_half, utc, sign, hours, minutes = found.groups()
    half = (half or late_half or "").upper()
    try:
        start = datetime(int(year), int(month), int(day), tzinfo=KOREA)
        if hour is None:
            return start, start + timedelta(days=1, microseconds=-1)
        hour = int(hour)
        if (half and hour > 12) or int(hours or 0) > 23 or int(minutes or 0) > 59:
            raise ValueError
        if half:
            hour = hour % 12 + (12 if half in ("오후", "PM") else 0)
        zone = timezone.utc if utc else KOREA
        if sign:
            zone = timezone(int(sign + "1") * timedelta(hours=int(hours), minutes=int(minutes)))
        moment = start.replace(hour=hour, minute=int(minute), second=int(second or 0),
                               microsecond=int((part or "0").ljust(6, "0")), tzinfo=zone)
    except ValueError:
        raise ValueError(f"일시 칸의 '{text}': 없는 날짜나 시각입니다. 2026-12-24 15:05처럼 고쳐 주세요.") from None
    return moment, moment


def _target(cell):
    """Return the one post that a row is about. Guessing here would count the wrong post."""
    found = {locate(address) for address in _addresses(cell)}
    if len(found) > 1:
        raise ValueError("글 주소 칸에 주소가 여러 개 있습니다. 한 행에는 글 하나만 적어 주세요.")
    blog, number, doubt = found.pop() if found else (None, None, None)
    if doubt or not number:
        reason = DOUBTS[doubt] if doubt else "네이버 블로그 글 주소가 아닙니다."
        raise ValueError(f"글 주소 칸의 '{_shorten(cell)}': {reason} {COPY_ADDRESS}")
    return blog, number


def _sources(cell, addresses, target):
    """Say whether an answer links the post, and list addresses that may do so without showing it."""
    unread = []
    for address in addresses:
        blog, number, doubt = locate(address)
        if not doubt and (blog, number) == target:
            return True, []  # One answer counts once, however often it links the post.
        if doubt and blog in (None, target[0]) and number in (None, target[1]):
            unread.append((address, doubt))
    if not addresses and _key(cell) not in NO_SOURCE:
        unread.append((cell, "words"))
    return False, unread


def _check(row, cells):
    """Turn one row into one check, or say which cell has to be corrected."""
    if not any(_key(cell) for field, cell in cells.items() if field != "source_urls"):
        # Excel spreads several pasted links over the rows below. Filling these rows would add checks.
        raise ValueError("출처 주소만 적혀 있습니다. 윗줄과 같은 답변의 출처라면 윗줄의 출처 주소 칸으로 옮겨 주세요.")
    for field in ("target_url", "service", "question"):
        if not _key(cells[field]):
            raise ValueError(f"{COLUMNS[field]} 칸이 비어 있습니다. 윗줄과 같아도 행마다 적어 주세요.")
    target = _target(cells["target_url"])
    period, (device, login) = _answer("period", cells["period"]) or "single", _condition(cells)
    status, answer = _answer("status", cells["status"]), _answer("shown", cells["shown"])
    match, moment = _answer("match", cells["match"]), _moment(cells["observed_at"])
    addresses = _addresses(cells["source_urls"])
    if not status and not answer:
        raise ValueError("정상·실패 칸과 답변 표시 칸이 모두 비어 있습니다. 둘 중 하나는 적어 주세요.")
    failed = status == "error"
    if failed and (answer == "yes" or addresses):
        raise ValueError("'실패'인데 답변 표시나 출처 주소가 적혀 있습니다. 답변을 봤으면 '정상'으로 고치고, 못 봤으면 두 칸을 비워 주세요.")
    if answer == "no" and addresses:
        raise ValueError("답변 표시는 '아니오'인데 출처 주소가 있습니다. 답변이 나왔으면 '예'로 고치고, 아니면 출처 주소를 지워 주세요.")
    shown = answer == "yes" or bool(addresses)  # A listed source proves that an answer appeared.
    cited, unread = _sources(cells["source_urls"], addresses, target) if shown else (False, [])
    flags = {name for name, found in {
        "blank": not failed and not answer and not shown,
        "failed": failed and answer == "no",
        "match": match in ("yes", "no") and not cited and not unread,
        "date": _key(cells["observed_at"]) and not moment,
    }.items() if found}
    return Check(row, "https://blog.naver.com/{}/{}".format(*target), cells["service"], cells["question"],
                 device, login, period, failed, shown, cited, match or "unknown", moment, unread, flags)


# ---- Counting the record ----------------------------------------------------------------------

def _by(checks, *names):
    """Group checks by some of their fields and keep the order of the file."""
    groups = {}
    for check in checks:
        groups.setdefault(tuple(getattr(check, name) for name in names), []).append(check)
    return groups


def _iso(moment):
    """Write a day without a time as a day."""
    return (moment[0] if moment[0] == moment[1] else moment[0].date()).isoformat()


def _spans(checks):
    """First and last date of every post and period. The period before the edit has to come first."""
    spans, problems = {}, []
    for (post,), own in _by([check for check in checks if check.moment], "post").items():
        dated = _by(own, "period")
        for (period,), found in dated.items():
            spans[post, period] = [_iso(min((c.moment for c in found), key=lambda moment: moment[0])),
                                   _iso(max((c.moment for c in found), key=lambda moment: moment[1]))]
        if ("before",) in dated and ("after",) in dated:
            late = max(dated["before",], key=lambda check: check.moment[0])
            early = min(dated["after",], key=lambda check: check.moment[1])
            if late.moment[0] >= early.moment[1]:
                problems.append(f"{late.row}행과 {early.row}행: '전'의 일시가 '후'의 일시보다 늦거나 같습니다. "
                                "기간 칸이나 일시 칸을 고쳐 주세요.")
    return spans, problems


def _results(checks, spans, matched):
    """One result for each period that has rows, None for the others."""
    results = dict.fromkeys(PERIODS)
    for (period,), own in _by(checks, "period").items():
        result = geo(len(own), sum(c.failed for c in own), sum(c.shown for c in own), sum(c.cited for c in own))
        if matched:
            result["match"] = {answer: sum(c.cited and c.match == answer for c in own)
                               for answer in ("yes", "no", "unknown")}
        if (own[0].post, period) in spans:
            result["post_period"] = spans[own[0].post, period]
        results[period] = result
    return results


def _comparison(checks):
    """Compare equal conditions only: those with a valid check both before and after the edit."""
    groups = _by([check for check in checks if check.period != "single"], "question", "device", "login")
    valid = {key: {check.period for check in own if not check.failed} for key, own in groups.items()}
    both = [own for key, own in groups.items() if len(valid[key]) == 2]
    results = _results([check for own in both for check in own], {}, False)
    left_out = [dict(zip(CONDITIONS[2:], key), valid_in=min(periods, default=None))
                for key, periods in valid.items() if len(periods) < 2]
    compared = {period: {name: results[period][name] for name in ("cited", "shown", "valid")}
                for period in ("before", "after")} if both else {}
    return {"change_pp": _changes(results["before"], results["after"]),
            **_alone([_results(own, {}, False) for own in both]),
            "compared": {"conditions": len(groups) - len(left_out), **compared}, "left_out": left_out}


def _questions(checks):
    result = []
    for (question,), own in _by(checks, "question").items():
        counts = {period: found and {name: found[name] for name in ("cited", "shown", "valid")}
                  for period, found in _results(own, {}, False).items()}
        result.append({"question": question, **counts, "unread_addresses": sum(len(c.unread) for c in own)})
    return result


def _never(item):
    """A question was checked, and no readable or unreadable address can be the post."""
    counts = [item[period] for period in PERIODS if item[period]]
    return (sum(c["valid"] for c in counts) > 0 and not item["unread_addresses"]
            and not sum(c["cited"] for c in counts))


def _posts(checks, matched):
    """Totals of one post in one service. Services are never added up."""
    result = []
    for (post, service), own in _by(checks, "post", "service").items():
        results = _results(own, _spans(own)[0], matched)
        questions = _questions(own)
        paired = results["before"] and results["after"]
        result.append({
            "target_url": post, "service": service, **results,
            **(_comparison(own) if paired else {"change_pp": None, "mean_change_pp": None, "uneven_counts": None,
                                                "compared": None, "left_out": []}),
            "unread_addresses": sum(len(check.unread) for check in own),
            "questions": questions,
            "never_cited": [item["question"] for item in questions if _never(item)],
        })
    return result


def _groups(checks, spans, matched):
    result = []
    for key, own in sorted(_by(checks, "post", "service", "question", "device", "login").items()):
        results = _results(own, spans, matched)
        result.append({**dict(zip(CONDITIONS, key)), **results,
                       "change_pp": _changes(results["before"], results["after"])})
    return result


def _row_text(rows):
    """Name rows as 2~4행, 7행."""
    runs = []
    for row in sorted(rows):
        if runs and row == runs[-1][1] + 1:
            runs[-1][1] = row
        else:
            runs.append([row, row])
    return ", ".join(f"{first}행" if first == last else f"{first}~{last}행" for first, last in runs)


def _warnings(checks, copies):
    """List what can change the result and what to do about it, with the rows of the file."""
    found = [{"rows": [check.row], "address": address, "reason": DOUBTS[doubt], "action": OPEN_IT}
             for check in checks for address, doubt in check.unread]
    found += [{"rows": rows, "reason": "내용이 똑같은 행입니다. 모두 셌습니다.",
               "action": "잘못 붙여 넣은 행이면 하나만 남기고 다시 계산하세요."}
              for rows in copies.values() if len(rows) > 1]
    for name, (reason, action) in FLAGS.items():
        rows = [check.row for check in checks if name in check.flags]
        if rows:
            found.append({"rows": rows, "reason": reason, "action": action})
    return found


def _notes(checks, unused):
    notes = []
    if unused:
        notes.append(f"계산에 쓰지 않은 열: {', '.join(unused)}")
    blank = {name: [check.row for check in checks if getattr(check, name) == UNSET] for name in ("device", "login")}
    if any(blank.values()):
        places = " · ".join(f"{COLUMNS[name]} {_row_text(rows)}" for name, rows in blank.items() if rows)
        notes.append(f"비어 있어 '{UNSET}'으로 둔 칸: {places}. 같은 조건에서 확인했는지 알 수 없습니다.")
    mixed = [check.row for own in _by(checks, "post", "service").values()
             if len({check.period for check in own}) > 1 for check in own if check.period == "single"]
    if mixed:
        notes.append(f"기간이 비어 있어 전후 변화에서 뺀 행: {_row_text(mixed)}")
    return notes


def ledger(stream):
    """Count a record per post and service, and per question with equal conditions."""
    header, rows = _read(stream.read())
    places = _columns(header)
    checks, problems, copies, services, filled = [], [], {}, {}, set()
    for number, record in rows:
        try:
            row = [_clean(cell) for cell in record]
            if not any(row):
                continue
            if any(row[len(header):]):
                raise ValueError("칸이 첫 줄의 열보다 많습니다. 쉼표가 든 질문은 큰따옴표로 감싸 주세요.")
            row += [""] * (len(header) - len(row))  # Excel can leave out empty cells at the end.
            filled.update(index for index, cell in enumerate(row) if cell)
            cells = dict.fromkeys([*COLUMNS, "device_login"], "")
            cells.update((field, row[index]) for field, index in places.items())
            check = _check(number, cells)
            # One service stays one service when only its spacing or letter case differs.
            checks.append(check._replace(service=services.setdefault(_key(check.service), check.service)))
            copies.setdefault(tuple(row), []).append(number)
        except ValueError as error:
            problems.append(f"{number}행: {error}")
    spans, disorder = _spans(checks)
    problems += disorder
    if problems:
        more = [f"그 밖에 {len(problems) - 10}개가 더 있습니다."] if len(problems) > 10 else []
        raise ValueError("\n  ".join(["기록에 고칠 곳이 있어 계산하지 않았습니다. 고친 뒤 다시 실행하세요.",
                                      *problems[:10], *more]))
    if not checks:
        raise ValueError("첫 줄 아래에 기록이 없습니다. 확인한 결과를 한 행에 하나씩 적어 주세요.")
    unused = [_shorten(_clean(name)) or "이름 없는 열" for index, name in enumerate(header)
              if _key(name) not in NAMES and (name.strip() or index in filled)]
    matched = "match" in places
    return {"groups": _groups(checks, spans, matched), "posts": _posts(checks, matched),
            "warnings": _warnings(checks, copies), "notes": _notes(checks, unused)}


# ---- Writing the report -----------------------------------------------------------------------

LABELS = {"pc": "PC", "mobile": "모바일", "in": "로그인", "out": "로그아웃"}


def _text(rate):
    value = rate["percent"]
    label = "산출 불가(나눌 횟수가 0)" if value is None else f"{value:g}%"
    if rate["numerator"] and not value:
        label = "0.01%보다 작음"
    return f"{rate['numerator']}/{rate['denominator']} = {label}"


def _delta(value):
    return "산출 불가" if value is None else f"{value:+g}%p" if value else "0%p"


def _each(item, write):
    """Join one statement for every period, for example 전 2/5 = 40% · 후 3/6 = 50%."""
    used = [period for period in PERIODS if item[period]]
    names = {"before": "전 ", "after": "후 ", "single": "기간 없음 " if len(used) > 1 else ""}
    texts = [(names[period], write(item[period])) for period in used]
    return " · ".join(name + text for name, text in texts if text)


def _day(text):
    return text if len(text) == 10 else datetime.fromisoformat(text).astimezone(KOREA).date().isoformat()


def _days(result):
    return " ~ ".join(dict.fromkeys(map(_day, result.get("post_period", ()))))


def _rate_lines(item):
    yield f"  {SHOWN_RATE}: {_each(item, lambda result: _text(result['shown_rate']))}"
    yield f"  {VALID_RATE}: {_each(item, lambda result: _text(result['valid_rate']))}"


def _count_lines(item):
    yield "  확인 횟수: " + _each(item, lambda result: f"{result['attempts']}회(그중 실패 {result['failures']}회)")
    step = _each(item, lambda result: f"{result['one_check_pp']:g}%p" if result["one_check_pp"] else "")
    if step:
        yield (f"  정상 확인이 {SMALL}회보다 적어 비율이 크게 흔들립니다. "
               f"확인 한 번이 유효 기준 비율을 움직이는 폭: {step}")


def _change_lines(post):
    if not (post["before"] or post["after"]):
        return
    if not (post["before"] and post["after"]):
        yield f"  전후 변화: '{'후' if post['before'] else '전'}' 기록이 없어 비교하지 않았습니다."
        return
    change, compared = post["change_pp"], post["compared"]
    if change:
        before, after = compared["before"], compared["after"]
        yield "  전후 변화: " + " · ".join(
            f"{name} {_delta(change[key])}({before['cited']}/{before[key]} → {after['cited']}/{after[key]})"
            for name, key in (("표시 기준", "shown"), ("유효 기준", "valid")))
        yield f"    질문·기기·로그인을 똑같이 적었고 전과 후에 모두 정상 확인한 {compared['conditions']}가지만 비교했습니다."
        uneven = post["uneven_counts"]
        means = [f"{name} {_delta(post['mean_change_pp'][key])}"
                 for name, key in (("표시 기준", "shown"), ("유효 기준", "valid")) if uneven[key]]
        if means:
            where = "위" if len(means) > 1 else "유효 기준" if uneven["valid"] else "표시 기준"
            # How often the AI answers cannot be planned. Only the checks can be evened out.
            counted, advice = (("정상 확인", "위와 많이 다르면 횟수를 맞춰 더 확인하세요.") if uneven["valid"] else
                               ("AI 답변이 나온", "유효 기준은 그대로 보셔도 됩니다."))
            yield f"    질문마다 {counted} 횟수가 전과 후에 달라서, {where}의 변화에는 그 차이도 섞여 있습니다."
            yield f"    질문마다 변화를 따로 구해 평균하면 {' · '.join(means)}입니다. {advice}"
    else:
        yield "  전후 변화: 질문·기기·로그인을 똑같이 적고 전과 후에 모두 정상 확인한 것이 없어 비교하지 않았습니다."
    where = {"before": "전에만 정상 확인", "after": "후에만 정상 확인", None: "정상 확인 없음"}
    for item in post["left_out"]:
        state = "·".join(LABELS.get(item[name], f"{COLUMNS[name]} {UNSET}") for name in ("device", "login"))
        yield f"    비교에서 뺌 · {where[item['valid_in']]}: {item['question']} ({state})"


def _total_lines(post):
    yield from _rate_lines(post)
    if post["unread_addresses"]:
        yield f"  읽지 못한 주소 {post['unread_addresses']}개는 세지 않았습니다. 그중 내 글이 있으면 실제 비율은 더 높습니다."
    yield from _change_lines(post)
    yield from _count_lines(post)
    days = _each(post, _days)
    if days:
        yield f"  확인한 날: {days}"
    matched = _each(post, lambda result: "예 {yes}, 아니오 {no}, 모름 {unknown}".format(**result["match"])
                    if result["cited"] and "match" in result else "")
    if matched:
        yield f"  내 글이 걸린 답변의 내용 일치: {matched}"


def _question_lines(post):
    for item in post["questions"]:
        total = {name: sum(item[period][name] for period in PERIODS if item[period])
                 for name in ("cited", "shown", "valid")}
        remark = ""
        if not total["cited"]:
            remark = ("읽지 못한 주소가 있어 알 수 없음" if item["unread_addresses"] else
                      "정상 확인 없음" if not total["valid"] else
                      "한 번도 안 걸림" if total["shown"] else "한 번도 안 걸림(AI 답변이 안 나옴)")
        counts = _each(item, lambda result: "{cited}/{shown}/{valid}".format(**result))
        yield f"  {counts} | {item['question']}{' ← ' + remark if remark else ''}"
    yield f"  내 글이 한 번도 안 걸린 질문: {len(post['questions'])}개 중 {len(post['never_cited'])}개"


def _warning_lines(warnings):
    unread = [item for item in warnings if "address" in item]
    if unread:
        yield f"읽지 못한 주소 {len(unread)}개. {OPEN_IT}"
        for item in unread:
            yield f"  {_row_text(item['rows'])} {_shorten(item['address'])}: {item['reason']}"
    for item in warnings:
        if "address" not in item:
            yield f"{_row_text(item['rows'])}: {item['reason']} {item['action']}"


def _report_lines(report):
    """Totals of all posts come first, then their questions, then what to look at."""
    if report["mode"] == "seo":
        yield f"검색 유입률: {_text(report['visit_rate'])}"
    elif report["mode"] == "geo":
        item = {**dict.fromkeys(PERIODS), "single": report}
        yield from (line.strip() for lines in (_rate_lines(item), _count_lines(item)) for line in lines)
    else:
        for post in report["posts"]:
            yield f"[글 합계] {post['target_url']} · {post['service']}"
            yield from _total_lines(post)
            yield ""
        yield "[질문별 결과] 내 글이 걸린 횟수/AI 답변이 나온 횟수/정상 확인 횟수"
        for post in report["posts"]:
            if len(report["posts"]) > 1:
                yield f"{post['target_url']} · {post['service']}"
            yield from _question_lines(post)
        if report["warnings"]:
            yield "\n[확인할 것]"
            yield from _warning_lines(report["warnings"])
        if report["notes"]:
            yield "\n[참고]"
            yield from report["notes"]
        yield ""
    yield NOTICE


def _prepare(stream):
    """Escape what a console cannot show, and keep Korean readable in a file on other systems."""
    if not hasattr(stream, "reconfigure"):
        return
    stream.reconfigure(errors="backslashreplace")
    try:
        "한".encode(stream.encoding)
    except UnicodeEncodeError:
        if not stream.isatty() and not os.environ.get("PYTHONIOENCODING"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def _load(path):
    try:
        return decode(path.read_bytes())
    except FileNotFoundError:
        raise ValueError(f"'{path}' 파일을 찾지 못했습니다. 파일 이름과 폴더를 확인해 주세요.") from None
    except OSError:
        raise ValueError(f"'{path}' 파일을 열지 못했습니다. 폴더가 아닌 파일인지 보고, 엑셀에서 열려 있으면 닫아 주세요.") from None


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        """Give one Korean hint instead of the English usage text."""
        self.exit(2, f"명령을 읽지 못했습니다. ({message})\n{HOW_TO}\n")


def _number(text):
    if not re.fullmatch(r"[0-9]+", text):
        raise argparse.ArgumentTypeError(f"'{text}' 대신 0 이상의 정수를 적어 주세요")
    return int(text)


def _parser():
    parser = _Parser(description=__doc__, allow_abbrev=False, add_help=False, usage=START + " 기록.csv")
    record = parser.add_argument_group("기록 파일로 계산하기")
    record.add_argument("file", nargs="?", type=Path, metavar="기록.csv", help="엑셀에서 저장한 기록 파일")
    record.add_argument("--csv", type=Path, metavar="기록.csv", help="위와 같습니다.")
    counts = parser.add_argument_group("횟수로 계산하기 (네 개를 함께 적습니다)")
    counts.add_argument("--attempts", type=_number, metavar="횟수", help="질문을 확인한 횟수")
    counts.add_argument("--failures", type=_number, metavar="횟수", help="그중 접속 오류로 확인하지 못한 횟수")
    counts.add_argument("--shown", type=_number, metavar="횟수", help="AI 답변이 나온 횟수")
    counts.add_argument("--cited", type=_number, metavar="횟수", help="그 답변에 내 글이 걸린 횟수")
    search = parser.add_argument_group("검색 유입률 계산하기 (두 개를 함께 적습니다)")
    search.add_argument("--impressions", type=_number, metavar="횟수", help="검색에 노출된 횟수")
    search.add_argument("--visits", type=_number, metavar="횟수", help="검색에서 들어온 횟수")
    others = parser.add_argument_group("그 밖")
    others.add_argument("--json", action="store_true", help="다른 프로그램이 읽을 JSON으로 출력합니다.")
    others.add_argument("-h", "--help", action="help", help="이 안내를 봅니다.")
    return parser


def _calculate(args):
    counts = {"geo": ("attempts", "failures", "shown", "cited"), "seo": ("impressions", "visits")}
    used = [mode for mode, names in counts.items() if any(getattr(args, name) is not None for name in names)]
    files = [path for path in (args.file, args.csv) if path is not None]
    if not used and not files:
        raise ValueError("계산할 기록 파일을 적어 주세요.\n" + HOW_TO)
    if len(used) + len(files) > 1:
        raise ValueError("기록 파일, AI 답변 횟수, 검색 유입 횟수 중 하나만 적어 주세요.\n" + HOW_TO)
    if files:
        return {"mode": "csv", **ledger(StringIO(_load(files[0]), newline=""))}
    names = counts[used[0]]
    missing = ["--" + name for name in names if getattr(args, name) is None]
    if missing:
        raise ValueError("빠진 횟수가 있습니다: " + ", ".join(missing))
    return {"mode": used[0], **(geo if used[0] == "geo" else seo)(*(getattr(args, name) for name in names))}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        _prepare(stream)
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        report = {**_calculate(args), "notice": NOTICE}
    except ValueError as error:
        parser.exit(2, f"{error}\n")
    if args.json:
        # Escapes keep the JSON valid where the output cannot hold every character.
        unicode_output = (sys.stdout.encoding or "utf-8").lower().startswith("utf")
        print(json.dumps(report, ensure_ascii=not unicode_output))
    else:
        for line in _report_lines(report):
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
