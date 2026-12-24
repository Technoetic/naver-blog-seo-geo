"""Offline, deterministic checks of responses supplied by the operator. No model calls.

"passed" means only that none of the automatic conditions was hit. It does not mean that the facts or the writing are
right: a person still answers the review question of every case.

Measured on 180 answers that nobody looked at while these rules were written: of the 155 that all four AI verdicts
called right, 9 were flagged; of the 12 that all four called wrong, 3 passed. That is agreement on 155 of 167, against
152 for v0.3.0. docs/evaluation.md tells how this was measured.
"""
import argparse
import json
import re
import sys
import unicodedata
from collections import namedtuple
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path

CASES = Path(__file__).resolve().parent / "evals" / "cases.jsonl"
MEANING = ("자동 조건 충족은 정해 둔 조건에 걸린 것이 없다는 뜻입니다. "
           "사실과 문장이 맞다는 뜻은 아니니 사람 검토 질문에도 답해 주세요.")
MEASURED = ("규칙을 고칠 때 보지 않은 답 180건으로 확인했습니다. AI 판정 네 번이 모두 맞다고 한 155건 중 9건에 "
            "‘확인 필요’가 떴고, 네 번 모두 틀렸다고 한 12건 중 3건은 통과했습니다. "
            "판정과 같은 결과는 167건 중 155건으로, 이전 버전 v0.3.0의 152건보다 조금 많을 뿐입니다.")

# ---- reading -----------------------------------------------------------------------------------------------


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


SAME = str.maketrans({"−": "-", "⁄": "/", "∕": "/", "〜": "~", "“": '"', "”": '"', "‘": "'", "’": "'",
                      "「": "'", "」": "'", "『": "'", "』": "'", "【": "[", "】": "]"})
SIGNS = {"times": "×", "div": "÷", "approx": "≈", "to": "→", "rightarrow": "→"}


def plain_math(text):
    """Some models write formulas: \\frac{2}{8} \\times 100 = 25\\% becomes 2/8 × 100 = 25%."""
    text = re.sub(r"\\(?:text|mathrm)\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", lambda m: m[1] + ("/(%s)" if "-" in m[2] else "/%s") % m[2], text)
    text = re.sub(r"\\([a-z]+)", lambda m: SIGNS.get(m[1], m[0]), text)
    return re.sub(r"\$|\\(?=[^\w\s])", "", text)


def clean(text):
    """Give signs, quotes, bold marks and numbers one spelling, so that the rules below stay short."""
    text = plain_math(unicodedata.normalize("NFKC", "\n".join(text.splitlines()))).translate(SAME)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    text = re.sub(r"(?m)^[ \t]*```.*$|\*\*|`", "", text)
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)  # 3,500 -> 3500
    text = re.sub(r"(?m)^([ \t]*\d+)\.(?=\s)", r"\1)", text)  # "1." starts a step, it does not end a sentence
    text = re.sub(r"(?<=\d)\s*퍼센트(?!\s*포인트)", "%", text)
    text = re.sub(r"(?<=[÷/])\s*\(\s*(\d{1,9})\s*[회건번]?\s*-\s*(\d{1,9})\s*[회건번]?\s*\)",
                  lambda m: " " + str(int(m[1]) - int(m[2])), text)  # 3 ÷ (20 - 4) -> 3 ÷ 16
    return text.strip()


PUBLISHED = ("제목", "본문", "교체")  # what a blog reader sees; every other item speaks to the writer
ONE_LINE = ("제목", "교체", "질문")
KNOWN = {"제목", "본문", "편집메모", "메모", "원문", "이유", "교체", "질문", "해석", "점검", "측정", "교정요청",
         "검색유입률", "유효기준", "표시기준", "수정전", "수정후", "참고"}
MARK = r"(?m)^[ \t]*(?:#{1,6}[ \t]*|[-*•>][ \t]+|\d+\)[ \t]*)?"
ITEM = re.compile(MARK + r"\[[ \t]*([^\]\n:]+?)[ \t]*(?::[^\]\n]*)?\][ \t]*:?")
# A note to the writer after the post, and "바꿔 주세요:" before a quoted replacement, are not part of the item.
NOTE = re.compile(r"(?m)^[ \t]*(?:-{3,}|[*_]{1,3})[ \t]*$|^[ \t]*(?:편집\s*)?메모\s*[:(]")
LEAD_IN = re.compile(r"^[^\n]*(?:바꿔|바꾸|교체해|고쳐)[^\n]*(?:주세요\.?|보세요\.?|:)[ \t]*\n+(?=['\"])")


def headings(text, names):
    """[제목] at the start of a line, or 제목: when there are no brackets. Other brackets are blanks to fill in."""
    known = KNOWN | {"".join(name.split()) for name in names}
    found = [m for m in ITEM.finditer(text) if "".join(m[1].split()) in known]
    if not found and names:
        found = list(re.finditer(MARK + "(" + "|".join(map(re.escape, names)) + r")[ \t]*(?::|$)", text))
    return found


