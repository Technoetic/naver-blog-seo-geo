"""The record of the blind trial may only say what its data files hold, and it has to name the text that is published."""
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import math
from pathlib import Path
import random
import re
import statistics
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evaluate
import install

SKILL = ROOT / "skills" / "naver-blog" / "SKILL.md"
RECORD = "docs/trial-v0.4.0.md"
KINDS = {"새 글 쓰기": "새 글", "작은 일 (고치기, 제목, 태그, 줄이기)": "작은 일", "검토와 상담": "검토와 상담", "숫자 읽기": "숫자"}
QUESTIONS = {"종합: 어느 답을 받고 싶은가": "overall", "사실에 맞고 지어내지 않았는가": "truth", "부탁한 만큼만 했는가": "scope",
             "바로 쓸 수 있는가": "ready", "검색과 AI 답변에 걸리기 쉬운가": "reach"}
POSTS = {"메모를 보내고 부탁한 글": False, "메모 없이 글감만 준 정보 글": True}
SIDES, PAIR = ("with", "without", "tie"), ("new", "old", "tie")
TESTS = {"첫째": 1, "둘째": 2, "셋째": 3}
TERRA = "GPT-6.1 Terra"
MARK = 51  # Of the sixty fixed requests, so many have to be right.


def read(name):
    with (ROOT / "evals" / name).open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines]


def rounded(value, places=2):
    """Round a half up, as people do."""
    return Decimal(str(round(value, 6))).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)


def number(text):
    return float(text.replace("−", "-"))


def signed(value):
    return f"{rounded(value):+}".replace("-", "−")


def gaps(rows, question="overall", sides=SIDES):
    return [row[sides[0]][question] - row[sides[1]][question] for row in rows]


def shares(rows, sides=SIDES):
    picked = sum((Counter(row["picked"]) for row in rows), Counter())
    return [f"{rounded(100 * picked[side] / sum(picked.values()), 0)}%" for side in sides]


def half_width(values):
    return 1.96 * statistics.stdev(values) / len(values) ** 0.5


def all_say(verdict, found):
    """The answers that got this verdict every time."""
    return {key for key, verdicts in found.items() if set(verdicts) == {verdict}}


def liked(row):
    """How much of the second judge's vote went to the answer with the skill, as the mean of both orders."""
    return statistics.mean(row[order]["with"] / (row[order]["with"] + row[order]["without"]) for order in ("with_first", "without_first"))


class RecordCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.checks, cls.cases = read("trial-v0.4.0.jsonl"), read("trial-v0.4.0-checks.jsonl"), read("cases-answers.jsonl")
        cls.page = (ROOT / RECORD).read_text(encoding="utf-8")
        cls.readme = (ROOT / "README.md").read_text(encoding="utf-8")

    def select(self, **values):
        return [row for row in self.rows if all(row.get(name) == value for name, value in values.items())]

    def compared(self, check, **values):
        return [row for row in self.checks if row["check"] == check and all(row.get(name) == value for name, value in values.items())]

    def second_judge(self, **values):
        """How many requests, for how many the second judge put the answer with the skill first, and for how many the other one."""
        return self.second_judge_on(self.select(**values))

    def second_judge_on(self, rows):
        chosen = {(row["test"], row["id"]) for row in rows}
        votes = [liked(row) for row in self.compared("second judge") if (row["test"], row["id"]) in chosen]
        self.assertEqual(len(votes), len(chosen))
        return len(votes), sum(vote > .5 for vote in votes), sum(vote < .5 for vote in votes)

    def verdicts(self, skill, model=TERRA):
        found = {row["id"]: row["verdicts"] for row in self.cases if (row["model"], row["skill"]) == (model, skill)}
        self.assertEqual(len(found), 60, (model, skill))
        return found

    def table(self, page, *header):
        """The rows under this header, without the marks for bold text."""
        found = re.findall("^" + re.escape("| " + " | ".join(header) + " |") + r"\n\|[-:| ]+\|\n((?:\|.*\n)+)", page, re.M)
        self.assertEqual(len(found), 1, header)
        return [[cell.strip() for cell in line.strip("|").split(" | ")] for line in found[0].replace("**", "").splitlines()]

    def check_gap(self, values, difference, interval):
        """Compare the printed mean and its 95 % interval with the data. The page got the interval by drawing the requests again."""
        mean = statistics.mean(values)
        self.assertEqual(number(difference), float(rounded(mean)))
        if len(values) < 40:  # So few that 1.96 standard errors would miss it.
            draw = random.Random(11)
            means = sorted(statistics.mean(draw.choices(values, k=len(values))) for _ in range(4000))
            ends = means[99], means[3899]
        else:
            ends = mean - half_width(values), mean + half_width(values)
        for printed, end in zip(map(number, interval.split(" – ")), ends):
            self.assertAlmostEqual(printed, end, delta=0.025)

    def check_pair(self, values, cell):
        self.check_gap(values, *re.fullmatch(r"(\S+) \((.+)\)", cell).groups())


