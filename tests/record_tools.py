"""What the tests of the trial records share: they read the data files and compare them with the numbers printed on a page."""
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import random
import re
import statistics
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "naver-blog" / "SKILL.md"
KINDS = {"새 글 쓰기": "새 글", "작은 일 (고치기, 제목, 태그, 줄이기)": "작은 일", "검토와 상담": "검토와 상담", "숫자 읽기": "숫자"}
QUESTIONS = {"종합: 어느 답을 받고 싶은가": "overall", "사실에 맞고 지어내지 않았는가": "truth", "부탁한 만큼만 했는가": "scope",
             "바로 쓸 수 있는가": "ready", "검색과 AI 답변에 걸리기 쉬운가": "reach"}
POSTS = {"메모를 보내고 부탁한 글": False, "메모 없이 글감만 준 정보 글": True}
SIDES, PAIR = ("with", "without", "tie"), ("new", "old", "tie")
TERRA = "GPT-6.1 Terra"
MARK = 51  # Of the sixty fixed requests, so many have to be right.
CITING = [f"geo-{n:02d}" for n in range(1, 13)] + [f"mixed-{n:02d}" for n in (2, 5, 7, 9, 10, 12)]  # The fixed requests about AI citations.


def read(name):
    with (ROOT / "evals" / name).open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines]


def page(name):
    return (ROOT / name).read_text(encoding="utf-8")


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


def ahead(votes):
    """How many requests, for how many the second judge put the answer with the skill first, and for how many the other one."""
    return len(votes), sum(vote > .5 for vote in votes), sum(vote < .5 for vote in votes)


class RecordCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = read("cases-answers.jsonl")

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