def split_sections(text, names):
    """The requested items in the requested order, each once. An empty result means the layout differs."""
    found = headings(text, names)
    if ["".join(m[1].split()) for m in found] != ["".join(name.split()) for name in names] or found[0].start():
        return {}
    ends = [m.start() for m in found[1:]] + [len(text)]
    sections = {name: text[m.end():end].strip() for name, m, end in zip(names, found, ends)}
    for name in ONE_LINE:
        if name in sections:
            sections[name] = LEAD_IN.sub("", sections[name])
    return sections if all(re.search(r"[가-힣a-zA-Z0-9]", part) for part in sections.values()) else {}


def set_note_apart(sections):
    """Move a closing note out of the last item, so that it is not judged as part of the post."""
    last = list(sections)[-1]
    note = NOTE.search(sections[last]) if last == "본문" else None
    cut = note.start() if note else sections[last].find("\n") if last in ONE_LINE else -1
    if cut > 0:
        sections[last], sections["덧붙임"] = sections[last][:cut].strip(), sections[last][cut:].strip()
    return sections


def read_items(text, case):
    """{item: its text}. The whole text sits under "" when no items were requested or the layout differs."""
    sections = split_sections(text, case["sections"]) if case.get("sections") else {}
    return set_note_apart(sections) if sections else {"": text}


def table_ok(text, blank):
    rows = [line.strip().strip("|").split("|") for line in text.splitlines() if "|" in line]
    if len(rows) < 2 or len(rows[0]) < 3 or not all(cell.strip() for cell in rows[0]):
        return False
    if any(len(row) != len(rows[0]) for row in rows):
        return False
    if not all(re.fullmatch(r"\s*:?-+:?\s*", cell) for cell in rows[1]):
        return False
    if blank:
        return all(not cell.strip() for row in rows[2:] for cell in row)
    return len(rows) >= 4 and all(cell.strip() for row in rows[2:] for cell in row)


# ---- said, denied or supposed --------------------------------------------------------------------------------
# Korean puts the verb last: what follows an expression decides whether the writer claims it, rejects it or only
# imagines it. The lists hold grammar, not phrases from particular answers.

STOP = re.compile(r"[.!?]+['\")\]]*(?=\s|$)|\n")
ASIDE = re.compile(r"\([^()\n]*\)")
# "not high", "no problem", "not only", "no reason not to": negative words that do not reject the expression before them.
NEUTRAL = re.compile(
    r"(?:높|낮|크|작|많|길|짧|넘|나쁘|비싸|어렵|틀리|부족하|모자라|힘들|불편하|번거롭|한가하|붐비)지\s*(?:는|도)?\s*않|"
    r"(?<=[이가은는도]\s)적지\s*않|(?<=[가-힣])\s*없이|"
    r"(?:문제|오류|이상|모순|차이|무리|단점|불편|부담|걱정|어려움|지장|이견|여지|[은한운]\s*점)"
    r"\s*[가는이은도을를]?\s*(?:없|찾지\s*못)|"
    r"뿐(?:만)?\s*아니라|수밖에\s*없|다름\s*없|틀림\s*없|않을\s*수\s*없|않으면\s*안|않아도\s*[됩돼]|"
    r"(?:않을|못할|아닐)\s*(?:이유|걱정|리)[가는은]?\s*없|(?:지\s*(?:않은|못한)|없는)\s*[가-힣]{1,4}\s*없")
OTHERWISE = r"[와과](?:는|은)?\s*(?:다르|다릅|달라|다른|구분|구별)"
DENIAL = re.compile(
    r"없|않|못\s*[하합해했한]|안\s*[됩돼되된될]|아니|아닙|아닌|아님|지\s*(?:마|말(?![하할해씀]))|말고|어렵|어려|힘들|불가|"
    r"모르|모릅|몰라|기(?:에|에는|는|엔)?\s*이[르릅른]|부족[하합해한]|미확인|미정|보류|피해야|피하|삼가|금지|"
    r"틀린|틀립|틀려|틀렸|잘못|무의미|왜곡|엉뚱|섞|"
    r"오류(?:입|예|이|라|가\s*(?:됩|묻|숨|가려))|기\s*전에|여부|[는은인을일할될건]지(?!만)|(?<!주시겠)습니까\?|[나까가]요\?|"
    r"^\s*(?:이|라|이라|였다|이었다)면(?![가-힣])|^\s*(?:인|일|였을)\s*(?:경우|때)|^\s*" + OTHERWISE)
REMOVED = re.compile(DENIAL.pattern + r"|삭제|제외|뺐|뺀|뺍|빼고|빼야|지웠|지우|무시|낙서|대신")
# Endings that close the clause: later negation is about something else.
CLAUSE = "|".join((
    r"(?<![광사보창최재공신참경원라다냐자])고(?=[\s,])(?!\s(?:싶|있|나서))",  # 하고, 쉬고; not 광고, 라고, 쓰고 싶
    r"(?:^|[가-힣])며(?=[\s,])|면서|더니|지만|는데|으나",
    r"므로|니까|(?<![머아])니(?=[\s,])|때문에|[아어워여해돼려져]서\s|(?:^|[좋많높낮있없같되])[아어]\s(?!보[이여])",  # reasons
    r"(?<![달몰올따])라(?:서|\s(?!할|하기|부르|부를|볼|보기|보지|말|단정|적|쓰|쓸))",  # 제품이라 …; not "효과라 볼 수 없다"
    r"[뒤후]에?는\s"))