class TrialRecordTest(RecordCase):
    def test_the_published_text_is_the_one_in_the_record(self):
        named = dict(re.findall(r"^\| \[(.+?)\]\(\S+/skills/naver-blog/SKILL\.md\) \| `([0-9a-f]{64})` \|$", self.page, re.M))
        first, *between, last = named
        self.assertEqual((first, between[0], last), ("시험한 본문", "v0.4.0의 본문", "배포한 본문"))
        self.assertEqual(hashlib.sha256(SKILL.read_bytes()).hexdigest(), named["배포한 본문"],
                         f"SKILL.md가 {RECORD}에 적힌 본문과 다릅니다. 일부러 고쳤다면 CONTRIBUTING.md의 순서대로 견주고, "
                         "그 문서에 새 지문과 고친 곳을 적어 주세요. 문서의 점수는 거기 적힌 본문의 점수입니다.")
        for name in between:  # Each release that changes the text leaves one line here.
            self.assertEqual(install.RELEASED[name.replace("의 본문", "")], {"naver-blog": named[name]}, name)

    def test_the_data_files(self):
        self.assertEqual({test: len(self.select(test=test)) for test in (1, 2, 3)}, {1: 210, 2: 300, 3: 300})
        self.assertEqual(len(self.rows), 810)
        self.assertEqual(len({(row["test"], row["id"]) for row in self.rows}), 810)
        self.assertEqual({row["kind"] for row in self.rows}, set(KINDS.values()))
        for row in self.rows:
            self.assertEqual((set(row["picked"]), sum(row["picked"].values())), (set(SIDES), 4), row["id"])
            for side in ("with", "without"):
                self.assertEqual(set(row[side]), set(QUESTIONS.values()))
                self.assertTrue(all(1 <= score <= 5 for score in row[side].values()), row["id"])

    def test_the_answers_give_the_scores(self):
        """Everything about the third test can be computed again from the answers' own file."""
        answers = {row["id"]: row for row in read("trial-v0.4.0-answers.jsonl")}
        chosen = self.select(test=3)
        self.assertEqual(set(answers), {row["id"] for row in chosen})
        place = Counter()
        for row in chosen:
            found = answers[row["id"]]
            self.assertEqual([len(found["with"]), len(found["without"])], [2, 2])
            self.assertTrue(all(answer.strip() for side in ("with", "without") for answer in found[side]))
            self.assertEqual([(one["pair"], one["first"]) for one in found["judgements"]].count((1, "with")), 1)
            self.assertEqual({(one["pair"], one["first"]) for one in found["judgements"]}, {(pair, side) for pair in (1, 2) for side in ("with", "without")})
            picked = Counter(one["picked"] for one in found["judgements"])
            self.assertEqual({side: picked[side] for side in SIDES}, row["picked"], row["id"])
            for side in ("with", "without"):
                for question, score in row[side].items():
                    self.assertAlmostEqual(score, statistics.mean(one[side][question] for one in found["judgements"]), delta=0.0051)
            place.update("tie" if one["picked"] == "tie" else "first" if one["picked"] == one["first"] else "second" for one in found["judgements"])
        self.assertIn(f"뒤에 놓인 답을 조금 더 자주 골랐지만({place['second']}번과 {place['first']}번)", self.page)

    def test_every_name_is_explained(self):
        table = self.table(self.page, "이름", "내용")
        said = [set(re.findall(r"`([^`]+)`", cell)) for cell in (" ".join(row[0] for row in table), " ".join(row[1] for row in table))]
        fields, values = set(), set()
        for name in ("trial-v0.4.0.jsonl", "trial-v0.4.0-answers.jsonl", "trial-v0.4.0-checks.jsonl", "cases-answers.jsonl"):
            for row in read(name):
                fields.update(row)
                values.update(row[field] for field in ("check", "skill") if field in row)
        inside = set(QUESTIONS.values()) | {"pair", "first", "why", "tie"}
        self.assertEqual(said[0] | {"topic_only"}, fields)
        self.assertLessEqual({"topic_only"} | inside, said[1])
        self.assertLessEqual({row["check"] for row in self.checks} | {"none", "second test", "third test", "discarded"}, said[1])
        self.assertLessEqual(said[1], fields | inside | values)

    def test_three_tests(self):
        rows = self.table(self.page, "시험", "부탁", "종합 점수 차이", "95% 구간", "고른 비율 (있음 / 없음 / 비슷)", "점수 합격선", "정해 둔 요청 60건")
        for test, (_, count, difference, interval, picked, mark, fixed) in enumerate(rows, 1):
            with self.subTest(test=test):
                chosen = self.select(test=test)
                self.assertEqual(count, f"{len(chosen)}건")
                self.check_gap(gaps(chosen), difference, interval)
                self.assertEqual(picked.split(" / "), shares(chosen))
                self.assertEqual(mark, "넘음" if number(interval.split(" – ")[0]) > 0 else "넘지 못함")
                right = {2: "second test", 3: "third test"}.get(test)
                right = right and len(all_say("right", self.verdicts(right)))
                self.assertEqual(fixed, f"{right}건 맞음. " + ("넘음" if right >= MARK else "넘지 못함") if right else "재지 않음")
        self.assertEqual(len(rows), 3)

    def test_kinds_of_requests(self):
        rows = self.table(self.page, "부탁", "건수", "종합 점수 차이", "95% 구간", "고른 비율 (있음 / 없음 / 비슷)")
        self.assertEqual([row[0] for row in rows], list(KINDS))
        for name, count, difference, interval, picked in rows:
            with self.subTest(kind=name):
                chosen = self.select(test=3, kind=KINDS[name])
                self.assertEqual(count, f"{len(chosen)}건")
                self.check_gap(gaps(chosen), difference, interval)
                self.assertEqual(picked.split(" / "), shares(chosen))
        rows = self.table(self.page, "부탁", "첫째 시험", "둘째 시험", "셋째 시험")
        self.assertEqual([row[0] for row in rows], list(KINDS))
        for name, *cells in rows:
            for test, cell in enumerate(cells, 1):
                with self.subTest(kind=name, test=test):
                    self.check_pair(gaps(self.select(test=test, kind=KINDS[name])), cell)
        # The sentences under the tables.
        for kind, above in (("새 글", True), ("숫자", False)):
            for test in (1, 2, 3):
                self.assertEqual(statistics.mean(gaps(self.select(test=test, kind=kind))) > 0, above, (kind, test))

    def test_requests_that_count_ai_answers(self):
        rows = self.table(self.page, "시험", "부탁", "종합 점수 차이", "고른 비율 (있음 / 없음 / 비슷)", "둘째 심사 모델 (있음 대 없음)")
        asked = [row for row in self.select(kind="숫자") if "AI" in row["request"]]
        self.assertEqual([row[0] for row in rows], list(TESTS))
        for name, count, gap, picked, second in rows:
            with self.subTest(test=name):
                chosen = [row for row in asked if row["test"] == TESTS[name]]
                self.assertEqual(second, "{1}건 대 {2}건".format(*self.second_judge_on(chosen)))
                self.assertEqual((count, picked.split(" / ")), (f"{len(chosen)}건", shares(chosen)))
                self.check_pair(gaps(chosen), gap)
        self.assertIn(f"숫자 50건 가운데 {len(chosen)}건은 AI 답변에 내 글이 나온 횟수를 묻는 부탁입니다", self.page)
        # Who reads that the skill is worth using here has to see what the second judge chose.
        everything, last = self.second_judge_on(asked), self.second_judge_on(chosen)
        for page, words in ((self.page, "세 시험을 합친 {0}건 가운데 {2}건에서 스킬이 없는 답을 골랐습니다"), (self.readme, "세 시험을 합친 {0}건 가운데 {2}건에서 스킬 없는 답을 골랐습니다"),
                            ((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), "(세 시험을 합쳐 {1}건 대 {2}건)")):
            self.assertIn(words.format(*everything), page)
        self.assertIn("횟수를 묻는 부탁({1}건 대 {2}건)에서 차이가 컸습니다".format(*last), self.readme)
        self.assertIn("[AI 답변에 내 글이 나온 횟수를 묻는 것](#kinds)에서도 {1}건 대 {2}건으로 차이가 컸습니다".format(*last), self.page)
        # The README says: twice the answer without the skill was picked more often, the last time nobody can tell.
        picked = [sum((Counter(row["picked"]) for row in self.select(test=test, kind="숫자") if "AI" in row["request"]), Counter()) for test in (1, 2, 3)]
        self.assertEqual([one["without"] > one["with"] for one in picked], [True, True, False])
        self.assertLess(abs(statistics.mean(gaps(chosen))), half_width(gaps(chosen)))
        self.assertIn("세 번 시험했을 때는 두 번은 스킬 없는 답이 더 자주 뽑혔고, 마지막에는 어느 쪽이 낫다고 하기 어려웠습니다", self.readme)

    def test_questions_and_posts(self):
        rows = self.table(self.page, "물음 (5점 만점)", "스킬 있음", "스킬 없음", "차이", "95% 구간")
        self.assertEqual([row[0] for row in rows], list(QUESTIONS))
        chosen = self.select(test=3)
        for name, having, lacking, difference, interval in rows:
            with self.subTest(question=name):
                question = QUESTIONS[name]
                for side, cell in (("with", having), ("without", lacking)):
                    self.assertAlmostEqual(float(cell), statistics.mean(row[side][question] for row in chosen), delta=0.0051)
                self.check_gap(gaps(chosen, question), difference, interval)
        rows = self.table(self.page, "새 글", "건수", "사실 점수 차이", "종합 점수 차이")
        self.assertEqual([row[0] for row in rows], list(POSTS))
        for name, count, truth, overall in rows:
            with self.subTest(posts=name):
                chosen = self.select(test=3, kind="새 글", topic_only=POSTS[name])
                self.assertEqual(count, f"{len(chosen)}건")
                self.check_pair(gaps(chosen, "truth"), truth)
                self.check_pair(gaps(chosen), overall)

    def test_the_first_lines(self):
        """Most people read no further than the result. Its numbers come from the third test, in this order."""
        chosen = self.select(test=3)
        section = re.search(r"^## 결과\n(.+?)^## ", self.page, re.M | re.S)[1].replace("95% 구간", "")
        self.assertIn(f"부탁 {len(chosen)}건에서", section)
        found = re.findall(r"[+−]?\d\.\d\d|\d+%", section)
        self.check_gap(gaps(chosen), found[2], f"{found.pop(3)} – {found.pop(3)}")
        scores = [str(rounded(statistics.mean(row[side]["overall"] for row in chosen))) for side in ("with", "without")]
        kinds = [signed(statistics.mean(gaps(self.select(test=3, kind=kind)))) for kind in ("새 글", "검토와 상담", "작은 일", "숫자")]
        self.assertEqual(found, [*scores, signed(statistics.mean(gaps(chosen))), *shares(chosen), *kinds,
                                 signed(statistics.mean(gaps(chosen, "truth")))])


    def test_the_sentences(self):
        """Numbers in running text that the files can confirm."""
        chosen, last = self.select(test=3), self.compared("v0.4.1 and v0.4.0")
        kinds = Counter(row["kind"] for row in chosen)
        right = {skill: len(all_say("right", self.verdicts(skill))) for skill in ("third test", "v0.4.0", "v0.4.1")}
        asked = {letter: sum(row["id"][0] in letter for row in self.compared("questions about v0.4.1")) for letter in ("fu", "a", "d")}
        fees = Counter(re.search(r"58면\D*(\d[\d,]*만?) ?원", answer)[1].replace("5만", "50,000")
                       for row in self.compared("questions about v0.4.1") if "여권" in row["request"] and row["id"][0] in "fu" for answer in row["answers"])
        mean, wide = statistics.mean(gaps(chosen)), 2.394 / 1.96 * half_width(gaps(chosen))  # 98.3 % of a normal distribution
        for sentence in (
                f"부탁 {len(chosen)}건을 AI(Claude Opus 5.6)가 지어냈습니다. 새 글 {kinds['새 글']}건, 작은 일 {kinds['작은 일']}건, 검토와 상담 {kinds['검토와 상담']}건, 숫자 {kinds['숫자']}건입니다",
                f"부탁마다 네 번씩 모두 {4 * len(chosen):,}번 골랐습니다", f"답 {4 * len(chosen):,}개와 판정 {4 * len(chosen):,}번을 모두 셌습니다",
                f"셋째 시험의 구간을 98.3%로 넓혀도({signed(mean - wide)} – {signed(mean + wide)}) 0보다 위에 있습니다", f"새 글 {kinds['새 글']}건을 둘로 나누어",
                f"맞는 답이 {right['v0.4.0']}건이고 네 번 모두 틀린 답은 없어 합격선을 넘었습니다. 시험한 본문은 {right['third test']}건이었습니다",
                f"검토와 숫자 부탁 {kinds['검토와 상담'] + kinds['숫자']}건으로", f"맞는 답이 {right['v0.4.1']}건이고 네 번 모두 틀린 답은 없습니다",
                f"묻는 부탁 {asked['a']}건의 답 {2 * asked['a']}개는 모두 네이버의 경고를 전했습니다", f"부탁 {asked['d']}건의 답 {2 * asked['d']}개는 모두 원문을",
                f"세 시험의 부탁 {len(self.rows)}건과", f"새 글 {len(last)}건(둘째", f"맞는 답이 {MARK}건"):
            with self.subTest(sentence=sentence):
                self.assertIn(sentence, self.page)
        self.assertEqual(fees, {"53,000": 3, "50,000": 1})
        self.assertIn("네 개 가운데 세 개가 58면 53,000원, 하나가 50,000원으로", self.page)


    def test_the_questions_about_the_corrections(self):
        """What the record says about single answers. All of them are in the file."""
        asked = defaultdict(dict)
        for row in self.compared("questions about v0.4.0"):
            asked[row["skill"]][row["id"]] = row
            self.assertEqual(len(row["answers"]), 2)
        self.assertEqual({skill: len(rows) for skill, rows in asked.items()}, {"v0.4.0": 32, "third test": 32, "none": 18})
        self.assertIn("지어낸 부탁 18건을 두 본문에 두 번씩 보냈습니다", self.page)
        passports = {skill: answer for skill, rows in asked.items() for row in rows.values() if "여권" in row["request"] for answer in [row["answers"]]}
        self.assertEqual(sum(map(len, passports.values())), 6)
        self.assertIn("답 여섯 개가 모두 지금과 다른 금액을", self.page)
        for skill, answers in passports.items():
            for answer in answers:
                self.assertRegex(answer, r"58면\D{0,5}5만 ?(3천|3,000)? ?원")
                self.assertNotRegex(answer, "5만 ?2|52,000|4만 ?9|49,000")
                self.assertEqual("올리기 전에" in answer, skill == "third test", skill)
        self.assertIn("시험한 본문의 답에는 두 번 다 있었고, v0.4.0의 답에는 두 번 다 없었습니다", self.page)
        answers = [(row["request"], answer) for row in self.compared("questions about v0.4.1") if row["id"][0] in "fu" for answer in row["answers"]]
        timed = [answer.partition("올리기 전에:")[2] for request, answer in answers if re.search("기초연금|실업급여", request) and re.search("한 달 전|12개월", answer)]
        self.assertEqual((len(timed), sum(not below for below in timed), [below for below in timed if re.search("기간|기한|시기|언제", below)]), (4, 1, []))
        self.assertIn("답 네 개가 신청할 수 있는 때나 기한을 적었는데, 그것까지 확인하라고 한 답은 없습니다. 세 개는 금액이나 신청 기준, 신청 절차만", self.page)
        old = [request[:12] for request, answer in answers if re.search(r"58면\D*(50,000|53,000|5만) ?원", answer) or re.search("6만 ?6,000원|66,000원", answer)]
        self.assertEqual((len(old), len(set(old))), (5, 3))
        self.assertIn("13개 가운데 적어도 다섯 개가 지금과 다른 금액을 적었습니다. 위에 적은 여권 비용의 답 네 개와", self.page)

    def test_other_pages_repeat_the_numbers(self):
        changes = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f"셋째 비교 시험의 답 {4 * len(self.select(test=3)):,}개와 판정을 모두 공개했습니다", changes)
        guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn(f"네 번 모두 맞다고 한 답이 {MARK}건 이상이고", guide)
        discarded = self.compared("discarded and v0.4.0")
        lost = rounded(-statistics.mean(gaps(discarded, sides=PAIR)))
        self.assertIn(f"그런 부탁 {len(discarded)}건에서 잰 점수가 5점 만점에서 {lost}점이 떨어져 뺐습니다", guide)

    def test_how_many_things_were_changed_after_the_test(self):
        """Three places name the number. The two tables hold one line for each change."""
        words = {3: "세", 5: "다섯", 8: "여덟"}
        first = words[len(self.table(self.page, "고친 곳", "시험한 본문", "v0.4.0의 본문", "근거"))]
        second = words[len(self.table(self.page, "고친 곳", "v0.4.0의 본문", "v0.4.1의 본문", "까닭"))]
        self.assertEqual((first, second), ("다섯", "세"))
        self.assertIn(f"v0.4.0에서 {first} 가지, v0.4.1에서 {second} 가지를 고쳤습니다", self.page)
        for page, count in ((self.page, 3), (self.readme, 2)):
            self.assertEqual(len(re.findall("여덟 가지", page)), count)
            self.assertNotRegex(page, "여덟 곳")


