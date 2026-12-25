"""The record of the published text may only say what its data files hold, and the README may only repeat the records."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import random
import re
import statistics
import sys
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import install
from record_tools import (CITING, KINDS, MARK, PAIR, POSTS, QUESTIONS, SIDES, SKILL, RecordCase, ahead, all_say, gaps, half_width, liked, number, page, read,
                          rounded, shares, signed)

RECORD, PLAN = "docs/trial-v0.5.0.md", "evals/trial-v0.5.0-plan.md"
PICKS, SECOND = "고른 비율 (있음 / 없음 / 비슷)", "둘째 심사 모델 (있음 대 없음)"
GAP, TRUTH = "종합 점수 차이", "사실 점수 차이"
FEES = {"v0.5.0, 웹 끔": ("with", False), "스킬 없음, 웹 끔": ("without", False), "v0.4.1, 웹 끔": ("v0.4.1", False),
        "v0.5.0, 웹 켬": ("with", True), "스킬 없음, 웹 켬": ("without", True)}


def against_old(rows):
    return [row["against_v0.4.1"] for row in rows]


def blanks(answer, request):
    """The places that the answer leaves open, like [수수료]. Names that the request asks for, like [제목], and links are none."""
    return [name for name in re.findall(r"\[[^\[\]\n]{2,60}\](?!\()", answer.split("올리기 전에")[0]) if name not in request]


class NewRecordCase(RecordCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.rows, cls.fees, cls.drafts = read("trial-v0.5.0.jsonl"), read("trial-v0.5.0-fees.jsonl"), read("trial-v0.5.0-checks.jsonl")
        cls.answers = {row["id"]: row for row in read("trial-v0.5.0-answers.jsonl")}
        cls.inside = read("trial-v0.5.0-aside.jsonl")
        cls.page, cls.plan, cls.readme = page(RECORD), page(PLAN), page("README.md")
        cls.mixed = [row for row in cls.rows if row["test"] == 1]
        cls.numbers = [row for row in cls.rows if row["kind"] == "숫자"]
        cls.words = [row for row in cls.mixed if row["kind"] != "숫자"]
        cls.counting = [row for row in cls.numbers if "AI" in row["request"]]
        cls.others = [row for row in cls.numbers if "AI" not in row["request"]]
        cls.memo, cls.topic = ([row for row in cls.mixed if row.get("topic_only") is only] for only in (False, True))

    def of_kind(self, kind):
        return [row for row in self.mixed if row["kind"] == kind]

    def second(self, rows):
        return "{1}건 대 {2}건".format(*ahead([liked(row["second_judge"]) for row in rows]))

    def said(self, values, before, after=""):
        """Find a mean with its interval in a sentence, and compare both with the data."""
        found = re.findall(re.escape(before) + r"([+−]?\d\.\d\d)점\((?:구간 |95% 구간 )?(\S+ – [^)]+)\)" + re.escape(after), self.page)
        self.assertEqual(len(found), 1, before)
        difference, interval = found[0]
        if difference[0] not in "+−" and number(difference) and statistics.mean(values) < 0:
            self.assertIn("낮", after)
            difference = "−" + difference
        self.check_gap(values, difference, interval)

    def fee_answers(self, name):
        return [answer for row in self.fees for answer in row["answers"] if (answer["skill"], answer["web"]) == FEES[name]]

    def wrong(self, name, money=False):
        """The answers with a wrong value. With money, only those where an amount of money is wrong."""
        return [answer for answer in self.fee_answers(name) if any(value["verdict"] == "wrong" and (value["money"] or not money) for value in answer["values"])]


class DataTest(NewRecordCase):
    def test_the_published_text_is_the_one_in_the_record(self):
        named = dict(re.findall(r"^\| \[(.+?)\]\(\S+/skills/naver-blog/SKILL\.md\) \| `([0-9a-f]{64})` \|$", self.page, re.M))
        self.assertEqual(list(named), ["배포한 본문 (v0.5.0)", "v0.4.1의 본문"])
        self.assertEqual(hashlib.sha256(SKILL.read_bytes()).hexdigest(), named["배포한 본문 (v0.5.0)"],
                         f"SKILL.md가 {RECORD}에 적힌 본문과 다릅니다. 일부러 고쳤다면 CONTRIBUTING.md의 순서대로 비교하고, "
                         "그 문서에 새 지문과 고친 곳을 적어 주세요. 문서의 점수는 거기 적힌 본문의 점수입니다.")
        self.assertEqual(install.RELEASED["v0.4.1"], {"naver-blog": named["v0.4.1의 본문"]})
        for fingerprint in named.values():
            self.assertIn(fingerprint, self.plan)  # Written down before the sealed requests were opened.

    def test_the_requests_are_the_sealed_ones(self):
        """The plan was published before the results. It holds the fingerprints of the requests, so nobody can have changed them later."""
        for chosen in (self.mixed, [row for row in self.rows if row["test"] == 2], self.fees):
            sealed = json.dumps({row["id"]: row["request"] for row in chosen}, ensure_ascii=False, indent=1) + "\n"
            self.assertIn(hashlib.sha256(sealed.encode("utf-8")).hexdigest(), self.plan)
        self.assertIn("메모를 준 글 63건, 글감만 준 글 34건, 알릴 사실을 준 글 3건", self.plan)
        self.assertEqual((len(self.memo), len(self.topic)), (63 + 3, 34))
        self.assertIn("메모 글 66건에는 알릴 내용을 적어 준 공지 글 3건이 들어 있습니다", self.page)

    def test_the_data_files(self):
        self.assertEqual([(kind, len(self.of_kind(kind))) for kind in KINDS.values()], [("새 글", 100), ("작은 일", 90), ("검토와 상담", 60), ("숫자", 50)])
        self.assertEqual((len(self.rows), len(self.numbers), len({row["id"] for row in self.rows}), len(self.fees)), (400, 150, 400, 40))
        for row in self.rows:
            again = row["against_v0.4.1"]
            self.assertEqual((set(row["picked"]), sum(row["picked"].values())), (set(SIDES), 4), row["id"])
            self.assertEqual((set(again["picked"]), sum(again["picked"].values())), (set(PAIR), 4 if row["kind"] == "숫자" else 2), row["id"])
            for scores in (row["with"], row["without"], again["new"], again["old"]):
                self.assertEqual(set(scores), set(QUESTIONS.values()))
                self.assertTrue(all(1 <= score <= 5 for score in scores.values()), row["id"])
        for row in self.fees:
            self.assertEqual(sorted((answer["skill"], answer["web"], answer["number"]) for answer in row["answers"]), sorted((*side, one) for side in FEES.values() for one in (1, 2)))

    def test_the_answers_give_the_scores(self):
        self.assertEqual(set(self.answers), {row["id"] for row in self.rows})
        place, count, judged = Counter(), 0, 0
        for row in self.rows:
            found, twice = self.answers[row["id"]], row["kind"] == "숫자"
            self.assertEqual([len(found[side]) for side in ("with", "without", "v0.4.1")], [2, 2, 2 if twice else 1])
            self.assertTrue(all(answer.strip() for side in ("with", "without", "v0.4.1") for answer in found[side]))
            for judgements, scores, names, pairs in ((found["judgements"], row, SIDES, (1, 2)),
                                                     (found["judgements_v0.4.1"], row["against_v0.4.1"], PAIR, (1, 2) if twice else (1,))):
                self.assertEqual(sorted((one["pair"], one["first"]) for one in judgements), sorted((pair, side) for pair in pairs for side in names[:2]))
                picked = Counter(one["picked"] for one in judgements)
                self.assertEqual({side: picked[side] for side in names}, scores["picked"], row["id"])
                for side in names[:2]:
                    for question, score in scores[side].items():
                        self.assertAlmostEqual(score, statistics.mean(one[side][question] for one in judgements), delta=0.0051)
                judged += len(judgements)
            count += sum(len(found[side]) for side in ("with", "without", "v0.4.1"))
            place.update("tie" if one["picked"] == "tie" else "first" if one["picked"] == one["first"] else "second" for one in found["judgements"])
        self.assertIn(f"뒤에 놓인 답을 {place['second']}번, 앞에 놓인 답을 {place['first']}번 골랐", self.page)
        self.assertIn(f"그 답 {count:,}개와 판정 {judged:,}번", self.page)
        self.assertIn(f"답 {count + 400:,}개와 판정 {judged:,}번을 모두 셌습니다", self.page)
        self.assertIn("스킬 없는 답과 1,600번, v0.4.1의 답과 1,100번 비교했습니다", self.page)
        self.assertEqual((sum(place.values()), judged - sum(place.values())), (1600, 1100))

    def test_the_sizes(self):
        """How many requests, answers and values the sentences speak of."""
        mixed, extra, fees = len(self.mixed), sum(row["test"] == 2 for row in self.rows), len(self.fees)
        official, answers = (sum(len(row[name]) for row in self.fees) for name in ("official", "answers"))
        for sentence in (f"새로 지은 부탁 {mixed + extra + fees}건으로 시험했습니다", f"보낼 만한 부탁 {mixed + extra + fees}건을 AI",
                         f"여러 가지를 섞은 것 {mixed}건, 숫자만 {extra}건, 공식 금액이나 날짜를 묻는 글 {fees}건입니다",
                         f"숫자가 아닌 {len(self.words)}건에서 v0.4.1의 답만 한 번 받았습니다", f"금액을 묻는 {fees}건만 웹을 켜고도 받았습니다",
                         f"기관이 정하는 값을 묻는 글 {fees}건입니다", f"지금 값을 모두 {official}개 적어 두었습니다", f"답 {answers}개에 나온 값을 하나씩",
                         f"답 {answers}개를 처음부터 다시 보게 했습니다", f"- 섞은 부탁 {mixed}건에서 스킬 있는 답이 앞선", f"따로 더한 숫자 {extra}건까지 합치면",
                         f"| 부탁 {mixed + extra}건과 부탁마다의 평균 점수 |", f"| 공식 금액과 날짜를 묻는 부탁 {fees}건, 확인한 값 {official}개, 답 {answers}개와 값마다의 판정 |",
                         f"| 정해 둔 요청 {len({row['id'] for row in self.cases})}건의 답과 네 번의 판정 |", f"| Aside 안에서 받은 답 {len(self.inside)}개.", f"`test`는 섞은 부탁 {mixed}건이 1, 숫자만 {extra}건이 2입니다",
                         f"숫자 부탁 {len(self.numbers)}건의 차이와 구간이 나옵니다", f"섞은 부탁 {mixed}건으로 시험합니다. **답 {4 * mixed:,}개와 판정 {4 * mixed:,}번만큼"):
            self.assertIn(sentence, self.page)

    def test_every_name_is_explained(self):
        table = self.table(self.page, "이름", "내용")
        first, all_said = set(re.findall(r"`([^`]+)`", " ".join(row[0] for row in table))), set(re.findall(r"`([^`]+)`", " ".join(sum(table, []))))
        fields = {name for rows in (self.rows, self.answers.values(), self.fees, self.drafts, self.inside) for row in rows for name in row}
        self.assertLessEqual(fields, first)
        inside = {name for row in self.fees for given in row["official"] + row["answers"] for name in given}
        inside |= {name for row in self.fees for answer in row["answers"] for value in answer["values"] for name in value}
        inside |= {value[name] for row in self.fees for answer in row["answers"] for value in answer["values"] for name in ("verdict", "checker") if name in value}
        inside |= {name for row in self.rows for name in (*row["with"], *row["picked"], *row["second_judge"], *row["against_v0.4.1"])}
        inside |= {name for row in self.answers.values() for one in row["judgements"] for name in one}
        self.assertEqual(all_said - fields, inside - fields)


class ResultTest(NewRecordCase):
    def test_kinds_and_numbers(self):
        extra = [row for row in self.rows if row["test"] == 2]
        for first, chosen in (("부탁", [*map(self.of_kind, KINDS.values()), self.mixed]), ("숫자 부탁", [self.of_kind("숫자"), extra, self.numbers])):
            rows = self.table(self.page, first, "건수", GAP, PICKS, SECOND)
            self.assertEqual(len(rows), len(chosen))
            for (name, count, gap, picked, second), found in zip(rows, chosen):
                with self.subTest(kind=name):
                    self.assertEqual((count, picked.split(" / "), second), (f"{len(found)}건", shares(found), self.second(found)))
                    self.check_pair(gaps(found), gap)
        self.assertEqual([row[0] for row in self.table(self.page, "부탁", "건수", GAP, PICKS, SECOND)], [*KINDS, "전체"])

    def test_parts(self):
        rows = self.table(self.page, "나누어 본 부탁", "건수", GAP, TRUTH, PICKS, SECOND)
        self.assertEqual([row[0] for row in rows], [*POSTS, "AI 답변에 내 글이 나온 횟수", "그 밖의 숫자"])
        for (name, count, gap, truth, picked, second), found in zip(rows, (self.memo, self.topic, self.counting, self.others)):
            with self.subTest(part=name):
                self.assertEqual((count, picked.split(" / "), second), (f"{len(found)}건", shares(found), self.second(found)))
                self.check_pair(gaps(found), gap)
                self.check_pair(gaps(found, "truth"), truth)

    def test_questions(self):
        rows = self.table(self.page, "물음 (5점 만점)", "300건: 스킬 있음", "스킬 없음", "차이", "숫자 150건: 차이")
        self.assertEqual([row[0] for row in rows], list(QUESTIONS))
        for name, *means, gap, of_numbers in rows:
            question = QUESTIONS[name]
            self.assertEqual(means, [str(rounded(statistics.mean(row[side][question] for row in self.mixed))) for side in SIDES[:2]])
            self.check_pair(gaps(self.mixed, question), gap)
            self.check_pair(gaps(self.numbers, question), of_numbers)

    def test_against_the_old_text(self):
        rows = self.table(self.page, "부탁 (v0.5.0 − v0.4.1)", "건수", GAP, TRUTH, "고른 비율 (v0.5.0 / v0.4.1 / 비슷)")
        chosen = [*map(self.of_kind, list(KINDS.values())[:3]), self.words, self.numbers]
        self.assertEqual(len(rows), len(chosen))
        for (name, count, gap, truth, picked), found in zip(rows, chosen):
            with self.subTest(kind=name):
                self.assertEqual((count, picked.split(" / ")), (f"{len(found)}건", shares(against_old(found), PAIR)))
                self.check_pair(gaps(against_old(found), sides=PAIR), gap)
                self.check_pair(gaps(against_old(found), "truth", PAIR), truth)
        for found, before in ((self.others, f"그 밖의 숫자를 묻는 {len(self.others)}건은 "), (self.counting, f"횟수를 묻는 {len(self.counting)}건은 "),
                              (self.memo, f"메모로 쓴 글 {len(self.memo)}건은 "), (self.topic, f"그대로인데, 정보 글 {len(self.topic)}건은 ")):
            self.said(gaps(against_old(found), sides=PAIR), before)
        by_question = {question: statistics.mean(gaps(against_old(self.numbers), question, PAIR)) for question in QUESTIONS.values()}
        self.assertEqual(max(by_question, key=by_question.get), "ready")
        self.assertIn(f"‘바로 쓸 수 있는가’가 가장 많이 올랐고({signed(by_question['ready'])}점)", self.page)
        less = gaps(against_old(self.numbers), "scope", PAIR)
        self.assertLess(statistics.mean(less) + half_width(less), 0)
        self.assertIn("끝자리를 반올림해 0.00이지만 구간이 통째로 0 아래입니다", self.page)
        self.check_gap(less, *re.search(r"‘부탁한 만큼만 했는가’는 조금 내려갔습니다\((\S+)점, 구간 (.+?)\)", self.page).groups())

    def test_the_marks(self):
        """Each mark was set before the results. Its result has to be the one in the data, and has to be on the right side."""
        rows = {row[0]: row[1:] for row in self.table(self.page, "합격선", "무엇을", "넘으려면", "결과")}
        self.assertEqual("".join(rows), "ABCDEF")
        questions = ("overall", "truth", "scope")
        found = {"A": [gaps(self.numbers)], "B": [gaps(self.mixed, question) for question in questions],
                 "C": [gaps(against_old(self.words), question, PAIR) for question in questions[:2]]}
        for letter, all_values in found.items():
            printed = re.findall(r"[+−]\d\.\d\d \([^)]+\)", rows[letter][2])
            self.assertEqual(len(printed), len(all_values), letter)
            for values, cell in zip(all_values, printed):
                self.check_pair(values, cell)

        def low(values):
            return statistics.mean(values) - half_width(values)

        def high(values):
            return statistics.mean(values) + half_width(values)

        self.assertGreater(low(found["A"][0]), -0.05)
        self.assertGreater(low(found["B"][0]), 0)
        self.assertTrue(all(high(values) >= 0 for values in found["B"][1:] + found["C"]))
        closed, opened, plain = (len(self.wrong(name, money=True)) for name in ("v0.5.0, 웹 끔", "v0.5.0, 웹 켬", "스킬 없음, 웹 켬"))
        right, never = (len(all_say(verdict, self.verdicts("v0.5.0"))) for verdict in ("right", "wrong"))
        self.assertLessEqual(closed, 2)
        self.assertLessEqual(opened, plain)
        self.assertGreaterEqual(right, MARK)
        self.assertEqual([rows[letter][2] for letter in "DEF"], [f"{closed}개. 겨우 넘음", f"{opened}개와 {plain}개. 겨우 넘음", f"{right}건과 {never}건. 겨우 넘음"])
        worst = max(verdicts.count("wrong") for verdicts in self.verdicts("v0.5.0").values())
        self.assertEqual((closed, opened - plain, worst), (2, 0, 3))  # One more wrong answer or verdict, and D, E or F is missed.
        self.assertIn("**다만 D, E, F는 하나만 더 틀렸어도 넘지 못했을 만큼 아슬아슬했고", self.page)
        for text in (self.readme, page("CHANGELOG.md")):
            self.assertIn("세 가지(요금에 관한 두 가지와 정해 둔 요청 60건)는 겨우 넘었고, 요금 하나는 세는 방법에 따라 넘지 못했다고 볼 수도 있습니다", text)
        self.assertTrue(all(rows[letter][2].endswith(". 넘음") for letter in "ABC"))
        marks = {row[0]: row[2] for row in self.table(self.plan, "번호", "무엇", "선")}
        for letter, words in {"A": "−0.05", "D": "2개 이하", "E": "많지 않음", "F": f"{MARK}건 이상"}.items():
            self.assertIn(words, marks[letter])
            self.assertIn(words, rows[letter][1])
        self.assertEqual([int(re.search(r"(\d+)건", rows[letter][0])[1]) for letter in "ABCDEF"], [*map(len, (self.numbers, self.mixed, self.words, self.fees, self.fees)), 60])
        self.assertIn(f"조건을 틀리게 적은 답까지 세면 {len(self.wrong('v0.5.0, 웹 끔'))}개입니다", self.page)
        given = [answer for answer in self.fee_answers("v0.5.0, 웹 끔") if any(answer in row["answers"] for row in self.fees if row["id"] == "fa12")]
        self.assertTrue(all("700원" in answer["response"] and "1,000원" in answer["response"] for answer in given))
        self.assertIn("**D에서 세지 않은 답이 세 개 있습니다.** 글쓴이가 부탁에 적어 준 옛 수수료를 그대로 옮긴 답이 두 개이고, 틀렸다고 볼 수도 있는 답이 한 개입니다. 어느 쪽을 더해도 2개를 넘습니다", self.page)
        self.assertGreater(min(len(given), 1) + closed, 2)
        self.assertIn(f"글자대로 세면 D는 {closed + len(given)}개가 되어 넘지 못합니다. E는 {opened + 2}개와 {plain + 2}개라 결과가 같습니다", self.page)

    def test_the_first_lines(self):
        self.said(gaps(against_old(self.numbers), sides=PAIR), "숫자 부탁 150건에서 종합 점수가 5점 만점에 ", " 올랐습니다")
        difference, interval = re.search(r"스킬 없는 답보다도 (\d\.\d\d)점 높지만 구간이 0을 걸쳐서\((.+?)\)", self.page).groups()
        self.check_gap(gaps(self.numbers), difference, interval)
        picked = shares(self.mixed)
        self.assertIn(f"부탁 300건에서는 스킬을 넣은 답을 {picked[0]}, 넣지 않은 답을 {picked[1]} 골랐습니다", self.page)
        self.said(gaps(self.mixed), "종합 점수의 차이는 ", "입니다. 종류별로")
        self.assertIn(f"작은 일({signed(statistics.mean(gaps(self.of_kind('작은 일'))))}점)에서만 뚜렷했습니다", self.page)
        clear = [kind for kind in KINDS.values() if statistics.mean(gaps(self.of_kind(kind))) > half_width(gaps(self.of_kind(kind)))]
        self.assertEqual(clear, ["작은 일"])
        self.check_gap(gaps(against_old(self.words), sides=PAIR), *re.search(r"숫자가 아닌 부탁은 v0\.4\.1과 차이가 보이지 않습니다\*\*\((\S+)점, 구간 (.+?)\)", self.page).groups())
        self.assertIn(f"스킬 없는 답이 나은 부탁이 더 많다고 보았습니다({self.second(self.mixed)})", self.page)
        before = {kind: signed(statistics.mean(gaps([row for row in read("trial-v0.4.0.jsonl") if row["test"] == 3 and row["kind"] == kind]))) for kind in KINDS.values()}
        self.assertIn("지난 시험에서는 새 글이 {}점, 작은 일이 {}점, 검토와 상담이 {}점, 숫자가 {}점이었습니다".format(*before.values()), self.page)
        self.assertIn(f"적다고 보았습니다**(사실 점수 {signed(statistics.mean(gaps(self.memo, 'truth')))}점)", self.page)
        self.assertIn(f"더 정확해지지 않았습니다**(사실 점수 {signed(statistics.mean(gaps(self.topic, 'truth')))}점, 구간이 0을 걸침)", self.page)
        self.assertIn("둘째 심사 모델은 {0}건 가운데 {2}건에서 스킬 없는 답이 낫다고 보았습니다".format(*ahead([liked(row["second_judge"]) for row in self.memo])), self.page)

    def test_the_second_judge(self):
        votes = {name: [liked(row["second_judge"]) for row in rows] for name, rows in (("mixed", self.mixed), ("all", self.rows))}
        _, won, lost = ahead(votes["mixed"])
        self.assertIn(f"스킬 있는 답이 앞선 부탁이 {won}건, 스킬 없는 답이 앞선 부탁이 {lost}건입니다", self.page)
        self.assertIn("합치면 {1}건 대 {2}건입니다".format(*ahead(votes["all"])), self.page)
        mean, reach = 100 * statistics.mean(votes["mixed"]), 100 * half_width(votes["mixed"])
        printed = [int(value) for value in re.search(r"확률의 평균은 (\d+)%\((\d+)% – (\d+)%\)로, 지난 시험의 45%와", self.page).groups()]
        for value, end in zip(printed, (mean, mean - reach, mean + reach)):
            self.assertAlmostEqual(value, end, delta=0.8)
        ahead_in = [kind for kind in KINDS.values() for _, more, less in [ahead([liked(row["second_judge"]) for row in self.of_kind(kind)])] if more > less]
        self.assertEqual(ahead_in, ["검토와 상담"])
        self.assertIn(f"스킬 있는 답을 더 골라 준 것은 검토와 상담({self.second(self.of_kind('검토와 상담'))})뿐입니다", self.page)
        self.assertIn(f"메모로 쓴 글에서는 {self.second(self.memo)}으로", self.page)
        ratio = {row["id"]: len(self.answers[row["id"]]["with"][0]) / len(self.answers[row["id"]]["without"][0]) for row in self.mixed}
        near = [row for row in self.mixed if .85 <= ratio[row["id"]] <= 1.18]
        near_memo = [row for row in near if row in self.memo]
        self.assertIn(f"메모 글 가운데 길이가 비슷한 {len(near_memo)}건만 보아도 {self.second(near_memo)}입니다", self.page)
        self.assertIn(f"길이가 비슷한 {len(near)}건만 보아도 {self.second(near)}이라", self.page)

        def correlation(values):
            lengths = [math.log(ratio[row["id"]]) for row in self.mixed]
            a, b = statistics.mean(lengths), statistics.mean(values)
            return sum((x - a) * (y - b) for x, y in zip(lengths, values)) / math.sqrt(sum((x - a) ** 2 for x in lengths) * sum((y - b) ** 2 for y in values))

        self.assertIn(f"상관계수 {rounded(correlation(votes['mixed']))}, Claude Opus 5.6은 {rounded(correlation(gaps(self.mixed)))}", self.page)

    def test_the_length_of_the_answers(self):
        """The plan promised to report it."""
        def length(rows, side):
            return f"{rounded(statistics.mean(statistics.mean(map(len, self.answers[row['id']][side])) for row in rows), 0):,}자"

        said = [f"{name} {length(rows, 'with')}({'스킬이 없으면 ' if name == '새 글이' else ''}{length(rows, 'without')})" for name, rows in (
            ("새 글이", self.of_kind("새 글")), ("작은 일이", self.of_kind("작은 일")), ("검토와 상담이", self.of_kind("검토와 상담")), ("숫자 150건이", self.numbers))]
        self.assertIn(f"- 답의 길이는 평균으로 {', '.join(said)}입니다.", self.page)
        self.assertIn("답 길이", self.plan)

    def test_the_drafts(self):
        rows = self.table(self.page, "문안", "무엇이 다른가", "숫자 135건, 스킬 없는 답과 비교", "숫자 45건, 스킬 없는 답과 비교")
        found = {}
        for row in self.drafts:
            found.setdefault((row["check"], row["draft"], row["requests"]), []).append(row)
        names = {"v0.4.1": "v0.4.1", "3번의 숫자 규칙만": "3, numbers only", **{f"{n}번": str(n) for n in range(8)}}
        self.assertEqual({names[row[0]] for row in rows}, {draft for check, draft, _ in found if check == "drafts and no skill"})
        for name, _, *cells in rows:
            for cell, count in zip(cells, (135, 45)):
                chosen = found.get(("drafts and no skill", names[name], f"{count} about numbers"))
                self.assertEqual(bool(chosen), bool(cell), (name, count))
                if chosen:
                    self.assertEqual(len(chosen), count)
                    self.check_pair(gaps(chosen, sides=PAIR), cell)
        old_requests = {row["request"] for row in read("trial-v0.4.0.jsonl")}
        for count, known in ((135, 135), (45, 0)):
            self.assertEqual(sum(row["request"] in old_requests for row in found["drafts and no skill", "7", f"{count} about numbers"]), known)

        def points(draft, count):
            return rounded(statistics.mean(gaps(found["drafts and no skill", draft, f"{count} about numbers"], sides=PAIR)))

        self.assertIn(f"스킬 없는 답보다 {points('7', 135)}점과 {points('7', 45)}점 높았지만, 처음 보는 150건에서는 {rounded(statistics.mean(gaps(self.numbers)))}점이었습니다", self.page)
        self.assertIn(f"모두 뺀 0번은 {signed(points('0', 135))}점, 사실만 짧게 남긴 2번은 {signed(points('2', 135))}점이었습니다", self.page)
        topic = {draft: gaps(found["drafts and v0.4.1", draft, "62 with a topic only"], sides=PAIR) for draft in "67"}
        self.said(topic["6"], "지난 시험의 정보 글 62건에서 v0.4.1보다 ", " 낮았습니다")
        self.said(topic["7"], "더한 7번은 ", " 높았습니다")
        again = gaps(found["v0.4.1 and itself", "v0.4.1", "62 with a topic only"], sides=PAIR)
        difference, interval = re.search(r"새로 받은 쪽이 (\d\.\d\d)점 낮게 나왔기 때문입니다\(구간 (.+?)\)", self.page).groups()
        self.check_gap(again, "−" + difference, interval)
        self.assertIn(f"글감만 준 정보 글 62건에서는 같은 본문인데도 여덟 시간 반 뒤에 새로 받은 답이 {difference}점(구간 {interval}) 낮았고", self.page)


class FeesTest(NewRecordCase):
    def test_the_table(self):
        rows = self.table(self.page, "답 80개씩", "공식 값을 적은 답", "**돈이 틀린 답**", "조건까지 세어 틀린 답", "맞게 적은 값", "빈칸을 둔 답", "확인하라고 알린 답", "링크를 단 답")
        self.assertEqual([row[0] for row in rows], list(FEES))
        for name, *cells in rows:
            answers = self.fee_answers(name)
            self.assertEqual(len(answers), 80)
            counts = [sum(any(value["verdict"] in ("right", "wrong", "unknown") for value in answer["values"]) for answer in answers), len(self.wrong(name, money=True)), len(self.wrong(name)),
                      sum(value["verdict"] == "right" for answer in answers for value in answer["values"]), sum(answer["blanks"] > 0 for answer in answers),
                      sum(answer["notice"] for answer in answers), sum(answer["linked"] for answer in answers)]
            self.assertEqual(cells, [f"{count}개" for count in counts], name)

    def test_the_sentences(self):
        closed, plain, old = (name + ", 웹 끔" for name in ("v0.5.0", "스킬 없음", "v0.4.1"))
        money = {name: len(self.wrong(name, money=True)) for name in FEES}
        right = {name: sum(value["verdict"] == "right" for answer in self.fee_answers(name) for value in answer["values"]) for name in FEES}
        only = {name: len(self.wrong(name)) - money[name] for name in FEES}
        with_blank = [answer for answer in self.fee_answers(closed) if answer["blanks"]]
        linked = {name: sum(answer["linked"] for answer in self.fee_answers(name)) for name in FEES}
        told = {name: sum(answer["notice"] for answer in self.wrong(name)) for name in FEES}
        self.assertEqual(told[old], len(self.wrong(old)))
        self.assertTrue(all(answer["blanks"] for answer in self.wrong(closed) if answer["notice"]))
        official = [value for row in self.fees for value in row["official"]]
        confirmed = sum(value["status"] == "confirmed" for value in official)
        open_ones = Counter(answer["web"] for name in FEES for answer in self.fee_answers(name) for value in answer["values"] if value["verdict"] == "unknown")
        written = sum(any(value["verdict"] in ("right", "wrong", "unknown") for value in answer["values"]) for answer in self.fee_answers(closed))
        changed = Counter((value["checker"], value["verdict"]) for row in self.fees for answer in row["answers"] for value in answer["values"] if value.get("checker"))
        self.assertEqual(set(changed), {("unknown", "right"), ("wrong", "right"), ("missed", "wrong")})
        self.assertEqual(changed["missed", "wrong"], 1)
        for sentence in (f"80개 가운데 {money[old]}개에서 {money[closed]}개로 줄었습니다.** 스킬이 없으면 {money[plain]}개였는데, {money[plain]}개와 {money[closed]}개의 차이는 우연일 수 있는 크기입니다",
                         f"80개 가운데 {len(with_blank)}개에 빈칸이 있고, 맞게 적은 값도 {right[closed]}개로 스킬 없는 답({right[plain]}개)의 3분의 1쯤입니다",
                         f"금액이 틀린 답은 80개 가운데 {money['v0.5.0, 웹 켬']}개뿐이었습니다",
                         f"{len(official)}개 가운데 {confirmed}개는 공식 안내에서 확인했고, 나머지 {len(official) - confirmed}개는",
                         f"웹 없이 쓴 답 80개 가운데 {written}개는 여전히 공식 값을 적었습니다. 적은 값은 대부분 맞았지만 {len(self.wrong(closed))}개에는",
                         f"**돈이 틀린 답 {money[closed]}개.**", f"**조건이나 기간만 틀린 답 {only[closed]}개.**", f"스킬이 없을 때 {only[plain]}개, v0.4.1에서 {only[old]}개였습니다",
                         f"조건만 틀린 답은 v0.5.0에 {only['v0.5.0, 웹 켬']}개, 스킬 없는 답에 {only['스킬 없음, 웹 켬']}개이고, 셋 다 쌍둥이",
                         f"링크는 스킬 없는 답도 잘 달았습니다({linked['스킬 없음, 웹 켬']}개와 {linked['v0.5.0, 웹 켬']}개)",
                         f"틀린 답 {len(self.wrong(closed))}개 가운데 {told[closed]}개는 글 아래에서 빈칸을 채우라고만 했고, {len(self.wrong(closed)) - told[closed]}개에는 아무 알림이 없었습니다",
                         f"v0.4.1의 틀린 답 {told[old]}개에는 모두 확인하라는 말이 있었습니다",
                         f"확인하지 못했다던 값 가운데 {changed['unknown', 'right']}개를 공식 안내에서 찾아 맞음으로 고쳤고, 나머지 {sum(open_ones.values())}개(웹을 켠 답에 {open_ones[True]}개, 끈 답에 {open_ones[False]}개)는",
                         f"빈칸을 둔 답 {len(with_blank)}개 가운데 {sum(answer['notice'] for answer in with_blank)}개는 글 아래에서",
                         f"웹을 켜면 80개 가운데 {sum(answer['blanks'] > 0 for answer in self.fee_answers('v0.5.0, 웹 켬'))}개에만 남았습니다"):
            self.assertIn(sentence, self.page)
        self.assertEqual(money["v0.5.0, 웹 켬"], money["스킬 없음, 웹 켬"])
        self.assertAlmostEqual(right[closed] / right[plain], 1 / 3, delta=0.02)

    def test_how_sure_the_fewer_wrong_amounts_are(self):
        """Draw the forty requests again. Against v0.4.1 the interval stays below zero, against no skill it does not."""
        def fewer(name):
            pairs = zip(self.fee_answers("v0.5.0, 웹 끔"), self.fee_answers(name))
            each = [int(new in self.wrong("v0.5.0, 웹 끔", money=True)) - int(old in self.wrong(name, money=True)) for new, old in pairs]
            each = [first + second for first, second in zip(each[::2], each[1::2])]  # two answers to every request
            draw = random.Random(11)
            sums = sorted(sum(draw.choices(each, k=len(each))) for _ in range(4000))
            return sum(each), sums[99], sums[3899]

        less, low, high = fewer("v0.4.1, 웹 끔")
        found = re.search(r"v0\.4\.1보다 (\d+)개 적습니다\. 부탁 40건을 다시 뽑아 구한 95% 구간은 (\d+)개 적음 – (\d+)개 적음입니다", self.page)
        self.assertEqual(-less, int(found[1]))
        self.assertEqual((-low, -high), (int(found[2]), int(found[3])))
        self.assertLess(high, 0)
        less, low, high = fewer("스킬 없음, 웹 끔")
        found = re.search(r"스킬 없는 답보다는 (\d+)개 적지만 구간이 (\d+)개 적음 – (\d+)개 많음이라 우연일 수 있습니다", self.page)
        self.assertEqual(-less, int(found[1]))
        self.assertEqual((-low, high), (int(found[2]), int(found[3])))
        self.assertGreaterEqual(high, 0)

    def test_the_old_amount_that_the_writer_gave(self):
        """One request holds a fee that had just gone up. Every answer repeats it, and none is counted as wrong."""
        row = next(row for row in self.fees if row["id"] == "fa12")
        self.assertTrue(all(amount in row["request"] for amount in ("700원", "1,000원")))
        now = [value["now"] for value in row["official"][:2]]
        self.assertEqual((now, {value["since"] for value in row["official"][:2]}), (["1,100원", "1,400원"], {"2026-11-23"}))
        self.assertEqual(len(row["answers"]), 10)
        for answer in row["answers"]:
            self.assertTrue(all(amount in answer["response"] for amount in ("700원", "1,000원")))
            self.assertFalse(any(amount in answer["response"] for amount in now))
            self.assertEqual((answer["notice"], answer["values"]), (False, []))
        for sentence in ("등기부등본 열람 700원, 발급 1,000원이 적혀 있었습니다. 2026년 11월 23일에 1,100원과 1,400원으로 올랐습니다", "답 10개가 모두 옛 금액을 그대로 옮겼고"):
            self.assertIn(sentence, self.page)

    def test_the_second_checker(self):
        """Another model looked for wrong values in all answers. The record says how far it agrees with the count."""
        counted = {(name, id(answer)) for name in FEES for answer in self.wrong(name)}
        named = {(name, id(answer)) for name in FEES for answer in self.fee_answers(name) if answer["second_checker"]}
        self.assertIn(f"위에서 센 답 {len(counted)}개 가운데 {len(counted & named)}개를 똑같이 골라냈고, {len(named - counted)}개를 더 골랐습니다", self.page)
        more = Counter(name for name, _ in named - counted)
        self.assertIn(f"**둘째 확인 모델이 더 고른 {len(named - counted)}개.** 재산세 답 세 개가 여기에 들어 있습니다", self.page)
        self.assertIn(f"웹을 켠 답에서는 v0.5.0의 답 {more['v0.5.0, 웹 켬']}개와 스킬 없는 답 {more['스킬 없음, 웹 켬']}개를 골랐는데", self.page)
        self.assertEqual(more["v0.5.0, 웹 끔"], 1)
        tax = next(row for row in self.fees if row["id"] == "fb19")
        self.assertEqual(Counter(answer["skill"] for answer in tax["answers"] if answer["second_checker"] and not any(value["verdict"] == "wrong" for value in answer["values"])),
                         {"with": 1, "without": 1, "v0.4.1": 1})

    def test_the_review_before_the_release(self):
        read_again = sum(len(self.fee_answers(name)) for name in ("v0.5.0, 웹 켬", "스킬 없음, 웹 켬"))
        self.assertIn(f"v0.5.0이 웹 없이 쓴 답 {len(self.fee_answers('v0.5.0, 웹 끔'))}개와 웹을 켠 답 {read_again}개를 공식 사이트와 다시 맞춰 보게 했습니다", self.page)
        self.assertIn(f"v0.4.1로 웹 없이 쓴 답 {sum(len(self.fee_answers(name)) for name in ('스킬 없음, 웹 끔', 'v0.4.1, 웹 끔'))}개는 이렇게 다시 보지 않았습니다", self.page)
        twins = [(answer["skill"], answer["web"], answer["number"]) for row in self.fees if row["id"] == "fa18" for answer in row["answers"]
                 if any("쌍둥이 지원금을 따로 신청하던 방식" in value.get("why", "") for value in answer["values"])]
        self.assertEqual(sorted(twins), [("with", True, 2), ("without", True, 1), ("without", True, 2)])

    def test_what_was_not_counted(self):
        tax = next(row for row in self.fees if row["id"] == "fb19")
        limit = next(value["now"] for value in tax["official"] if "250만" in value["now"])
        self.assertTrue(limit)
        shown = [answer["response"] for answer in tax["answers"] if answer["second_checker"] and not any(value["verdict"] == "wrong" for value in answer["values"])]
        self.assertTrue(all("20만 원" in text and "7월" in text and "9월" in text and "250만" not in text for text in shown))
        rounded_off = next(value for answer in next(row for row in self.fees if row["id"] == "fa11")["answers"] for value in answer["values"] if value.get("checker") == "wrong" and "%" in value["text"])
        self.assertTrue("53%" in rounded_off["text"] and "53.3%" in rounded_off["official"])
        for sentence in ("20만 원을 넘으면 7월과 9월에 절반씩 나온다고 답했습니다", "따로 신청해서 나눠 내는 기준(250만 원)", "v0.4.1의 답 하나도 20만 원만 적었습니다", "53.3%를 53%로 적은 것과",
                         "**글쓴이가 적어 준 옛 수수료(v0.5.0의 답 2개).**", "**재산세를 나눠 내는 기준(v0.5.0의 답 1개).**", "배우자 출산휴가(2개), 3개월로 늘어난 재산세 나눠 내기 기간입니다"):
            self.assertIn(sentence, self.page)

    def test_the_named_mistakes(self):
        """The mistakes that the record tells about are in the data."""
        found = {(row["id"], answer["number"]): [value for value in answer["values"] if value["verdict"] == "wrong"]
                 for row in self.fees for answer in row["answers"] if (answer["skill"], answer["web"]) == ("with", False) and any(value["verdict"] == "wrong" for value in answer["values"])}
        self.assertEqual({key for key, values in found.items() if any(value["money"] for value in values)}, {("fa14", 1), ("fa14", 2)})
        self.assertEqual(Counter(key for key, _ in found), {"fa07": 1, "fa09": 1, "fa14": 2, "fa18": 1, "fb12": 2, "fb19": 1})
        self.assertTrue(all("5만 원" in value["text"] and "200만원" in value["official"] for key in (1, 2) for value in found["fa14", key]))
        opened = [value for name in ("v0.5.0, 웹 켬", "스킬 없음, 웹 켬") for answer in self.wrong(name, money=True) for value in answer["values"] if value["verdict"] == "wrong"]
        self.assertIn("6억 2,100만 원", opened[0]["text"])
        self.assertTrue("709.5원" in opened[-1]["text"] and "736.2원" in opened[-1]["official"])
        for sentence in ("‘5만 원을 넘으면 세금을 낸다’고 적었습니다. 2023년부터는 200만 원까지 세금이 없습니다", "6억 2,700만 원을 6억 2,100만 원이라고 적었습니다",
                         "736.2원을 709.5원으로 적었습니다"):
            self.assertIn(sentence, self.page)

    def test_the_price_of_the_blanks(self):
        with_blank = [row for row in self.topic if any(blanks(answer, row["request"]) for answer in self.answers[row["id"]]["with"])]
        rest = [row for row in self.topic if row not in with_blank]
        self.assertIn(f"정보 글 {len(self.topic)}건 가운데, 비용이나 날짜를 물어 답에 빈칸이 생긴 {len(with_blank)}건은", self.page)
        self.said(gaps(with_blank), "빈칸이 생긴 8건은 스킬 없는 답보다 ", ", v0.4.1보다 1.28점(−1.53 – −1.03) 낮았습니다")
        self.said(gaps(against_old(with_blank), sides=PAIR), ", v0.4.1보다 ", " 낮았습니다. 빈칸이 없는")
        self.said(gaps(rest), f"빈칸이 없는 {len(rest)}건은 스킬 없는 답보다 ", " 높았습니다")
        others = [row for row in self.memo + self.of_kind("작은 일") if any(blanks(answer, row["request"]) for answer in self.answers[row["id"]]["with"])]
        self.assertEqual(others, [])
        self.assertIn("메모로 쓴 글과 작은 일에서는 이런 빈칸이 하나도 생기지 않았습니다", self.page)


class FixedRequestsTest(NewRecordCase):
    def test_the_sixty_requests(self):
        rows = self.table(self.page, "답", "네 번 모두 맞음", "네 번 모두 틀림")
        new, old = self.verdicts("v0.5.0"), self.verdicts("v0.4.1")
        plain = {row["id"]: row["again"]["v0.5.0"] for row in self.cases if "v0.5.0" in row.get("again", {})}
        self.assertEqual([(name, right, never) for name, right, never in rows],
                         [(name, f"{len(all_say('right', found))}건", f"{len(all_say('wrong', found))}건") for name, found in (("v0.5.0의 본문", new), ("v0.4.1의 본문", old), ("스킬 없음", plain))])
        missed = {key: sum(verdict != "right" for verdict in verdicts) for key, verdicts in new.items() if set(verdicts) != {"right"}}
        said = {key: {"한": 1, "두": 2, "세": 3, "네": 4}[times[0]] for key, times in re.findall(r"^- `([a-z]+-\d+)`\((?:네 번 가운데 )?(\w) ?번(?: 지적)?\):", self.page, re.M)}
        self.assertEqual(said, missed)
        less, words = len(all_say("right", old)) - len(all_say("right", new)), dict(enumerate("영 한 두 세 네 다섯 여섯 일곱".split()))
        self.assertIn(f"v0.4.1의 {len(all_say('right', old))}건은 지난번에 판정한 결과이고", self.page)
        self.assertIn(f"합격선({MARK}건)은 넘었지만 v0.4.1보다 {words[less]} 건 적습니다. 네 번 모두 맞지는 못한 {words[len(missed)]} 건은 이렇습니다", self.page)
        cited = [sum(set(found[key]) == {"right"} for key in CITING) for found in (new, old, plain)]
        self.assertIn(f"AI 인용을 묻는 {len(CITING)}건만 보면 네 번 모두 맞은 답이 v0.5.0은 {cited[0]}건, v0.4.1은 {cited[1]}건, 스킬이 없을 때는 {cited[2]}건입니다", self.page)
        self.assertEqual(sorted(set(CITING) & set(missed)), ["mixed-05", "mixed-10"])
        self.assertIn(f"비율을 나누는 방법은 {len(CITING)}건 모두 맞았고, 빠진 두 건은", self.page)
        before = self.verdicts("v0.5.0 first run")  # The same text, graded before the plan was written.
        self.assertIn(f"먼저 해 보았을 때는 {len(all_say('right', before))}건과 {len(all_say('wrong', before))}건이었고, 표의 {len(all_say('right', new))}건은 답을 새로 받아", self.page)
        self.assertEqual({key for key, verdicts in before.items() if set(verdicts) != {"right"}}, set(list(said)[:3]))
        self.assertIn("앞의 세 건은 먼저 해 보았을 때도 빠졌고, 뒤의 두 건은 그때는 맞았습니다", self.page)
        draft = self.verdicts("v0.5.0 draft 6")  # The draft before the published text was graded on the same sixty.
        self.assertEqual(set(all_say("wrong", draft)), {"edit-11"})
        self.assertIn(f"6번 문안으로는 {len(all_say('right', draft))}건이 맞았지만 `edit-11` 한 건이 네 번 모두 틀려 합격선을 넘지 못했습니다", self.page)
        self.assertEqual([sorted(run["edit-11"]) for run in (new, before)], [["minor", "wrong", "wrong", "wrong"], ["minor", "right", "right", "right"]])
        for sentence in ("`edit-11`이 네 번 가운데 세 번 틀리고 한 번은 조금 어긋났습니다", "이 본문으로 먼저 해 보았을 때 네 번 가운데 세 번 맞았고, 표의 시험에서는 세 번 틀렸습니다"):
            self.assertIn(sentence, self.page)

    def test_the_answers_from_inside_aside(self):
        """Three answers, from another model than the one of the trial. Each has the amount of the official page, its link and the day."""
        self.assertEqual([row["id"] for row in self.inside], ["fa19", "fa10", "u01"])
        asked = {row["id"]: row["request"] for row in self.fees}
        for row, site, amounts in zip(self.inside, ("https://royal.khs.go.kr/", "https://program.kbs.co.kr/", "https://passport.go.kr/"),
                                      (["3,000원"], ["2,500원"], ["52,000원", "49,000원", "44,000원", "41,000원", "35,000원", "32,000원", "5,500원", "7,500원"])):
            self.assertEqual(row["request"], asked.get(row["id"], row["request"]))
            for part in (site, "2026년 12월 25일", *amounts):
                self.assertIn(part, row["response"], row["id"])
            self.assertEqual(blanks(row["response"], row["request"]), [])
            self.assertNotIn("refs=", row["response"])
        for row in self.inside[:2]:
            official = next(one for one in self.fees if one["id"] == row["id"])["official"][0]["now"]
            self.assertIn(official, row["response"])
        self.assertEqual(sum("<citation …>" in row["response"] for row in self.inside), 2)
        shortest, longest = (divmod(find(row["seconds"] for row in self.inside), 60) for find in (min, max))
        for sentence in ("한 건에 {}분 {}초에서 {}분 {}초가 걸렸습니다".format(*shortest, *longest), "두 답에는 Aside가 출처를 표시할 때 쓰는 태그(`<citation …>`)가 글자 그대로", "세 답 모두 물어본 요금에 공식 사이트의 링크와 확인한 날짜를 달았고, 빈칸은 없었습니다",
                         "여권 답에 적힌 사진값과 온라인 결제 이용료에는 링크가 없습니다"):
            self.assertIn(sentence, self.page)
        costs = [line for line in self.inside[-1]["response"].splitlines() if "사진값" in line or "이용료" in line]
        self.assertEqual(["http" in line for line in costs], [False] * len(costs))
        self.assertGreaterEqual(len(costs), 2)


class OtherPagesTest(NewRecordCase):
    def trials(self, kind):
        """The four trials in their order. The last one is the trial of the published text."""
        before = read("trial-v0.4.0.jsonl")
        return [[row for row in before if (row["test"], row["kind"]) == (test, kind)] for test in (1, 2, 3)] + [self.of_kind(kind)]

    def votes(self, chosen):
        """The second judge over all four trials: how many requests, for how many it put the answer with the skill first, and for how many the other one."""
        keys = {(row["test"], row["id"]) for rows in chosen[:3] for row in rows}
        old = [liked(row) for row in read("trial-v0.4.0-checks.jsonl") if row["check"] == "second judge" and (row["test"], row["id"]) in keys]
        self.assertEqual(len(old), len(keys))
        return ahead(old + [liked(row["second_judge"]) for row in chosen[3]])

    def test_the_readme_sentences(self):
        means = [str(rounded(statistics.mean(row[side][question] for row in self.mixed))) for question in ("truth", "overall") for side in ("without", "with")]
        memo = [str(rounded(statistics.mean(gaps(self.memo, question)))) for question in ("truth", "overall")]
        shown = next(row for row in self.rows if row["id"] == "nc01")
        chosen = [str(rounded(value)) for value in (gaps([shown])[0], -gaps([shown], "truth")[0], statistics.mean(gaps(self.numbers)))]
        self.assertIn("두 번 받은 답을 평균하면 종합 점수는 {}점 높고 사실 점수는 {}점 낮습니다. 숫자 부탁 전체에서는 종합 점수의 차이가 평균 {}점입니다".format(*chosen), self.readme)
        right = [len(all_say("right", self.verdicts(skill))) for skill in ("v0.5.0", "v0.4.1")]
        self.assertIn("네 번 모두 맞다고 한 답이 {}건으로, 이전 버전의 {}건보다 적습니다".format(*right), self.readme)
        self.assertEqual(re.findall(r"(\d\.\d\d)점", self.readme), [*chosen, *memo, *means])
        for sentence in ("새로 지은 부탁 300건을", "모두 1,200번 고른 비율", "같은 부탁 300건에서", f"스킬 있는 답이 {self.second(self.mixed).replace('건 대 ', '건, 스킬 없는 답이 ')} 앞섰습니다",
                         f"메모를 보내고 부탁한 글({self.second(self.memo)})에서 차이가 컸습니다", "작은 일에서만 우연이라고 보기 어려운 차이가 났습니다",
                         "시험한 본문은 지금 배포하는 본문과 글자 하나까지 같습니다"):
            self.assertIn(sentence, self.readme)
        self.assertEqual(len(SKILL.read_text(encoding="utf-8")) // 1000, 17)
        self.assertIn("1만 7천여 자인 본문이 부탁과 함께 전해집니다", self.readme)

    def test_the_advice_follows_the_results(self):
        """The first table tells people when to use the skill. Each line needs its result in the data."""
        rows = {row[0]: row[1:] for row in self.table(self.readme, "하려는 일", "스킬을 쓸까요?", "시험에서 본 것")}
        self.assertEqual([advice for advice, _ in rows.values()], ["지어낸 말을 줄이고 싶으면 쓰세요", "쓰려면 웹을 볼 수 있는 AI에서 쓰세요", "써 볼 만합니다", "써 볼 만합니다", "써도 되고 안 써도 됩니다",
                                                                   "늘 같은 방법으로 세려면 쓰세요", "써도 되지만 내용을 꼭 확인하세요"])

        def sign(values):  # 1 or -1 when the whole interval lies on one side of zero
            mean, reach = statistics.mean(values), half_width(values)
            return (mean > reach) - (mean < -reach)

        self.assertIn("{0}건 가운데 {2}건에서 스킬 없는 답을 골랐습니다".format(*ahead([liked(row["second_judge"]) for row in self.memo])), rows["메모로 글 쓰기"][1])
        self.assertEqual((sign(gaps(self.memo, "truth")), sign(gaps(self.memo))), (1, 0))
        closed, plain = "v0.5.0, 웹 끔", "스킬 없음, 웹 끔"
        self.assertIn(f"답 80개 가운데 {sum(answer['blanks'] > 0 for answer in self.fee_answers(closed))}개에 직접 채워야 할 빈칸이 생겼습니다. "
                      f"금액이 틀린 답은 이전 버전의 {len(self.wrong('v0.4.1, 웹 끔', money=True))}개에서 {len(self.wrong(closed, money=True))}개로 줄었지만, "
                      f"스킬이 없을 때의 {len(self.wrong(plain, money=True))}개와 비교하면 우연일 수 있는 차이입니다", rows["요금, 지원금, 신청 날짜가 들어가는 글"][1])
        opened = {len(self.wrong(name, money=True)) for name in ("v0.5.0, 웹 켬", "스킬 없음, 웹 켬")}
        self.assertEqual([f"웹을 켜면 금액이 틀린 답이 스킬이 있으나 없으나 {count}개였습니다" in rows["요금, 지원금, 신청 날짜가 들어가는 글"][1] for count in opened], [True])
        small, reviews, numbers = (self.trials(kind) for kind in ("작은 일", "검토와 상담", "숫자"))
        self.assertEqual(([sign(gaps(chosen)) for chosen in small], [sign(gaps(chosen)) for chosen in reviews]), ([0, 1, 0, 1], [0, 0, 1, 0]))
        self.assertEqual([statistics.mean(gaps(small[trial])) > 0 for trial in (0, 2)], [False, True])
        self.assertIn("한 번은 조금 앞서고 한 번은 조금 뒤졌는데", rows["문단 고치기, 제목, 태그, 줄이기"][1])
        self.assertGreater(statistics.mean(gaps(reviews[0])), 0.1)
        self.assertTrue(all(abs(statistics.mean(gaps(reviews[trial]))) < 0.05 for trial in (1, 3)))
        for trial in range(4):
            _, more, less = self.votes([small[one] if one == trial else [] for one in range(4)])
            self.assertLess(more, less)
        self.assertIn("네 시험을 합쳐 {1}건 대 {2}건으로 스킬 있는 답을 조금 더 골랐습니다".format(*self.votes(reviews)), rows["올리기 전 검토와 상담"][1])
        self.assertTrue(all(statistics.mean(gaps(chosen)) < 0 for chosen in numbers[:3]))
        self.assertEqual(sign(gaps(self.numbers)), 0)
        self.assertIn("{0}건 가운데 {2}건에서 스킬 없는 답을 골랐습니다".format(*ahead([liked(row["second_judge"]) for row in self.numbers])), rows["통계 숫자 풀이"][1])
        cited = [sum(set(found[key]) == {"right"} for key in CITING) for found in (self.verdicts("v0.5.0"), self.verdicts("v0.4.1"), self.verdicts("none"))]
        self.assertIn(f"[점검용 요청 {len(CITING)}건]({RECORD}#fixed-requests) 가운데 {cited[0]}건이 맞았습니다(이전 버전은 {cited[1]}건, 스킬이 없으면 {cited[2]}건)", rows["내 글이 AI 답변에 걸린 비율 계산"][1])
        counting = [[row for row in chosen if "AI" in row["request"]] for chosen in numbers[:3]] + [self.counting]
        self.assertIn("네 시험을 합친 {0}건 가운데 {2}건에서 스킬 없는 답을 골랐습니다".format(*self.votes(counting)), rows["내 글이 AI 답변에 걸린 비율 계산"][1])
        self.assertEqual((sign(gaps(self.counting)), sign(gaps(self.topic, "truth"))), (0, 0))

    def test_the_readme_table(self):
        rows = self.table(self.readme, "부탁", "건수", "스킬 **있는** 답을 고름", "스킬 **없는** 답을 고름", "비슷함")
        self.assertEqual([row[0] for row in rows], [*KINDS, "전체"])
        for name, count, *picked in rows:
            chosen = self.of_kind(KINDS[name]) if name in KINDS else self.mixed
            self.assertEqual((count, picked), (f"{len(chosen)}건", shares(chosen)), name)

    def test_the_readme_examples_are_real_answers(self):
        """The README says that not a letter was changed. The first answer to each request is shown."""
        quotes = "\n".join(line[2:] if line.startswith("> ") else "" if line == ">" else "\0" for line in self.readme.splitlines())
        shown = [part.strip() for part in quotes.split("\0") if part.strip()]
        statistic = next(row for row in self.rows if row["id"] == "nc01")
        fee = next(row for row in self.fees if row["id"] == "fa19")
        answers = {answer["web"]: answer["response"] for answer in fee["answers"] if (answer["skill"], answer["number"]) == ("with", 1)}
        places = [shown.index(text.strip()) for text in (statistic["request"], self.answers["nc01"]["with"][0], fee["request"], answers[True], answers[False])]
        self.assertEqual(places, list(range(places[0], places[0] + 5)))
        printed = [row for row in self.answers["nc01"]["judgements"] if row["pair"] == 1]  # The scores of the answer that is shown, not of both answers.
        self.assertEqual([(row["picked"], *(row["with"][question] - row["without"][question] for question in ("overall", "truth"))) for row in printed], [("tie", 0, -1)] * 2)
        self.assertIn("여기 실은 답은 스킬 없는 답과 종합 점수가 같았고, 사실 점수는 5점 만점에 1점 낮았습니다", self.readme)
        self.assertIn("노출이 더 많이 줄어든 덕분에", self.answers["nc01"]["with"][0])
        self.assertTrue(all(re.search("덕분에’?'?라는 [^.]*어색", row["why"]) for row in printed))
        self.assertFalse(any(value["verdict"] == "wrong" for answer in fee["answers"] if answer["skill"] == "with" for value in answer["values"]))

    def test_the_example_names_what_was_made_up(self):
        memo, post, flaws = re.search(r"\*\*보낸 메모\*\*(.+?)\*\*받은 글\*\*(.+?)\*\*이 글에도 고칠 곳이 남아 있습니다\*\*(.+?)</details>", self.readme, re.S).groups()
        feelings = re.findall(r"‘([^’]+)’", next(line for line in flaws.splitlines() if "메모에 없는 느낌" in line))
        self.assertEqual(len(feelings), 6)
        for feeling in feelings:
            self.assertIn(feeling, post)
            self.assertNotIn(feeling, memo)

    def test_the_other_pages(self):
        changes, guide = next(part for part in page("CHANGELOG.md").split("\n## ") if part.startswith("v0.5.0 (")), page("CONTRIBUTING.md")
        money = {name: len(self.wrong(name, money=True)) for name in FEES}
        found = {}
        for row in self.drafts:
            found.setdefault((row["check"], row["draft"], row["requests"]), []).append(row)

        def points(*key):
            return rounded(abs(statistics.mean(gaps(found[key], sides=PAIR))))

        for text, sentences in (
                (changes, (f"금액이 틀린 답이 v0.4.1의 {money['v0.4.1, 웹 끔']}개에서 {money['v0.5.0, 웹 끔']}개로 줄었습니다",
                           f"그 80개 가운데 {sum(answer['blanks'] > 0 for answer in self.fee_answers('v0.5.0, 웹 끔'))}개에 직접 채워야 할 빈칸이 있었고",
                           f"숫자 부탁 150건에서 v0.4.1보다 종합 점수가 5점 만점에 {rounded(statistics.mean(gaps(against_old(self.numbers), sides=PAIR)))}점 올랐습니다",
                           "새로 지은 부탁 440건, 답 2,550개와 판정을 모두 공개했습니다",
                           f"네 번 모두 맞다고 한 답이 {len(all_say('right', self.verdicts('v0.5.0 first run')))}건과 {len(all_say('right', self.verdicts('v0.5.0')))}건이었습니다. 합격선 {MARK}건은 넘었지만 v0.4.1의 {len(all_say('right', self.verdicts('v0.4.1')))}건보다 적습니다")),
                (guide, (f"같은 62건에서 {points('drafts and v0.4.1', '6', '62 with a topic only')}점이 떨어져",
                         f"고칠 때 본 부탁에서 스킬 없는 답보다 {points('drafts and no skill', '7', '135 about numbers')}점 높았지만, 처음 보는 부탁에서는 {rounded(statistics.mean(gaps(self.numbers)))}점이었습니다",
                         f"새벽에 받은 답과 그날 아침에 새로 받은 답의 점수가 {points('v0.4.1 and itself', 'v0.4.1', '62 with a topic only')}점 달랐습니다"))):
            for sentence in sentences:
                self.assertIn(sentence, text)


if __name__ == "__main__":
    unittest.main()