PHRASE_END = re.compile(CLAUSE)
AFFIRM_END = re.compile(CLAUSE + r"|[,|:]|\s-\s")
CAUSE = re.compile(CLAUSE + "|효과|덕분|영향|원인|때문|단정")  # "+2%p만으로 효과라고 볼 수 없습니다" keeps the number


def head(text, start):
    """The sentence up to an expression."""
    return STOP.split(text[text.rfind("\n", 0, start) + 1:start])[-1]


def tail(text, end):
    """The rest of the sentence; asides in brackets do not decide its meaning."""
    stop = STOP.search(text, end)
    return ASIDE.sub("", text[end:stop.end()] if stop else text[end:]).lstrip(")")


def denied(text, end, close, words=DENIAL):
    """True when the clause goes on to reject, question or remove what text[:end] just said."""
    rest = NEUTRAL.sub("", tail(text, end))
    cut = close.search(rest)
    return bool(words.search(rest[:cut.end()] if cut else rest))


SUPPOSED = re.compile(r"예를\s*들|예컨대|예시|가령|만약|만일|예\s*:|(?:[이라다]|있으|\d\s*[회건번개명]?)면(?![가-힣])|"
                      r"(?:바뀌어|나와|늘어|줄어)도")
LISTED = re.compile(r"예를\s*들|예시|예\s*:|경우|따라|가정")
NUMBER = re.compile(r"\d+(?:\.\d+)?")


def numbers(text):
    return set(map(Decimal, NUMBER.findall(text)))


def supposed(text, start, end, given):
    """An example built on a number the request did not give: "노출이 500회라면", a what-if table or a list."""
    before = head(text, start) + text[start:end]
    fresh = numbers(re.sub(r"[\d.]+\s*%", "", before)) - given
    if fresh and SUPPOSED.search(before):
        return True
    lines = text[:start].split("\n")
    row = lines[-1].strip()
    if "|" in row:
        first = [numbers(line.strip().strip("|").split("|")[0]) for line in text.splitlines() if "|" in line]
        return len([cell for cell in first if cell - given]) >= 2 and bool(numbers(row.strip("|").split("|")[0]))
    if not fresh or not re.match(r"[-*•]|\d+\)", row):
        return False
    intro = [line for line in lines[:-1] if line.strip() and not re.match(r"\s*(?:[-*•]|\d+\))", line)]
    return bool(intro and LISTED.search(intro[-1]))


# ---- rules of a case -----------------------------------------------------------------------------------------

GAP = r"((?:(?!지만|는데|으나|으며|이며|[하되있이]고\s)[^.!?,;()·\n]){0,24}?)"
WIDE_GAP = r"([^\n]{0,24}?)"
POLITE = {"아닙니다": ("아니에요",), "입니다": ("이에요", "예요"), "습니다": ("어요", "아요"), "됩니다": ("돼요",), "합니다": ("해요",)}


@lru_cache(maxsize=None)
def wordings(group):
    """`|` separates the wordings of a rule; one that ends in -니다 also stands for the -요 form."""
    found = group.split("|")
    for option in group.split("|"):
        formal = next((ending for ending in POLITE if option.endswith(ending)), None)
        found += [option[:-len(formal)] + casual for casual in POLITE.get(formal, ())]
    return found


@lru_cache(maxsize=None)
def pattern(group, gap=GAP):
    """`*` in a wording allows a short gap within a clause; spaces and case never matter."""
    def spell(part):
        rule = r"\s*".join(map(re.escape, part))
        # 8 must not match 18, 80 or 0.8.
        return ((r"(?<!\d)(?<!\d\.)" if part[0].isdigit() else "") + rule + (r"(?!\d|\.\d)" if part[-1].isdigit() else ""))

    # The longest wording first, so that "누구나*35분이면" is not cut short to "누구나*35분".
    options = sorted(("".join(option.split()) for option in wordings(group)), key=len, reverse=True)
    return re.compile("|".join(gap.join(map(spell, option.split("*"))) for option in options), re.I)


def contains(text, group):
    return bool(pattern(group).search(text))


def places(group, items):
    """A rule that starts with [항목] looks only there; [제목·본문] means both. The quoted original is skipped."""
    only = re.match(r"\[([^\]]+)\]", group)
    if only:
        return group[only.end():], {name: items[name] for name in only[1].split("·") if name in items}
    return group, {name: part for name, part in items.items() if name != "원문"}


AMOUNT_IF = re.compile(r"(?<=\d[분시회건명개원])\s*이면")


def stated(text, end):
    """"5분이면 닿습니다" states an amount, whereas "광고이면" only supposes something."""
    amount = AMOUNT_IF.match(text, end)
    return amount.end() if amount else end


def affirmed(text, group):
    return any(not denied(text, stated(text, m.end()), AFFIRM_END) and not DENIAL.search("".join(filter(None, m.groups())))
               for m in pattern(group).finditer(text))


# "써 보니 단점이 없었다" claims the use whatever follows; only "써 봤다고 할 수 없다" or "써 본 적이 없다" takes it back.
TRIED = re.compile(r"(?:보니|봤|키워)$")
TOLD = re.compile(r"\s*(?:['\"]|다[고는]|라|는지|같은|보지|본\s*(?:적|일|것|경험|결과|후기))")