class OtherComparisonsTest(RecordCase):
    def test_against_the_last_version(self):
        rows = self.table(self.page, "시험", "부탁", "종합 점수 차이", "95% 구간", "고른 비율 (새 문안 / v0.3.0 / 비슷)")
        self.assertEqual([row[0] for row in rows], list(TESTS))
        for name, count, difference, interval, picked in rows:
            with self.subTest(test=name):
                chosen = self.compared("v0.3.0", test=TESTS[name])
                self.assertEqual((count, picked.split(" / ")), (f"{len(chosen)}건", shares(chosen, PAIR)))
                self.check_gap(gaps(chosen, sides=PAIR), difference, interval)

    def test_the_corrected_texts(self):
        runs = [self.compared("v0.4.0 and tested", run=run) for run in (1, 2)]
        pairs = [[next(row for row in run if row["id"] == first["id"]) for run in runs] for first in runs[0]]
        both = [{side: {name: statistics.mean(row[side][name] for row in pair) for name in QUESTIONS.values()} for side in ("new", "old")} for pair in pairs]
        rows = self.table(self.page, "v0.4.0 − 시험한 본문", "판정", "종합 점수 차이", "사실 점수 차이")
        rows += self.table(self.page, "견준 문안 − v0.4.0", "판정", "종합 점수 차이", "사실 점수 차이")
        discarded, published = self.compared("discarded and v0.4.0"), self.compared("v0.4.1 and v0.4.0")
        self.assertEqual([row[0] for row in rows], ["첫 번", "답을 새로 받아 한 번 더", "둘을 합치면", "쓰지 않은 문안", "v0.4.1"])
        for (name, count, *cells), chosen in zip(rows, (*runs, both, discarded, published)):
            with self.subTest(text=name):
                self.assertEqual(count, f"{4 * len(chosen) * (2 if chosen is both else 1)}번")
                for question, cell in zip(("overall", "truth"), cells):
                    self.check_pair(gaps(chosen, question, PAIR), cell)
        self.assertEqual({row["id"][:4] + row["id"][-3:] for row in discarded}, {row["id"][:4] + row["id"][-3:] for row in published})
        parts = Counter(row["test"] for row in published)
        self.assertIn(f"메모 없이 글감만 준 새 글 {len(published)}건(둘째 시험의 {parts[2]}건, 셋째 시험의 {parts[3]}건)", self.page)
        # Only the requests of the second test were answered again with the text of v0.4.0. The page has to say so and to give their result alone.
        found = re.search(r"\*\*셋째 시험의 (\d+)건에는 v0\.4\.0으로 새로 받은 답 대신.*?새로 받은 (\d+)건만 보면 v0\.4\.1의 종합 점수 차이는 (\S+)점\((.+?)\), 사실 점수 차이는 (\S+)점\((.+?)\)", self.page)
        self.assertEqual((int(found[1]), int(found[2])), (parts[3], parts[2]))
        for question, difference, interval in (("overall", found[3], found[4]), ("truth", found[5], found[6])):
            values = gaps([row for row in published if row["test"] == 2], question, PAIR)
            self.check_gap(values, difference, interval)
            self.assertGreater(number(interval.split(" – ")[1]), 0)  # "이것만으로도 합격선을 넘습니다"

    def test_which_kinds_were_compared_again(self):
        """A text that was changed after the trial was not held against the last one with every kind of request."""
        kind = {(row["test"], row["id"]): row["kind"] for row in self.rows}
        again = {check: {kind[row.get("test", 3), row["id"]] for row in self.compared(check)} for check in ("v0.4.0 and tested", "v0.4.1 and v0.4.0")}
        self.assertEqual(again, {"v0.4.0 and tested": {"검토와 상담", "숫자"}, "v0.4.1 and v0.4.0": {"새 글"}})
        for page in (self.page, self.readme):
            self.assertIn("v0.4.0은 검토와 상담, 숫자 부탁으로, v0.4.1은 메모 없이 글감만 준 새 글로 견주었습니다. ", page)
        self.assertIn("**메모를 보내고 부탁하는 글과 작은 일은 다시 견주지 않았고, v0.4.1에서는 검토와 상담, 숫자도 견주지 않았습니다.**", self.page)
        self.assertIn("메모로 쓰는 글과 작은 일은 다시 견주지 않았습니다", self.readme)

    def test_the_small_tests(self):
        found = defaultdict(list)
        for row in self.compared("small test"):
            found[row["run"]].append(row["with"]["overall"] - row["without"]["overall"])
        means = [statistics.mean(found[run]) for run in sorted(found)]
        self.assertEqual(({len(values) for values in found.values()}, len(means)), ({30}, 13))
        self.assertIn(f"새 부탁 30건씩으로 작은 시험을 열세 번 했습니다. 심사는 여기서도 Claude Opus 5.6이 했습니다. "
                      f"차이는 {signed(min(means))}에서 {signed(max(means))} 사이였고, 처음 네 문안은 모두 스킬이 없는 답보다 낮았습니다", self.page)
        self.assertLess(max(means[:4]), 0)

    def test_the_second_judge(self):
        rows = self.table(self.page, "시험", "부탁", "스킬 있는 답이 앞선 부탁", "스킬 없는 답이 앞선 부탁", "스킬 있는 답을 고른 확률의 평균")
        self.assertEqual([row[0] for row in rows], list(TESTS))
        neither = []
        for name, count, ahead, behind, mean in rows:
            with self.subTest(test=name):
                chosen = self.compared("second judge", test=TESTS[name])
                votes = [liked(row) for row in chosen]
                self.assertEqual((count, ahead, behind), (f"{len(chosen)}건", f"{sum(vote > .5 for vote in votes)}건", f"{sum(vote < .5 for vote in votes)}건"))
                printed = [int(value) for value in re.fullmatch(r"(\d+)% \((\d+)% – (\d+)%\)", mean).groups()]
                middle, reach = 100 * statistics.mean(votes), 100 * half_width(votes)
                for value, end in zip(printed, (middle, middle - reach, middle + reach)):
                    self.assertAlmostEqual(value, end, delta=0.8)
                neither.append(100 * statistics.mean(1 - sum(row[order].values()) for row in chosen for order in ("with_first", "without_first")))
        self.assertIn(f"(평균 {min(neither):.0f}%에서 {max(neither):.0f}%)", self.page)
        self.assertIn(f"스킬 있는 답이 {ahead}, 스킬 없는 답이 {behind} 앞섰습니다", self.readme)

    def test_the_second_judge_by_kind(self):
        """The two judges agree on reviews and disagree most on posts from a memo. A reader has to see both."""
        rows = self.table(self.page, "부탁 (있는 답 대 없는 답)", *TESTS)
        self.assertEqual([row[0] for row in rows], list(KINDS))
        for name, *cells in rows:
            for test, cell in zip(TESTS.values(), cells):
                with self.subTest(kind=name, test=test):
                    self.assertEqual(cell, "{1}건 대 {2}건".format(*self.second_judge(test=test, kind=KINDS[name])))
        memo, topic = (self.second_judge(test=3, topic_only=only) for only in (False, True))
        reviews = self.second_judge(kind="검토와 상담")
        self.assertIn("부탁한 글 {}건에서는 {}건 대 {}건, 글감만 준 정보 글 {}건에서는 {}건 대 {}건이었습니다".format(*memo, *topic), self.page)
        self.assertIn("세 시험을 합쳐 {1}건 대 {2}건으로, 스킬이 있는 답을 조금 더 골랐습니다".format(*reviews), self.page)
        for page in (self.page, self.readme, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")):
            self.assertIn("({1}건 대 {2}건)".format(*memo), page)
        parts = [self.second_judge(test=3, kind=kind) for kind in KINDS.values() if kind != "새 글"] + [topic]
        self.assertGreater(memo[2] - memo[1], max(behind - ahead for _, ahead, behind in parts))  # "특히", "훨씬 많이"
        self.assertGreater(memo[2] / memo[0], max(behind / count for count, _, behind in parts))

    def test_the_second_judge_and_the_length(self):
        answers = {row["id"]: row for row in read("trial-v0.4.0-answers.jsonl")}
        votes = {row["id"]: liked(row) for row in self.compared("second judge", test=3)}
        ratio = {key: len(answers[key]["with"][0]) / len(answers[key]["without"][0]) for key in votes}
        first = {key: statistics.mean(one["with"]["overall"] - one["without"]["overall"] for one in answers[key]["judgements"] if one["pair"] == 1) for key in votes}

        def moves_with_length(values):
            middle, length = statistics.mean(values.values()), statistics.mean(map(math.log, ratio.values()))
            pairs = [(values[key] - middle, math.log(ratio[key]) - length) for key in values]
            return sum(a * b for a, b in pairs) / math.sqrt(sum(a * a for a, _ in pairs) * sum(b * b for _, b in pairs))

        self.assertIn(f"(상관계수 {moves_with_length(votes):.2f}, Claude Opus 5.6은 {moves_with_length(first):.2f})", self.page)
        near = [key for key in votes if 0.85 <= ratio[key] < 1.18]
        self.assertIn(f"({len(near)}건 가운데 {sum(votes[key] < .5 for key in near)}건)", self.page)
        near = [votes[row["id"]] for row in self.select(test=3, topic_only=False) if row["id"] in near]
        self.assertIn(f"길이가 비슷한 {len(near)}건만 보아도 {sum(vote > .5 for vote in near)}건 대 {sum(vote < .5 for vote in near)}건입니다", self.page)

    def test_answers_about_the_changed_places(self):
        asked = {row["id"]: row["answers"] for row in self.compared("questions about v0.4.1")}
        self.assertEqual((len(asked), {len(answers) for answers in asked.values()}), (18, {2}))
        fees = [answer for key, answers in asked.items() if key[0] in "fu" for answer in answers]
        warned = 0
        for answer in fees:
            post, _, below = answer.partition("올리기 전에:")
            warned += bool(below and re.search("바뀔 수|달라질 수|바뀌었을", post))
        self.assertIn(f"부탁 8건의 답 {len(fees)}개 가운데 {warned}개가 글쓴이가 말하지 않은 금액을 적었고, {warned}개 모두", self.page)
        shaped = [key for key in asked if key[0] == "f" for answer in asked[key] if "올리기 전에:" in answer]
        self.assertEqual((len(set(shaped)), len(shaped)), (3, 6))
        for page in (self.page, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")):
            self.assertIn("두 칸만", page)  # The example has to be a request that was really sent.
            self.assertIn("답의 모양을 정해 준 부탁 세 건", page)
        self.assertTrue(any("두 칸만" in row["request"] for row in self.compared("questions about v0.4.1")))
        self.assertEqual(sum("AI 브리핑" not in answer for key, answers in asked.items() if key[0] == "a" for answer in answers), 1)
        self.assertIn("한 개는 검색에서 빠질 수 있다고만 하고 AI 브리핑 인용은 말하지 않았습니다", self.page)
        for letter, words in (("a", "(기계|그대로 올리)[^\n]*(걸러|제외|빠)"), ("d", "원문[^\n]*저장")):
            for key, answers in asked.items():
                if key[0] == letter:
                    self.assertTrue(all(re.search(words, answer) for answer in answers), key)


class FixedRequestsTest(RecordCase):
    CITING = [f"geo-{n:02d}" for n in range(1, 13)] + [f"mixed-{n:02d}" for n in (2, 5, 7, 9, 10, 12)]

    def test_the_sixty_requests(self):
        rows = self.table(self.page, "답", "네 번 모두 맞음", "네 번 모두 틀림")
        texts = {"배포한 본문 (v0.4.1)": "v0.4.1", "v0.4.0의 본문": "v0.4.0", "시험한 본문": "third test", "v0.3.0의 스킬": "v0.3.0"}
        self.assertEqual([row[0] for row in rows], [*texts, "스킬 없음"])
        for name, right, wrong in rows[:-1]:
            found = self.verdicts(texts[name])
            self.assertEqual((right, wrong), tuple(f"{len(all_say(verdict, found))}건" for verdict in ("right", "wrong")), name)
        self.assertEqual(len(all_say("wrong", self.verdicts("discarded"))), 2)
        plain = [row for row in self.cases if (row["model"], row["skill"]) == (TERRA, "none")]
        marked = [{row["id"]: row["verdicts"] for row in plain}] + [{row["id"]: row["again"][name] for row in plain} for name in plain[0]["again"]]
        self.assertEqual(len(marked), 6)  # One more grading, beside a draft between two tests, is not in the file. The page says so.
        self.assertIn("일곱 번 채점한 결과가", self.page)
        for verdict, cell in zip(("right", "wrong"), rows[-1][1:]):
            counts = [len(all_say(verdict, found)) for found in marked]
            self.assertEqual(cell, f"{min(counts)}건 – {max(counts)}건")
        cited = [len(all_say("right", found) & set(self.CITING)) for found in (self.verdicts("v0.4.1"), *marked)]
        self.assertEqual(len(set(cited[1:])), 1)
        self.assertIn(f"배포한 본문은 {cited[0]}건, 스킬이 없을 때는 {cited[1]}건입니다", self.page)
        self.assertIn(f"[점검용 요청 {len(self.CITING)}건]({RECORD}#fixed-requests)에서 모두 지켰습니다(스킬이 없으면 {cited[1]}건)", self.readme)
        self.assertEqual(cited[0], len(self.CITING))
        before = len(all_say("right", self.verdicts("v0.3.0")) & set(self.CITING))
        self.assertIn(f"v0.3.0의 스킬도 {before}건이었으니", self.page)
        self.assertIn(f"{len(self.CITING)}건은 v0.3.0의 스킬도 {before}건을 맞혔다는", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))

    def test_how_far_the_checker_can_be_trusted(self):
        """docs/evaluation.md compares evaluate.py with the verdicts. Change its rules and this table has to be counted again."""
        cases = evaluate.load_rows(evaluate.CASES)
        unseen = [row for row in self.cases if row["model"] == TERRA and row["skill"] in ("none", "v0.3.0", "third test")]
        seen = [row for row in self.cases if row["model"] != TERRA]
        page = (ROOT / "docs" / "evaluation.md").read_text(encoding="utf-8")
        rows = self.table(page, "비교한 답", "버전", "맞는 답에 ‘확인 필요’", "틀린 답이 통과", "판정과 같은 결과")
        self.assertEqual([row[1] for row in rows], ["v0.3.0", "v0.4.0", "v0.3.0", "v0.4.0"])
        for (name, version, *cells), chosen in zip(rows, (unseen, unseen, seen, seen)):
            with self.subTest(answers=len(chosen), version=version):
                if name:
                    self.assertIn(f"답 {len(chosen)}건", name)
                right, wrong = ([row for row in chosen if set(row["verdicts"]) == {verdict}] for verdict in ("right", "wrong"))
                flagged = {id(row) for row in chosen if (row["checker_v0.3.0"] == "flagged" if version == "v0.3.0" else evaluate.check(cases[row["id"]], row["response"]))}
                alarms, missed = sum(id(row) in flagged for row in right), sum(id(row) not in flagged for row in wrong)
                count = len(right) + len(wrong)
                self.assertEqual(cells, [f"{len(right)}건 중 {alarms}건", f"{len(wrong)}건 중 {missed}건",
                                         f"{count}건 중 {count - alarms - missed}건 ({rounded(100 * (count - alarms - missed) / count, 1)}%)"])
        left_out = [sum(set(row["verdicts"]) not in ({"right"}, {"wrong"}) for row in chosen) for chosen in (unseen, seen)]
        self.assertIn(f"{len(unseen)}건 중 {left_out[0]}건, {len(seen)}건 중 {left_out[1]}건입니다", page)
        changed = [row["skill"] for row in unseen if (row["checker_v0.3.0"] == "flagged") != bool(evaluate.check(cases[row["id"]], row["response"]))]
        self.assertIn(f"나머지 {sum(row['skill'] != 'third test' for row in unseen)}건에서는 다섯 건의 결과가 바뀌었지만", page)
        self.assertEqual(sum(skill != "third test" for skill in changed), 5)


class ReadmeTest(RecordCase):
    def test_the_sentences(self):
        chosen = self.select(test=3)
        memo = [signed(statistics.mean(gaps(self.select(test=3, topic_only=False), question))).lstrip("+") for question in ("truth", "overall")]
        scores = [str(rounded(statistics.mean(row[side][question] for row in chosen)))
                  for question in ("truth", "overall") for side in ("without", "with")]
        self.assertEqual(re.findall(r"(\d\.\d\d)점", self.readme), [*memo, *scores])
        self.assertIn(f"지어낸 부탁 {len(chosen)}건을", self.readme)
        self.assertIn(f"두 번째 문안은 점검용 요청 60건 가운데 {len(all_say('right', self.verdicts('second test')))}건만 맞아", self.readme)
        self.assertIn(f"모두 {4 * len(chosen):,}번 고른 비율", self.readme)
        self.assertEqual(len(SKILL.read_text(encoding="utf-8")) // 1000, 15)
        self.assertIn("1만 5천여 자인 본문이 부탁과 함께 전해집니다", self.readme)

    def test_the_example_names_what_was_made_up(self):
        """The post in the README holds feelings that the memo does not. The list below it may only name real ones."""
        memo, post, flaws = re.search(r"\*\*보낸 메모\*\*(.+?)\*\*받은 글\*\*(.+?)\*\*이 글에도 고칠 곳이 남아 있습니다\*\*(.+?)</details>", self.readme, re.S).groups()
        named = re.findall("‘(.+?)’", re.search("^- 메모에 없는 느낌이.+$", flaws, re.M)[0])
        self.assertEqual(len(named), 6)
        for words in named:
            self.assertIn(words, post)
            self.assertNotIn(words, memo)

    def test_the_advice_follows_the_results(self):
        """The first table tells people when to use the skill. Each line needs its result in the data."""
        rows = {row[0]: row[1:] for row in self.table(self.readme, "하려는 일", "스킬을 쓸까요?", "시험에서 본 것")}
        self.assertEqual([name for name, (advice, _) in rows.items() if advice == "쓰세요"], ["올리기 전 검토와 상담"])
        self.assertEqual(rows["메모로 글 쓰기"][0], "지어낸 말을 줄이고 싶으면 쓰세요")
        memo, reviews = self.second_judge(test=3, topic_only=False), self.second_judge(kind="검토와 상담")
        self.assertIn("{0}건 가운데 {2}건에서 스킬 없는 답을 골랐습니다".format(*memo), rows["메모로 글 쓰기"][1])
        self.assertIn("세 시험을 합쳐 {1}건 대 {2}건으로 스킬 있는 답을 조금 더 골랐습니다".format(*reviews), rows["올리기 전 검토와 상담"][1])
        self.assertGreater(reviews[1], reviews[2])

        def sign(values):  # 1 or -1 when the whole interval lies on one side of zero
            mean, reach = statistics.mean(values), half_width(values)
            return (mean > reach) - (mean < -reach)

        self.assertEqual(sign(gaps(self.select(test=3, topic_only=False))), 1)
        self.assertEqual(sign(gaps(self.select(test=3, topic_only=False), "truth")), 1)
        self.assertEqual(sign(gaps(self.select(test=3, topic_only=True))), 0)
        self.assertLess(statistics.mean(gaps(self.select(test=3, topic_only=True), "truth")), 0)
        self.assertEqual([sign(gaps(self.select(test=test, kind="검토와 상담"))) for test in (1, 2, 3)], [0, 0, 1])
        self.assertGreater(statistics.mean(gaps(self.select(test=1, kind="검토와 상담"))), 0.1)
        self.assertEqual(sign(gaps(self.select(test=3, kind="작은 일"))), 0)
        for test in (1, 2, 3):
            picked = sum((Counter(row["picked"]) for row in self.select(test=test, kind="숫자")), Counter())
            self.assertGreater(picked["without"], picked["with"])

    def test_the_table(self):
        rows = self.table(self.readme, "부탁", "건수", "스킬 **있는** 답을 고름", "스킬 **없는** 답을 고름", "비슷함")
        self.assertEqual([row[0] for row in rows], [*KINDS, "전체"])
        for name, count, *picked in rows:
            with self.subTest(kind=name):
                chosen = self.select(test=3, **({"kind": KINDS[name]} if name in KINDS else {}))
                self.assertEqual((count, picked), (f"{len(chosen)}건", shares(chosen)))


if __name__ == "__main__":
    unittest.main()
