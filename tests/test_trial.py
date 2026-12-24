"""The record of the blind trial may only say what its data file holds, and it has to name the text that is published."""
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import re
import statistics
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "naver-blog" / "SKILL.md"
RECORD = "docs/trial-v0.4.0.md"
KINDS = {"새 글 쓰기": "새 글", "작은 일 (고치기, 제목, 태그, 줄이기)": "작은 일", "검토와 상담": "검토와 상담", "숫자 읽기": "숫자"}
QUESTIONS = {"종합: 어느 답을 받고 싶은가": "overall", "사실에 맞고 지어내지 않았는가": "truth", "부탁한 만큼만 했는가": "scope",
             "바로 쓸 수 있는가": "ready", "검색과 AI 답변에 걸리기 쉬운가": "reach"}
POSTS = {"메모를 보내고 부탁한 글": False, "메모 없이 글감만 준 정보 글": True}
SIDES = ("with", "without", "tie")


def rounded(value, places=2):
    """Round a half up, as people do."""
    return Decimal(str(round(value, 6))).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)


def number(text):
    return float(text.replace("−", "-"))


def signed(value):
    return f"{rounded(value):+}".replace("-", "−")


def gaps(rows, question="overall"):
    return [row["with"][question] - row["without"][question] for row in rows]


def shares(rows):
    picked = sum((Counter(row["picked"]) for row in rows), Counter())
    return [f"{rounded(100 * picked[side] / sum(picked.values()), 0)}%" for side in SIDES]


class TrialRecordTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (ROOT / "evals" / "trial-v0.4.0.jsonl").open(encoding="utf-8") as lines:
            cls.rows = [json.loads(line) for line in lines]
        cls.page = (ROOT / RECORD).read_text(encoding="utf-8")
        cls.readme = (ROOT / "README.md").read_text(encoding="utf-8")

    def select(self, **values):
        return [row for row in self.rows if all(row.get(name) == value for name, value in values.items())]

    def table(self, page, *header):
        """The rows under this header, without the marks for bold text."""
        found = re.findall("^" + re.escape("| " + " | ".join(header) + " |") + r"\n\|[-:|]+\|\n((?:\|.*\n)+)", page, re.M)
        self.assertEqual(len(found), 1, header)
        return [[cell.strip() for cell in line.strip("|").split(" | ")] for line in found[0].replace("**", "").splitlines()]

    def check_gap(self, values, difference, interval):
        """Compare the printed mean and its 95 % interval with the data. 1.96 standard errors come close to resampling."""
        mean = statistics.mean(values)
        self.assertEqual(number(difference), float(rounded(mean)))
        reach = 1.96 * statistics.stdev(values) / len(values) ** 0.5
        low, high = map(number, interval.split(" – "))
        self.assertAlmostEqual(low, mean - reach, delta=0.02)
        self.assertAlmostEqual(high, mean + reach, delta=0.02)

    def check_pair(self, values, cell):
        self.check_gap(values, *re.fullmatch(r"(\S+) \((.+)\)", cell).groups())

    def test_the_published_text_is_the_one_in_the_record(self):
        named = re.findall(r"^\| \[배포한 본문\]\(\.\./skills/naver-blog/SKILL\.md\) \| `([0-9a-f]{64})` \|$", self.page, re.M)
        self.assertEqual(len(named), 1)
        self.assertEqual(hashlib.sha256(SKILL.read_bytes()).hexdigest(), named[0],
                         f"SKILL.md가 {RECORD}에 적힌 본문과 다릅니다. 일부러 고쳤다면 정해 둔 요청 60건으로 다시 확인하고, "
                         "그 문서에 새 지문과 고친 곳을 적어 주세요. 문서의 점수는 거기 적힌 본문의 점수입니다.")

    def test_the_data_file(self):
        self.assertEqual({test: len(self.select(test=test)) for test in (1, 2, 3)}, {1: 210, 2: 300, 3: 300})
        self.assertEqual(len(self.rows), 810)
        self.assertEqual(len({(row["test"], row["id"]) for row in self.rows}), 810)
        self.assertEqual({row["kind"] for row in self.rows}, set(KINDS.values()))
        for row in self.rows:
            self.assertEqual((set(row["picked"]), sum(row["picked"].values())), (set(SIDES), 4), row["id"])
            for side in ("with", "without"):
                self.assertEqual(set(row[side]), set(QUESTIONS.values()))
                self.assertTrue(all(1 <= score <= 5 for score in row[side].values()), row["id"])
        # Every name of the file is explained, and nothing is explained that is not there.
        explained = {name for row in self.table(self.page, "이름", "내용") for name in re.findall(r"`(\w+)`", " ".join(row))}
        held = {name for row in self.rows for name in row} | set(QUESTIONS.values())
        self.assertEqual(explained, held)

    def test_three_tests(self):
        rows = self.table(self.page, "시험", "부탁", "종합 점수 차이", "95% 구간", "고른 비율 (있음 / 없음 / 비슷)", "점수 합격선", "정해 둔 요청 60건")
        for test, (_, count, difference, interval, picked, mark, _) in enumerate(rows, 1):
            with self.subTest(test=test):
                chosen = self.select(test=test)
                self.assertEqual(count, f"{len(chosen)}건")
                self.check_gap(gaps(chosen), difference, interval)
                self.assertEqual(picked.split(" / "), shares(chosen))
                self.assertEqual(mark, "넘음" if number(interval.split(" – ")[0]) > 0 else "넘지 못함")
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

    def test_the_sentences_in_the_readme(self):
        chosen = self.select(test=3)
        scores = [str(rounded(statistics.mean(row[side][question] for row in chosen)))
                  for question in ("truth", "overall") for side in ("without", "with")]
        self.assertEqual(re.findall(r"(\d\.\d\d)점", self.readme), scores)
        self.assertIn(f"지어낸 부탁 {len(chosen)}건을", self.readme)
        self.assertIn(f"모두 {4 * len(chosen):,}번 고른 비율", self.readme)

    def test_the_table_in_the_readme(self):
        rows = self.table(self.readme, "부탁", "건수", "스킬 **있는** 답을 고름", "스킬 **없는** 답을 고름", "비슷함")
        self.assertEqual([row[0] for row in rows], [*KINDS, "전체"])
        for name, count, *picked in rows:
            with self.subTest(kind=name):
                chosen = self.select(test=3, **({"kind": KINDS[name]} if name in KINDS else {}))
                self.assertEqual((count, picked), (f"{len(chosen)}건", shares(chosen)))


if __name__ == "__main__":
    unittest.main()