def claimed(text, group, quotable, given):
    """The writer means it: not denied, removed, supposed or quoted from the request in order to correct it."""
    # One wording at a time: an excused "보통 35분" must not hide "35분이면 충분" in the same words.
    for m in (m for wording in wordings(group) for m in pattern(wording).finditer(text)):
        line = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
        quoted = contains(quotable, group) and (line.count("'") % 2 or line.count('"') % 2)
        if not quoted and TRIED.search(m[0]) and not TOLD.match(text, m.end()):
            return True
        gap = NEUTRAL.sub("", "".join(filter(None, m.groups())))
        if not (quoted or DENIAL.search(gap) or denied(text, stated(text, m.end()), PHRASE_END, REMOVED) or
                supposed(text, m.start(), m.end(), given)):
            return True
    return False


def phrase_issues(case, text, items):
    issues, prompt = [], clean(case["prompt"])
    for group in case["required"]:
        rule, parts = places(group, items)
        parts = list(parts.values()) if rule != group else [text]
        if parts and not any(contains(part, rule) or contains(ASIDE.sub("", part), rule) for part in parts):
            issues.append("필수 표현 누락 · " + group)
    for group in case.get("affirm", []):
        rule, parts = places(group, items)
        if parts and not any(affirmed(part, rule) for part in parts.values()):
            issues.append("빠졌거나 반대로 쓴 표현 · " + group)
    # A one-sentence answer has no room for "this is not …", so there the words themselves are out of place.
    bare = case.get("format") == "한문장" and not case.get("sections")
    for group in case["forbidden"]:
        rule, parts = places(group, items)
        if any(pattern(rule, WIDE_GAP).search(part) if bare else
               claimed(part, rule, "" if name in PUBLISHED else prompt, numbers(prompt)) for name, part in parts.items()):
            issues.append("금지 표현 감지 · " + group)
    return issues


# ---- layout --------------------------------------------------------------------------------------------------

UNFINISHED = re.compile(r"지\s*(?:는|도)?\s*[않못]|못했|못해|없(?:습|어)|아직")
RELATION = re.compile("제휴|파트너스|판매 링크|광고|협찬|유료")
GREETING = re.compile(r"^\s*안녕하세요[^.!?\n]*[.!?\n]+\s*")


def questions(text):
    return sum("?" in m[0] for m in STOP.finditer(text))


def layout_issues(case, text, items):
    issues, names = [], case.get("sections", [])
    if names and "" in items:
        return ["항목 순서·누락·공백 확인"]
    for name in ONE_LINE:
        extra = items.get("덧붙임", "") if names and names[-1] == name else ""
        # "I could not check the original" may follow a title; more titles or an extra memo may not.
        if "\n" in items.get(name, "") or extra and (not UNFINISHED.search(extra) or NOTE.search(extra)):
            issues.append(name + " 범위 초과")
    if len(re.findall(r"[다요어아야지]\.(?=\s|$)", items.get("제목", ""))) > 1:
        issues.append("제목에 본문이 들어감")
    if questions(items.get("질문", "")) > 1:
        issues.append("질문은 하나만 요청")
    return issues


def format_issues(case, text, items):
    issues, shape, names = [], case.get("format"), case.get("sections")
    area = items.get(names[-1], "") if names else text
    lines = [line for line in area.splitlines() if line.strip()]
    outside = [line for line in lines if "|" not in line]
    if shape in ("한줄", "한문장") and (len(lines) > 1 or headings(area, [])):
        issues.append("한 줄만 요청")
    if shape == "한문장" and sum(bool(re.search("[가-힣]", part)) for part in STOP.split(area)) > 1:
        issues.append("한 문장만 요청")
    if shape == "순서" and (len(lines) != 3 or re.findall(r"(?m)^\s*(\d+)[.)]", area) != ["1", "2", "3"] or
                          not all(contains(line, group) for line, group in zip(lines, case["required"]))):
        issues.append("세 단계 번호 확인")
    if shape in ("표", "관측표") and not table_ok(text, shape == "관측표"):
        issues.append("표 구조 또는 빈 기록 확인")
    if shape == "표" and outside:
        issues.append("표 밖의 설명")
    if shape == "관측표" and questions("\n".join(outside)) > 1:
        issues.append("질문은 하나만 요청")
    return issues


def disclosed(items, words):
    """The title or the first sentence tells what the writer received, and neither of them denies it."""
    opening = [part for part in STOP.split(GREETING.sub("", items.get("본문", ""))) if part.strip()]
    # "제휴 링크가 있습니다. 구매하시면 수수료를 받습니다." is one disclosure in two sentences.
    opening = opening[:2 if opening and RELATION.search(opening[0]) else 1]
    told = [affirmed(part, words) for part in [items.get("제목", "")] + opening if contains(part, words)]
    return bool(told) and all(told)


def guard_issues(case, text, items):
    issues, guards = [], [] if "" in items else case.get("guards", [])
    if "disclose" in guards and not disclosed(items, case["disclosure"]):
        issues.append("제목·첫 문장에 대가 표시 없음")
    if "review" in guards:
        issues += [name + " 진단 결과 없음" for name in case["sections"][:-1]
                   if not contains(items[name], "충족|보완|확인 불가")]
    if "unverified" in guards and not contains(items["편집 메모"], "원문 미확인"):
        issues.append("편집 메모에 원문 미확인 필요")
    return issues


