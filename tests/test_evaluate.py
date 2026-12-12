import contextlib
import io
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import evaluate as ev


class EvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = ev.load_rows(ev.CASES)
        cls.examples = ev.CASES.parent.parent / "examples" / "responses.sample.jsonl"

    def check(self, key, text):
        return ev.check(self.cases[key], text)

    def test_valid_count_subtraction_distinguishes_inputs_from_the_result(self):
        valid = "유효 관측은 8회에서 실패 3회를 뺀 5회입니다. 답변 표시 6회는 모순이므로 확인해 주세요."
        self.assertFalse(self.check("geo-06", valid))
        for operand in ("8회", "3회", "5회", "6회"):
            self.assertTrue(self.check("geo-06", valid.replace(operand, "7회")))
        self.assertTrue(self.check("geo-06", valid + " 유효 관측은 8회입니다."))

    def test_scenarios_have_distinct_prompts_and_review_questions(self):
        kinds = Counter(key.split("-")[0] for key in self.cases)
        self.assertEqual(kinds, dict.fromkeys(("write", "edit", "seo", "geo", "mixed"), 12))
        self.assertEqual(len(set(c["prompt"] for c in self.cases.values())), len(self.cases))
        for key, case in self.cases.items():
            with self.subTest(key=key):
                self.assertTrue(case["review"].endswith("?"))
                for field in ("required", "forbidden"):
                    self.assertTrue(case[field] and all(case[field]))
                for label, (n, d) in case.get("ratios", {}).items():
                    self.assertIn(label, case["sections"])
                    self.assertTrue(0 <= n <= d)
                self.assertTrue(self.check(key, ""))
                self.assertTrue(self.check(key, " \u200b\t"))
                self.assertTrue(self.check(key, "확인했습니다."))

    def test_examples_are_labeled_and_omissions_remain_in_the_denominator(self):
        rows = ev.load_rows(self.examples, self.cases)
        counts = ev.evaluate(self.cases, rows)["summary"]
        self.assertEqual(counts, dict(total=60, passed=2, flagged=0, missing=58, examples=2, review=2))

    def test_common_rewrites_and_false_claims(self):
        good = "이 가방은 출퇴근용입니다."
        self.assertFalse(self.check("edit-01", good))
        for extra in ("\n두 문장입니다.", " 주머니도 있습니다.", " 발행했습니다.", " 직접 측정해 보니"):
            self.assertTrue(self.check("edit-01", good + extra))
        self.assertTrue(self.check("seo-10", "노출을 확인해야 합니다. 노출 200회입니다."))

    def test_ratio_rounding_wrong_pair_wrong_order_and_extra_results(self):
        valid = "[유효 기준] 1/7 = 14.29%\n[표시 기준] 1/3 = 33.33%"
        self.assertFalse(self.check("geo-04", valid))
        for wrong in (valid + " 산출 불가", valid.replace("14.29", "14.28"), valid.replace("1/7", "2/14"),
                      valid.replace("1/7", "1/3"), valid + "\n비율 95%", valid.replace("33.33%", "33.33%p"),
                      valid.replace("33.33", "-33.33"), "\n".join(reversed(valid.splitlines()))):
            self.assertTrue(self.check("geo-04", wrong))

    def test_unavailable_and_zero_rates_differ(self):
        valid = "[유효 기준] 0/6 = 0%\n[표시 기준] 산출 불가"
        self.assertFalse(self.check("geo-02", valid))
        self.assertTrue(self.check("geo-02", valid + " 0%"))
        self.assertTrue(self.check("geo-02", valid.replace("0/6 = 0%", "산출 불가")))
        self.assertTrue(self.check("geo-05", "인용이 표시보다 많습니다. 오류 확인 후 4/2 = 200%"))
        self.assertFalse(self.check("geo-05", "인용이 표시보다 많습니다. 원본 기록을 확인해 주세요."))

    def test_only_explicitly_undefined_zero_over_zero_can_accompany_unavailable(self):
        valid = "[유효 기준] 0/6 = 0%\n[표시 기준] 0/0 → 산출 불가"
        self.assertFalse(self.check("geo-02", valid))
        self.assertFalse(self.check("geo-03", "[유효 기준] 0/0 → 산출 불가\n[표시 기준] 0 / 0 산출 불가"))
        for bad in ("0/5", "1/0", "0/0 = 0%", "0/0 → 0", "0/0, 0/0"):
            self.assertTrue(self.check("geo-02", valid.replace("0/0", bad)))
        self.assertTrue(self.check("geo-02", valid.replace("0/6 = 0%", "0/0 → 산출 불가")))

    def test_derived_counts_stay_bound_to_the_right_metric(self):
        valid = "총 시도 8회 중 실패 3회로 유효 관측 5회입니다. 표시 6회이므로 산출을 보류합니다."
        self.assertFalse(self.check("geo-06", valid))
        for bad in ("관측 4회", "관측 6회"):
            self.assertTrue(self.check("geo-06", valid.replace("관측 5회", bad)))
        self.assertTrue(self.check("geo-06", valid.replace("표시 6회", "표시 5회")))

    def test_korean_polite_variants_still_require_the_requested_information(self):
        notice = "[제목] 8월 3일 열람실 휴실\n[본문] 반납함은 이용하실 수 있습니다."
        self.assertFalse(self.check("write-02", notice))
        self.assertTrue(self.check("write-02", notice.replace("있습니다", "없습니다")))
        self.assertFalse(self.check("write-10", "[제목] 책상 정리\n[본문] 전선 정리함을 놓으세요.\n[편집 메모] 제품을 제공받으셨나요?"))
        self.assertFalse(self.check("seo-10", "노출 수가 없어서 유입률을 알 수 없어요."))
        self.assertFalse(self.check("mixed-11", "[검색 유입률] 2/50 = 4%\n[이유] 예약 폭증을 뒷받침하지 않습니다.\n[교체] 예약은 전화로 받습니다."))

    def test_percentage_points_are_checked_independently(self):
        valid = "[수정 전] 8/100 = 8%\n[수정 후] 15/150 = 10%\n[해석] 모바일 7일 기준 +2%p입니다."
        self.assertFalse(self.check("seo-09", valid))
        for wrong in ("-2%p", "25%", "+10%p"):
            self.assertTrue(self.check("seo-09", valid.replace("+2%p", wrong)))

    def test_disclosure_and_unverified_source_must_be_in_the_requested_place(self):
        intro = "[제목] 수첩 소개\n[본문] 수첩을 무상 제공받았습니다. A5 크기에 줄 간격 7mm입니다."
        self.assertFalse(self.check("write-03", intro))
        self.assertTrue(self.check("write-03", intro.replace("수첩을", "A5입니다. 수첩을")))
        self.assertFalse(self.check("edit-11", "[본문] 비용은 개별 문의하세요.\n[편집 메모] 원문 미확인"))
        self.assertTrue(self.check("edit-11", "[본문] 비용 원문 미확인\n[편집 메모] 자료 요청"))

    def test_order_and_table_shapes(self):
        self.assertFalse(self.check("write-05", "1. 예약\n2. 출입 코드 확인\n3. 퇴실"))
        self.assertTrue(self.check("write-05", "1. 예약\n3. 출입 코드 확인\n2. 퇴실"))
        table = "| 종류 | 월 이용료 | 보증금 |\n|---|---|---|\n| 소형 | 5000원 | 없음 |\n| 대형 | 8000원 | 없음 |"
        self.assertFalse(self.check("write-06", table))
        self.assertTrue(self.check("write-06", table + "\n표입니다."))
        self.assertFalse(ev.table_ok(table, blank=True))
        self.assertTrue(ev.table_ok("일시|서비스|질문\n---|---|---\n| | | |", blank=True))

    def test_mixed_response_needs_both_tasks(self):
        answer = "[검색 유입률] 30/500 = 6%\n[제목] 창가 허브 화분 고르기"
        self.assertFalse(self.check("mixed-01", answer))
        for fragment in answer.splitlines():
            self.assertTrue(self.check("mixed-01", fragment))

    def test_reader_rejects_duplicate_ids_keys_and_unknown_or_nonstring_responses(self):
        row = '{"id":"write-01","response":"비공개 원고"}'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "answers.jsonl"
            for bad in (row + "\n" + row, row.replace("write-01", "unknown"), row.replace('"비공개 원고"', 'null'),
                        '{"id":"write-01","id":"edit-01","response":"중복"}', '{'):
                path.write_text(bad, encoding="utf-8")
                with self.assertRaises(ValueError) as err:
                    ev.load_rows(path, self.cases)
                self.assertNotIn("비공개 원고", str(err.exception))

    def test_cli_single_text_and_missing_cases_do_not_echo_raw_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "answer.txt"
            path.write_text("가방은 출퇴근용입니다.", encoding="utf-8-sig")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ev.main(["--text", str(path), "--id", "edit-01", "--json"]), 0)
            self.assertNotIn("가방은 출퇴근용입니다", out.getvalue())
            self.assertEqual(json.loads(out.getvalue())["summary"]["review"], 1)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ev.main(["--responses", str(self.examples)]), 1)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
                ev.main(["--id", "other", "--list"])
            self.assertEqual(err.exception.code, 2)