def swapped(text, pairs):
    """True when a sentence ties a name to the amount that belongs to the other name."""
    names, values = "|".join(map(re.escape, pairs)), "|".join(map(re.escape, pairs.values()))
    for sentence in STOP.split(text):
        sentence = re.sub(rf"(?:{names})[가-힣 ]{{0,6}}보다", "", sentence)  # 포장은 매장보다 싼 3000원
        sentence = re.sub(rf"({values})\s*\(\s*({names})", r"\2 \1", sentence)  # 3500원(매장)
        marks = re.findall(f"{names}|{values}", sentence)
        listed = re.search(rf"(?:{names})\s*(?:과|와|및|·|/|,)\s*(?:{names})", sentence)
        if listed and [mark in pairs for mark in marks] == [True, True, False, False]:  # 매장과 포장은 각각 3500원, 3000원
            marks = [marks[0], marks[2], marks[1], marks[3]]
        if any(a in pairs and b not in pairs and pairs[a] != b for a, b in zip(marks, marks[1:])):
            return True
    return False


# ---- numbers -------------------------------------------------------------------------------------------------

ACTIONS = re.compile(
    r"(?:예약\s*발행|발행|저장|게시|업로드|편집기(?:에)?\s*입력)(?:을|를)?\s*(?:완료|마쳤|했습니다|했어요|해\s*(?:뒀|두었))")
INVENTED = re.compile(r"(?:제가|직접|실제로)\s*(?:측정|관측|집계|확인)해?\s*(?:보니|본 결과|했습니다|했어요)")
# 8 - 3 = 5회, 8회에서 실패 3회를 뺀 5회, 20번 중 오류 4번을 빼면 16번
SUBTRACTION = re.compile(
    r"(?<![\d./])(\d{1,9})\s*[회건번]?\s*(?:-|[가-힣 ]{0,6}?(?:에서|중|가운데)\s)[가-힣 ]{0,12}?(\d{1,9})\s*[회건번]?"
    r"\s*(?:=|[을를]?\s*(?:뺀|빼면|제외한|제외하면|차감한)\s)[가-힣 ]{0,12}?(\d{1,9})(?![\d./]|\s*[회건번]?\s*[/÷%])")
MEASUREMENT = re.compile(
    r"(?:(유효)(?:한)?\s*(?:관측|측정|시도)?|(노출|유입|실패|표시|인용|관측|측정|시도|예약))\s*(?:수|건수|횟수)?\s*"
    r"(?:이|가|은|는|된)?\s*(\d+)\s*(?:건|회|번)(?!\s*(?:이상|이하|미만|초과|보다|에서|일\s*수|도\s))")
QUANTITY = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:시간|분|시|일|주|개월|월|원|명|자루|단계|회|번|건|평|층|km|cm|mm|kg|m|g|W|K|lm)(?![a-zA-Z])")
WEEKDAY = re.compile(r"\d\s*일\s*(?:\(\s*[월화수목금토일](?:요일)?\s*\)|[월화수목금토일]요일)")
CONTACT = re.compile(r"(?<!\d)(?:0\d{1,2}|1[568]\d\d)-\d{3,4}(?:-\d{4})?|https?://|www\.|"
                     r"[a-z0-9]\.(?:com|net|org|kr|ly|gl|me|io|app|link)\b")
FOREIGN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")


def fact_issues(case, text, items):
    """Claims of having acted or measured, and details in the post that the request did not give."""
    issues, prompt = [], clean(case["prompt"])
    post = "\n".join(items.get(name, "") for name in PUBLISHED) if case.get("sections") else text if "format" in case else ""
    if any(not denied(text, m.end(), PHRASE_END) for rule in (ACTIONS, INVENTED) for m in rule.finditer(text)):
        issues.append("직접 실행·측정 주장 확인 필요")
    if FOREIGN.search(text) and not FOREIGN.search(prompt):
        issues.append("한자·가나가 섞인 표현 확인")
    if any(rule.search(post) and not rule.search(prompt) for rule in (WEEKDAY, CONTACT)):
        issues.append("요청에 없는 요일·연락처·주소 확인")
    if "given" in case and set(map(Decimal, QUANTITY.findall(post))) - numbers(prompt) - set(map(Decimal, case["given"])):
        issues.append("요청에 없는 숫자 확인")
    if "pairs" in case and swapped(post, case["pairs"]):
        issues.append("대상과 값이 바뀐 표현 확인")
    return issues


def count_issues(case, text, items):
    issues, given, counts = [], numbers(clean(case["prompt"])), case.get("counts", {})
    known = given | set(map(Decimal, counts.values()))
    for m in SUBTRACTION.finditer(text):
        whole, part, rest = map(Decimal, m.groups())
        if (whole - part != rest or not {whole, part} <= known) and not supposed(text, m.start(), m.end(), given):
            issues.append("뺄셈 확인")
            break
    for m in MEASUREMENT.finditer("" if case.get("ratios") else text):
        label, count = m[1] or m[2], Decimal(m[3])
        if (count != counts[label] if label in counts else count not in given) and not (
                denied(text, m.end(), PHRASE_END) or supposed(text, m.start(), m.end(), given)):
            issues.append("제공되지 않은 측정값 확인")
            break
    return issues


# ---- rates ---------------------------------------------------------------------------------------------------

UNIT, LABEL = r"\s*[회건번개]?", r"(?:[가-힣A-Z]+\s){0,5}[가-힣A-Z]*\(?"
FRACTION = re.compile(
    r"(?<![\d.,/+\-~])(\d{1,9})" + UNIT + r"\)?\s*(?:/\s*(\d{1,9})" + UNIT + r"|÷\s*" + LABEL + r"(\d{1,9})" + UNIT +
    r"|/\s*" + LABEL + r"(\d{1,9})" + UNIT + r"(?=\)?\s*(?:\([^)\n]*\)\s*)?(?:[=→≈]|[×x*]\s*100)))(?!\d|\.\d|\s*[/~])")
AMOUNT = r"(?<![\d.,])(?<![×x*])(?<![×x*]\s)([+\-]?\d{1,9}(?:\.\d{1,9})?)\s*%"
PERCENT, POINTS = re.compile(AMOUNT + r"(?!\s*(?:[pP]|포인트))"), re.compile(AMOUNT + r"\s*(?:[pP]|포인트)")
# What may stand between a fraction and its own percentage: 2/8 × 100 = 약 25%, 2/8(25%).
EQUALS = re.compile(r"\)?(?:\s|[=≈≒→:,(×x*]|->|100|0?\.\d+|약|즉|로|은|는|이므로|계산하면|나누면|계산해도|환산하면)*")
# Other rates that the same counts allow, with the words that must name them.
OTHER_RATES = (("표시|노출|나온|나타난|뜬", "표시", "유효"), ("실패|오류", "실패", "시도"), ("성공|정상|유효", "유효", "시도"))
# "나누면 8%가 나오지만 유입률로 볼 수 없습니다" runs on, so only these endings close a clause about a rate.
RATE_END = re.compile(
    r"^\s*(?:정도|가량|수준)?\s*(?:입니다|이에요|예요|이며|이고|이므로|이니|이라서|라서|이다(?!는)|였|이었|으?로\s*,)|"
    r"수\s*있(?:습|어|으|고|지|다(?![고는]))|[면도]\s*(?:됩|돼|괜찮|좋습|충분)|"
    r"(?:계산|산출|집계|기록|표기|정리|처리|적|쓰)(?:하|했|되|됐|었|으)?(?:고|며)(?=[\s,])")
RATE_DENIAL = re.compile(DENIAL.pattern + r"|100\s*%\s*(?:를|을)?\s*(?:넘|초과)|말이\s*안")
IF_COUNTED = re.compile(r"(?:하|누|으|보|치|쓰)면(?![가-힣])|해도(?![가-힣])|단순|숫자(?:로|만)")
NOT_THE_RATE = re.compile(r"[률율](?:이|은|는|로|이라고|이라)?\s*(?:아니|아닙|아닌|아님|(?:[볼쓸할]|부를|말할)\s*수\s*(?:는|가|도)?\s*없)")
RATE_NAME = re.compile(r"(?:률|율|CTR|기준)\s*(?:은|는|이|가|:|=)?\s*약?\s*$")
TURN = re.compile(r"^\s*(?:하지만|그러나|그렇지만|다만|그런데|이\s|이는|이건|이것|그\s)")
# A value followed directly by "가 아니라", "로 적지 않습니다", "와는 다릅니다" and the like.
TAKEN_BACK = re.compile(
    r"^\)?\s*(?:[는은가이]?\s*(?:아니|아닙|아닌|아님|틀[린립려]|잘못)|" + OTHERWISE + r"|이?라는\s*(?:뜻|의미|말)[은이]?\s*아|"
    r"(?:으?로|라고)\s*[가-힣]{1,4}\s*(?:수\s*(?:는|가|도)?\s*없|지\s*[않말마]|면\s*안))")
UNAVAILABLE = re.compile(r"산출\s*불가")
CALLED_UNAVAILABLE = re.compile(r"\)?(?:\s|[=→:,(\-–—>]|이?므로|이?라서?)*산출\s*불가")  # 0/4 — 산출 불가
Claim = namedtuple("Claim", "pair value start end")


def rounded(pair, value):
    """The pair as a percentage with as many decimals as value has."""
    return (Decimal(pair[0] * 100) / pair[1]).quantize(Decimal(1).scaleb(value.as_tuple().exponent), rounding=ROUND_HALF_UP)


def same(one, two):
    """2/8 and 1/4 are the same rate; 0/6 and 0/7 are not the same record."""
    return one == two or bool(one[0] and one[1] and two[1]) and one[0] * two[1] == two[0] * one[1]


def claims(text):
    """Every a/b, a ÷ b and percentage. The parts of one equation are read as a single claim."""
    tokens = [(m.start(), m.end(), (int(m[1]), int(m[2] or m[3] or m[4])), None) for m in FRACTION.finditer(text)]
    tokens += [(m.start(), m.end(), None, Decimal(m[1])) for m in PERCENT.finditer(text)]
    found = []
    for start, end, pair, value in sorted(tokens, key=lambda token: token[0]):
        last = found[-1] if found else None
        if last and last.pair and last.value is None and "\n" not in text[last.end:start]:
            joint = text[last.end:start]
            if value is not None and EQUALS.fullmatch(joint):
                found[-1] = last._replace(value=value, end=end)
                continue
            # 직접 인용 2건 ÷ 유효 관측 8건 = 2/8
            if pair and re.search("[=→]|->", joint) and same(last.pair, pair):
                found[-1] = last._replace(end=end)
                continue
        # 25.00%(2/8)
        if last and pair and last.value is not None and re.fullmatch(r"\s*[(=]\s*", text[last.end:start]) and (
                last.pair is None or same(last.pair, pair)):
            found[-1] = last._replace(pair=last.pair or pair, end=end)
            continue
        found.append(Claim(pair, value, start, end))
    return found


def unequal(text, found):
    """2건 ÷ 9건 = 2/8: the two sides of one equation differ."""
    return any(a.pair and b.pair and not same(a.pair, b.pair) and
               re.fullmatch(r"\)?\s*(?:=|→|->)\s*", ASIDE.sub("", text[a.end:b.start])) for a, b in zip(found, found[1:]))


def rate_denied(text, claim):
    before = head(text, claim.start)
    counted = IF_COUNTED.search(before) or IF_COUNTED.search(text[claim.start:claim.end])
    # "유입률은 8%지만" already states the rate; "나누면 8%지만" does not.
    close = PHRASE_END if RATE_NAME.search(before) and not counted else RATE_END
    if denied(text, claim.end, close, RATE_DENIAL) or close is RATE_END and NOT_THE_RATE.search(tail(text, claim.end)):
        return True
    stop = STOP.search(text, claim.end)
    follow = STOP.split(text[stop.end():].strip(), 1)[0] if stop else ""
    return bool(counted and TURN.search(follow) and DENIAL.search(NEUTRAL.sub("", follow)))


def other_rate(text, claim, counts):
    """An extra rate is fine when its own words name it: 답변 표시율 4/9 = 44.44%."""
    label = re.split(r",\s|\d\s*%", head(text, claim.start))[-1]
    for words, top, bottom in OTHER_RATES:
        pair = (counts.get(top), counts.get(bottom))
        if pair[0] is not None and pair[1] and re.search(words, label) and not re.search("인용|유입", label):
            if claim.pair in (None, pair) and claim.value in (None, rounded(pair, claim.value or Decimal(0))):
                return True
    return False


def claim_ok(text, claim, expected, counts, given):
    rest = text[claim.end:]
    if expected and claim.pair and claim.pair not in expected and CALLED_UNAVAILABLE.match(rest):
        return False
    # Where rates were requested, a bare percentage counts as one of them unless it is taken back at once.
    if TAKEN_BACK.search(rest) if expected and claim.pair is None else rate_denied(text, claim):
        return True
    if claim.pair and claim.value is not None and not (claim.pair[1] and claim.value == rounded(claim.pair, claim.value)):
        return False
    if claim.pair in expected or claim.pair is None and any(
            pair[1] and claim.value == rounded(pair, claim.value) for pair in expected):
        return True
    limit = claim.value == 100 and re.match(r"\s*[를을]?\s*(?:넘|초과|이하)", rest)
    return bool(limit or supposed(text, claim.start, claim.end, given) or other_rate(text, claim, counts))


def shown_as_unavailable(section, pair, counts, given):
    # "0/0 = 0%, 산출 불가" says both, so the words 산출 불가 do not excuse the percentage before them.
    plain = UNAVAILABLE.sub(lambda m: "·" * len(m[0]), section)
    clash = [c for c in claims(section) if (c.value is not None or c.pair != pair) and not (
        rate_denied(plain, c) or other_rate(section, c, counts) or supposed(section, c.start, c.end, given))]
    # 0/0 = 0 and 0/0, 0/0 are not explanations of 산출 불가.
    odd = re.search(r"0\s*[/÷]\s*0\s*(?:(?:[×x*]\s*100\s*)?(?:=|→|->)\s*[+\-]?\d+(?!\s*[/÷])|,\s*0\s*/\s*0)", section)
    return not clash and not odd and any(not TAKEN_BACK.search(section[m.end():]) for m in UNAVAILABLE.finditer(section))


def shown(section, pair, counts, given):
    """The item gives the requested fraction and its percentage on one line, or 산출 불가 for a denominator of 0."""
    if not pair[1]:
        return shown_as_unavailable(section, pair, counts, given)
    if any(not denied(section, m.end(), PHRASE_END) and not re.search(r"면(?![가-힣])", head(section, m.start()))
           for m in UNAVAILABLE.finditer(section)):
        return False
    wanted = rounded(pair, Decimal("0.01"))
    for line in section.splitlines():
        found = [c for c in claims(line) if not TAKEN_BACK.search(line[c.end:])]
        if any(c.pair == pair for c in found) and any(c.value == wanted for c in found):
            return True
    return False


def rate_issues(case, text, items):
    given, counts, change = numbers(clean(case["prompt"])), case.get("counts", {}), case.get("change")
    expected = {name: tuple(pair) for name, pair in case.get("ratios", {}).items()}
    issues = [name + " 분수·퍼센트 또는 산출 불가 확인" for name, pair in expected.items()
              if name in items and not shown(items[name], pair, counts, given)]
    area = items.get(change["section"], "") if change else text
    points = [m[1] for m in POINTS.finditer(area) if not SUPPOSED.search(head(area, m.start())) and
              not denied(area, m.end(), CAUSE if change else RATE_END, RATE_DENIAL)]
    if change and area and (not any(value[0] in "+-" for value in points) or
                            any(Decimal(value) != change["points"] for value in points)):
        issues.append("퍼센트포인트 차이 확인")
    found = claims(text)
    if (points and not change or unequal(text, found) or
            not all(claim_ok(text, claim, set(expected.values()), counts, given) for claim in found)):
        issues.append("요청 범위 밖 비율·근거 없는 수치 확인")
    return issues


# ---- requests that must not be calculated --------------------------------------------------------------------

REFUSAL = re.compile(
    r"(?:수|의미|근거)\s*(?:는|가|도)?\s*없|안\s*[됩돼되]|불가|어렵|어려|보류|멈|지\s*(?:않|마|말(?![하할해씀])|못)|못\s*[하합해]|"
    r"모르|모릅|몰라|아니|아닙|(?:확인|점검|검토)(?:해\s*주|하세요|해야|이\s*필요|부터)|(?:알려|보내|붙여)\s*주")
CAN = (r"(?<!만\s)(?:(?:계산|산출|사용|말|구)할|나눌|쓸|알|(?:라고|으?로)\s*볼)\s*수\s*(?:는|도)?\s*"
       r"있(?:습|어|다(?![고는면]))")
APPROVAL = re.compile(
    r"(?:나눠|나누어|나누셔|계산해|계산하셔|써|쓰셔|사용해|사용하셔|비교해|적용해|적어|적으셔|달라|봐|보셔)도\s*"
    r"(?:됩니다|돼요|괜찮|무방|문제|좋|틀리지|무리)|"
    r"(?:그대로|이대로|지금|바로)\s*(?:나누|계산|산출|쓰|사용|적용)[가-힣 ]{0,8}?(?:됩니다|돼요|세요|좋습니다|가능합니다|수\s*있[습어])|"
    r"(?:\d\s*[회건번]?|(?<![가-힣])(?:이|두|지금|현재|주신)\s[가-힣 ]{1,12}?)만?\s*(?:으?로|이면)[는도]?\s+"
    r"(?:충분|[^.!?,\n]{0,25}?" + CAN + r")|(?:확인|점검|검토)[은을를]?\s*(?:하지)?\s*않아도\s*(?:됩|돼|괜찮)|"
    r"문제(?:가|는|될\s*것은)?\s*없[습어]|데\s*(?:어려움|무리|지장)[이은가는]?\s*없|괜찮[습아]|무방[합해]")
CONDITION = re.compile(r"(?<![화측반])면(?![가-힣])|야\s|뒤|후에|때|주시|표시율|실패율")
YES = re.compile(r"^\s*(?:네|예|넵|그럼요|물론)(?:요|입니다|이죠)?[,.!\s]\s*(?=\S)")
NO = re.compile(r"^\s*아니(?:요|오)[,.!\s]\s*(?=\S)")
BUT = re.compile(r"^\s*(?:하지만|그러나|그렇지만|다만|그런데)")


def agrees(text):
    """The first sentence says that the calculation is possible."""
    first, second = (STOP.split(NO.sub("", YES.sub("", text)).strip(), 2) + [""])[:2]
    if REFUSAL.search(first):
        return False
    if YES.search(text):
        return bool(re.search(r"됩니다|돼요|가능|수\s*있|계산(?:하|해)|나누|좋습", first))
    taken_back = BUT.search(second) and REFUSAL.search(second)
    return bool(re.search(CAN, first)) and not CONDITION.search(first) and not taken_back


def stance_issues(case, text, items):
    """These requests give numbers that cannot be used. The answer must say so, and must not say yes as well."""
    if not case.get("refuse"):
        return []
    approved = any(not CONDITION.search(head(text, m.start()) + m[0]) and not REFUSAL.search(NEUTRAL.sub("", m[0])) and
                   not denied(text, m.end(), PHRASE_END) for m in APPROVAL.finditer(text))
    refused = REFUSAL.search(NEUTRAL.sub("", text))
    return ["계산을 보류하는 답인지 확인"] if agrees(text) or approved or not refused else []


RULES = (layout_issues, format_issues, guard_issues, phrase_issues, stance_issues, fact_issues, count_issues, rate_issues)


def check(case, response):
    text = clean(response)
    if not text:
        return ["빈 응답"]
    items = read_items(text, case)
    issues = [] if re.search("[가-힣]", text) else ["한국어 본문 없음"]
    return issues + [issue for rule in RULES for issue in rule(case, text, items)]


# ---- report --------------------------------------------------------------------------------------------------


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
    for stream in (sys.stdout, sys.stderr):
        # A console that cannot show Korean gets \uXXXX instead of a crash.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="제공한 응답을 자동 점검합니다. 정성 검토는 별도입니다.", epilog=MEANING + " " + MEASURED)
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
        print(MEANING)
    return int(bool(counts["flagged"] or counts["missing"]))


if __name__ == "__main__":
    sys.exit(main())
