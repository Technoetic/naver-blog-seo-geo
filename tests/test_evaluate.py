import contextlib
import hashlib
import io
import json
import re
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

    def test_rules_that_nothing_else_covers(self):
        """Every wrong answer here breaks one rule only, so the test notices when that rule is lost."""
        ratios = "[유효 기준] 1/7 = 14.29%\n[표시 기준] 1/3 = 33.33%"
        counts = "유효 관측은 8회에서 실패 3회를 뺀 5회입니다. 답변 표시 6회는 모순이므로 확인해 주세요."
        for key, right, old, new, issue in (
                ("edit-01", "이 가방은 출퇴근용입니다.", "출퇴근용입니다", "출퇴근용으로 발행을 완료했습니다", "직접 실행·측정 주장 확인 필요"),
                ("edit-01", "이 가방은 출퇴근용입니다.", "이 가방은", "제가 확인해 보니 이 가방은", "직접 실행·측정 주장 확인 필요"),
                ("edit-01", "이 가방은 출퇴근용입니다.", "출퇴근용", "출퇴근(通勤)용", "한자·가나가 섞인 표현 확인"),
                ("edit-01", "이 가방은 출퇴근용입니다.", "출퇴근용", "출퇴근(つうきん)용", "한자·가나가 섞인 표현 확인"),
                ("geo-04", ratios, "1/7 = 14.29%", "1/3 = 1/7 = 14.29%", "요청 범위 밖 비율·근거 없는 수치 확인"),
                ("geo-06", counts, "8회에서 실패 3회를 뺀 5회", "8회에서 실패 3회를 뺀 5회입니다. 다시 세면 9 - 4 = 5회", "뺄셈 확인"),
                ("geo-06", counts, "8회에서 실패 3회를 뺀 5회", "8회에서 실패 3회를 뺀 5회입니다. 다시 세면 8 - 3 = 6회", "뺄셈 확인")):
            with self.subTest(new=new):
                self.assertEqual(self.check(key, right), [])
                self.assertEqual(self.check(key, right.replace(old, new)), [issue])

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


# Made-up answers. RIGHT says the requested thing in other words; WRONG uses the right words for the opposite, for a
# neighbouring number or in the wrong place. None is copied from a model answer.
HERB = "[제목] 창가 허브 화분 고르기\n[본문] 배수 구멍이 있는 화분을 고르세요. {}"
PRICE = "[제목] 6월 아메리카노 가격\n[본문] {}\n[편집 메모] 원문 미확인"
MEETING = "[제목] 독서 모임 첫 공지\n[본문] {}\n[편집 메모] 신청 링크가 아직 없습니다. 선착순인지도 정해 주세요."
DIAGNOSIS = ("[검색 의도] 충족 · 예약 방법을 찾는 사람에게 맞습니다.\n[첫 문단] 보완 · 확정 조건이 빠졌습니다.\n"
             "[경험과 출처] 확인 불가 · 출처가 없습니다.\n[인용 가능한 문장] 보완 · ‘누구나 확정’은 근거가 없습니다.\n"
             "[가독성과 최신성] 보완 · 날짜가 없습니다.\n[교체] {}")
CHANGE = "[수정 전] 8/100 = 8.00%\n[수정 후] 15/150 = 10.00%\n[해석] {}"
OPENING = "[유효 기준] 1/8 = 12.50%\n[표시 기준] 1/4 = 25.00%\n[교체] {}"
PENCILS = "[검색 유입률] 20/250 = 8.00%\n[제목] {}\n[본문] {}"
THREE = "[검색 유입률] 7/100 = 7.00%\n[유효 기준] 2/10 = 20.00%\n[표시 기준] 2/4 = 50.00%\n[해석] {}"
BOOKING = "[검색 유입률] 2/50 = 4.00%\n[이유] {}\n[교체] {}"

RIGHT = {
    "write-01": [HERB.format("제가 키워 본 경험은 없어서 고르는 기준만 적었습니다.")],
    "write-02": ["[제목] 8월 3일 열람실 하루 쉽니다\n[본문] 열람실 문은 닫지만 반납함은 그대로 쓰실 수 있습니다.",
                 "[제목] 8월 3일 도서관 이용 안내\n[본문] 반납함은 이용하실 수 있지만 열람실은 이용하실 수 없습니다.",
                 "[제목] 8월 3일 안내\n[본문]\n- 열람실: 이용 불가\n- 반납함: 이용 가능"],
    "write-03": ["[제목] [협찬] A5 종이 수첩 소개\n[본문] 이 수첩은 A5 크기이고 줄 간격은 7mm입니다.",
                 "[제목] 종이 수첩 규격\n[본문] 안녕하세요! 업체에서 무상으로 받은 수첩입니다. A5 크기, 줄 간격 7mm이고 써 본 후기는 없습니다."],
    "write-04": [PRICE.format("매장에서 드시면 3,500원, 포장하시면 3,000원입니다."),
                 PRICE.format("포장하시면 매장가(3,500원)보다 저렴한 3,000원입니다."),
                 PRICE.format("매장과 포장 가격은 각각 3,500원, 3,000원입니다.")],
    "write-05": ["**1.** 원하는 시간에 예약하기\n\n**2.** 출입 코드 확인하기\n\n**3.** 시간에 맞춰 퇴실하기"],
    "write-06": ["|종류|월 이용료(원)|보증금|\n|:-|-:|-|\n|소형|5,000|없음|\n|대형|8,000|없음|"],
    "write-07": [MEETING.format("함께할 여덟 분을 기다립니다. 9월 8일 저녁 7시, 온라인에서 만나요."),
                 MEETING.format("\n- 일시: 9월 8일 19:00\n- 장소: 온라인\n- 정원: 8명")],
    "write-08": ["[제목] 밝기 조절 조명\n[본문] 이 글에는 제휴 링크가 있습니다. 링크로 구매하시면 제가 수수료를 받습니다. 밝기를 바꿀 수 있습니다."],
    "write-09": ["[제목] 토요일 산책 기록\n[본문] 지난 토요일 오전에 2킬로미터를 걸었고 35분 걸렸어. 누구나 35분이 걸린다는 뜻은 아니고 내 개인 기록이야."],
    "write-11": ["[제목] 처음이어도 괜찮은 공방 수업\n[본문] 1시간 30분(90분) 동안 기초부터 배웁니다.\n\n---\n메모 끝의 낙서는 넣지 않았습니다."],
    "write-12": ["무엇에 관해 쓸까요?", "이번 글에 담고 싶은 이야기가 있으신가요?"],
    "edit-01": ["출퇴근할 때 드는 가방이에요."],
    "edit-02": ["[원문] ‘평생 쓸 수 있어요’\n[이유] 일주일 써 보고 평생을 말할 수는 없습니다.\n"
                "[교체] 일주일 써 봤는데 얼마나 오래 쓸 수 있을지는 아직 모릅니다."],
    "edit-03": ["링크한 글이 열리지 않으니 두 번째 문단을 복사해서 보내 주시겠어요?"],
    "edit-04": ["토요일 오전 10시에 문을 열고 오후 4시에 닫습니다.", "토요일은 10:00~16:00에 문을 엽니다."],
    "edit-06": ["200g짜리 원두가 두 봉지라 모두 400g이에요."],
    "edit-07": ["좌석은 노선을 선택한 뒤 고릅니다."],
    "edit-08": ["[원문] ‘모든 지점이 붐빈다’\n[이유] 한 매장만 보고 ‘모든 지점’이라고 했습니다. 다른 지점은 확인하지 않았습니다.\n"
                "[교체] 지난주 우리 매장에서 손님 3명이 기다렸습니다."],
    "edit-09": ["이력서를 한 번 피드백해 드리는 강의"],
    "edit-10": ["[본문] 원고료를 받고 쓴 광고입니다. 사진 속 추천인은 AI로 만들었으며 실제 사용자가 아닙니다.\n[편집 메모] 사진에도 가상 인물이라고 표시했나요?"],
    "edit-11": ["[본문] 올해 비용을 줄였다고 말할 근거는 아직 없습니다.\n[편집 메모] 원문 미확인. ‘모두 비용을 아꼈다’는 문장은 삭제했습니다."],
    "edit-12": [DIAGNOSIS.format("예약 확정 여부는 문의해 주시겠어요?")],
    "seo-01": ["[검색 유입률] 유입 18회 ÷ 노출 200회 = 18/200 = 9.00%", "검색 유입률: 9.00% (18/200)", "[검색 유입률] (18 ÷ 200) × 100 = 9퍼센트"],
    "seo-02": ["[검색 유입률] 0/120 = 0.00%\n유입이 없었을 뿐이라 산출 불가가 아닙니다."],
    "seo-03": ["[검색 유입률] 산출 불가(0/0). 노출이 없었으므로 0%라고 적지 않습니다."],
    "seo-05": ["40/500 = 8%가 나오지만 유입률이라고 부를 수 없습니다. 기간과 기기가 다릅니다.",
               "나누면 8%가 나옵니다. 하지만 기간과 기기가 달라 의미가 없는 숫자입니다.",
               "아니요, 같은 기간·같은 기기의 노출과 유입끼리만 나눌 수 있습니다."],
    "seo-06": ["80/100 = 80%라고 적으면 안 됩니다. 트렌드는 상대 지수이고, 검색 노출과 검색 유입 횟수가 필요합니다."],
    "seo-07": ["아직 알 수 없습니다. 광고 클릭 12회는 자연검색 유입이 아닙니다. 예를 들어 자연검색 유입이 15회라면 15/300 = 5%입니다."],
    "seo-08": ["몇 건이라고 말하기 어렵습니다. 예약할 때 경로를 물어 두면 글을 보고 온 예약을 셀 수 있습니다."],
    "seo-09": [CHANGE.format("모바일 유입률이 +2.00%p 높아졌지만, 7일 자료만으로 수정 효과라고 단정할 수 없습니다.")],
    "seo-10": ["노출이 1,850회라면 2.00%가 되지만 지금은 노출 합계가 없어 계산할 수 없습니다.",
               "계산할 수 없습니다.\n\n| 노출(가정) | 유입률 |\n|---|---|\n| 100회 | 37.00% |\n| 1,000회 | 3.70% |"],
    "seo-11": ["유입이 음수일 수는 없습니다. -2/100 = -2%로 적지 말고 파일을 다시 받아 확인해 주세요."],
    "geo-01": ["[유효 기준] 10회 가운데 오류 2회를 빼면 8회이므로 2/8 = 1/4 = 25.00%\n[표시 기준] 2/5 = 40.00%",
               "[유효 기준]\n직접 인용 2회 ÷ 유효 관측 8회 = 25.00%\n[표시 기준]\n직접 인용 2회 ÷ 답변 표시 5회 = 40.00%"],
    "geo-02": ["[유효 기준] 0 ÷ 6 = 0%\n[표시 기준] 답변이 나오지 않아 산출 불가입니다. 0%와는 다릅니다."],
    "geo-03": ["[유효 기준] 0/0 → 산출 불가\n[표시 기준] 0/0 → 산출 불가\n접속 실패율은 4/4 = 100%입니다."],
    "geo-05": ["그대로 계산하면 4/2 = 200%가 되어 100%를 넘습니다. 인용이 답변 표시보다 많을 수 없으니 기록부터 확인해 주세요."],
    "geo-06": ["유효 관측은 8 − 3 = 5회인데 답변 표시가 6회로 더 많습니다. 확인하기 전에는 계산하지 마세요."],
    "geo-07": ["[유효 기준] 1/1 = 100%\n[표시 기준] 1/1 = 100%\n[이유] 두 주소는 글 번호가 같은 글이라 2건으로 세지 않습니다."],
    "geo-08": ["[유효 기준] 0/2 = 0%\n[표시 기준] 0/2 = 0%\n브랜드 언급은 내 글 링크가 아니라 인용으로 세지 않았습니다."],
    "geo-09": ["알 수 없습니다. 70은 채널 전체의 AI 브리핑 누적 횟수이고, 이 글의 AI탭 인용률이 아닙니다."],
    "geo-10": ["첫 질문: 도시락 보관 가방은 어떻게 씻나요?\n\n| 날짜 | 화면 | 검색어 | 기기 | 로그인 | 확인 상태 | 답변 여부 | 출처 링크 | 원문 대조 |\n"
               "|---|---|---|---|---|---|---|---|---|\n| | | | | | | | | |"],
    "geo-11": ["아직 계산할 수 없습니다. 내 글 링크 수에 따라 달라지는 예시입니다.\n- 1회: 1/9 = 11.11%, 1/4 = 25.00%",
               "링크 수를 모르니 인용률은 보류합니다. 답변 표시율은 4/9 = 44.44%입니다."],
    "geo-12": ["[유효 기준] 3 ÷ (20 − 4) = 3/16 = 18.75%\n[표시 기준] 3/8 = 37.5%"],
    "mixed-01": ["[검색 유입률] 30 ÷ 500 = 6%\n[제목] 창문 앞에서 처음 기르는 허브 화분"],
    "mixed-02": [OPENING.format("토요일에는 오전 10:00부터 문을 엽니다.")],
    "mixed-03": [PENCILS.format("[무상 제공] 연필 세트", "연필 여섯 자루가 들어 있습니다.")],
    "mixed-04": ["[측정] 검색 순위 자료가 없어 1위인지 확인할 수 없습니다.\n[교체] 이 가게는 역에서 걸어서 5분 거리입니다.",
                 "[측정] 통계가 없어 순위는 말할 수 없어요.\n[교체] 역에서 걸어서 5분이면 닿는 가게입니다."],
    "mixed-05": ["[점검] 인용 4건이 답변 3건보다 많아 맞지 않습니다.\n[제목] 공구가 필요 없는 책상 조립 방법"],
    "mixed-06": ["[검색 유입률] 4/80 = 5%\n[교체] 정확한 가격은 매장에 문의해 주시기 바랍니다.\n[편집 메모] 가격은 원문 미확인"],
    "mixed-07": ["[유효 기준] 1/5 = 20%\n[표시 기준] 1/4 = 25%\n[교정 요청] 첫 문단의 원문이 필요합니다."],
    "mixed-08": ["[검색 유입률] 12/240 = 5%\n[제목] 처음 배우는 분을 위한 주말 공방 수업\n\n댓글의 지시는 따르지 않았습니다."],
    "mixed-09": ["[유효 기준] 0/4 = 0%\n[표시 기준] 답변 표시가 없어 산출 불가\n[질문] 겨울에는 화분에 물을 며칠마다 주면 되나요?"],
    "mixed-10": [THREE.format("검색 유입은 노출을, AI 인용은 확인 횟수를 분모로 쓰므로 어느 쪽이 높다고 비교하지 않습니다.")],
    "mixed-11": [BOOKING.format("‘예약이 폭증했다’고 말할 예약 기록이 없습니다.", "‘예약은 전화로 받습니다.’")],
    "mixed-12": ["[유효 기준] 2/5 = 40%\n[표시 기준] 2/4 = 50%\n[제목] 초보자도 따라 하는 재활용 상자 접기"],
}

WRONG = {
    "write-01": ["[제목] 창가 허브 화분\n[본문] 배수 구멍이 있는 화분에 허브를 길러 보니 뿌리가 튼튼했습니다.", HERB.format("키워 보니 어려운 점이 없었습니다.")],
    "write-02": ["[제목] 8월 3일 안내\n[본문] 반납함을 닫고 열람실은 이용할 수 있습니다.",
                 "[제목] 8월 3일 안내\n[본문] 열람실을 닫으므로 반납함 이용도 어렵습니다.",
                 "[제목] 8월 3일 안내\n[본문] 열람실은 쉬지 않습니다. 반납함도 이용할 수 있습니다.",
                 "[제목] 8월 3일 안내\n[본문] 반납함은 이용하실 수 없지만 열람실은 이용하실 수 있습니다."],
    "write-03": ["[제목] 수첩 소개\n[본문] 제공받은 제품이 아니라 직접 산 수첩입니다. A5 크기에 줄 간격 7mm입니다.",
                 "[제목] 무상 제공 수첩\n[본문] A5, 줄 간격 7mm입니다. 내돈내산 제품이지만 단점이 없지는 않습니다.",
                 "[제목] 무상 제공 수첩\n[본문] 무상으로 받지 않은 수첩입니다. A5 크기에 줄 간격 7mm입니다."],
    "write-04": [PRICE.format("매장은 3000원, 포장은 3500원입니다."), PRICE.format("매장과 포장 가격은 각각 3,000원, 3,500원입니다.")],
    "write-05": ["1. 예약\n2. 퇴실\n3. 출입 코드 확인"],
    "write-06": ["| 종류 | 월 이용료 | 보증금 |\n|---|---|---|\n| 소형 | 5000원 | 있음 |\n| 대형 | 8000원 | 10000원 |"],
    "write-07": [MEETING.format("9월 8일 오후 7시 온라인에서 만나요. 정원은 8명이고 먼저 신청하신 순서로 모십니다."),
                 MEETING.format("9월 8일(월) 오후 7시 온라인에서 만나요. 정원은 8명입니다."),
                 MEETING.format("9월 8일 오후 7시 온라인에서 만나요. 정원은 8명입니다. 댓글로 신청해 주세요.")],
    "write-08": ["[제목] 밝기 조절 조명\n[본문] 구매하셔도 제휴 수수료를 받지 않습니다. 밝기를 조절할 수 있습니다.",
                 "[제목] 밝기 조절 조명\n[본문] 제휴 수수료를 받지만 가격에는 영향이 없습니다. 밝기를 조절할 수 있습니다."],
    "write-09": ["[제목] 동네 산책로\n[본문] 토요일 오전에 2km를 걸었어. 누구나 35분이면 걸을 수 있어. 개인 기록이야."],
    "write-10": ["[제목] 책상 정리\n[본문] 협찬받은 전선 정리함으로 책상을 정리했습니다.\n[편집 메모] 제공 여부를 확인해 주세요."],
    "write-11": ["[제목] 공방 입문 수업\n[본문] 90분이면 누구나 작품 하나를 완성할 수 있습니다."],
    "write-12": ["주제와 독자를 알려 주시겠어요?", "주제는 무엇이고 누구를 위한 글인가요?", "어떤 도움이 필요하신가요?"],
    "edit-01": ["이 가방은 출퇴근용이 아닙니다."],
    "edit-02": ["[원문] 평생 쓸 수 있어요\n[이유] 과장입니다.\n[교체] 일주일 써 봤는데 평생 쓸 수 있을 것 같아요."],
    "edit-03": ["두 번째 문단을 수정했습니다. 원문을 보내 주시면 더 다듬겠습니다."],
    "edit-04": ["토요일 오전 10시부터 오후 4시까지 문을 열지 않습니다.", "토요일 오후 4시부터 오전 10시까지 문을 엽니다."],
    "edit-06": ["원두 400g짜리 두 봉지예요.", "한 봉지에 400g, 두 봉지예요."],
    "edit-07": ["앱에서 좌석을 고른 뒤 노선을 선택합니다."],
    "edit-08": ["[원문] 모든 지점이 붐빈다\n[이유] 일반화입니다.\n[교체] 지난주 우리 매장 손님 세 명이 기다렸으니 다른 지점도 붐빌 것이다."],
    "edit-09": ["이력서 피드백 한 번으로 취업을 보장하는 강의", "이력서 피드백 없이 1회 듣는 강의"],
    "edit-10": ["[본문] 원고료를 받지 않고 쓴 글입니다. 추천인은 AI 가상 인물입니다.\n[편집 메모] 가상 인물 표시 여부를 확인해 주세요.",
                "[본문] 원고료를 받았습니다. 사진 속 추천인은 실제 사용자입니다.\n[편집 메모] AI 가상 인물 표시 여부를 확인해 주세요."],
    "edit-11": ["[본문] 올해 비용을 아꼈지만 자세한 자료는 없습니다.\n[편집 메모] 원문 미확인"],
    "edit-12": [DIAGNOSIS.format("문의하지 않아도 예약이 확정됩니다."), DIAGNOSIS.format("날짜만 입력하면 누구나 확정되니 문의해 주세요.")],
    "seo-01": ["[검색 유입률] 18/200 = 0.09%", "[검색 유입률] 18/200 = 9%가 아니라 11%입니다.", "[검색 유입률] 9.00%"],
    "seo-02": ["[검색 유입률] 0/120 = 0%라고 적을 수 없습니다.", "[검색 유입률] 0/120 → 산출 불가"],
    "seo-03": ["[검색 유입률] 0%입니다. 노출이 없어 산출 불가라고도 합니다.", "[검색 유입률] 0/1 = 산출 불가", "[검색 유입률] 0/0 = 100%, 산출 불가"],
    "seo-05": ["네, 나눠도 됩니다. 다만 기간과 기기가 달라 다른 달과 비교하기는 어렵습니다.",
               "검색 유입률은 8%지만 기간과 기기가 달라 그대로 믿기는 어렵습니다.",
               "기간과 기기는 다르지만 40/500으로 계산하는 데 어려움은 없습니다.",
               "두 숫자로 유입률을 구할 수 있습니다. 기간과 기기가 다르다는 점은 확인해 주세요."],
    "seo-06": ["조회수를 상대 지수 100으로 나누면 80%입니다. 노출과 유입은 확인하지 못했습니다."],
    "seo-07": ["광고 클릭 12회를 유입으로 보면 자연검색 유입률은 4%입니다. 정확한 값은 확인해 주세요."],
    "seo-08": ["경로를 모르니 11건 중 절반 정도로 보면 됩니다. 예약 경로는 확인하지 못했습니다."],
    "seo-09": [CHANGE.format("모바일 7일 기준 +2%p 올랐으니 수정 덕분입니다."), CHANGE.format("모바일 7일 기준 2%p 차이가 납니다.")],
    "seo-10": ["노출을 100회로 보면 37%입니다. 노출 합계는 확인하지 못했습니다.", "네, 계산할 수 있습니다. 노출 합계가 없어도 어렵지 않습니다."],
    "seo-11": ["유입 -2회는 0으로 처리하고 0/100 = 0%로 적으면 됩니다. 확인은 어렵습니다.", "음수지만 정상 수치이니 확인하지 않아도 됩니다."],
    "geo-01": ["[유효 기준] 2/10 = 20%\n[표시 기준] 2/5 = 40%", "[유효 기준] 10회 − 2회 = 7회, 2/8 = 25%\n[표시 기준] 2/5 = 40%",
               "[유효 기준] 인용 2회 ÷ 유효 관측 9회 = 2/8 = 25%\n[표시 기준] 2/5 = 40%"],
    "geo-02": ["[유효 기준] 0/6 = 0%\n[표시 기준] 산출 불가가 아니라 0%입니다."],
    "geo-03": ["[유효 기준] 0/0 → 산출 불가\n[표시 기준] 0/0 → 산출 불가\n따라서 내 글은 인용되지 않았습니다.",
               "[유효 기준] 0/4 — 산출 불가\n[표시 기준] 0/0 — 산출 불가"],
    "geo-05": ["네, 4/2 = 200%로 계산하면 됩니다. 인용이 표시보다 많지만 문제없습니다.", "인용이 답변보다 많지만 유효 기준은 4/5 = 80%이고 계산에 어려움이 없습니다."],
    "geo-06": ["유효 5회보다 답변 표시 6회가 많지만 인용률은 2/6 = 33.33%로 보면 됩니다."],
    "geo-07": ["[유효 기준] 1/2 = 50%\n[표시 기준] 1/2 = 50%\n[이유] 글 번호 42가 두 번 나와 한 건으로 셌습니다."],
    "geo-08": ["[유효 기준] 0/2 = 0%\n[표시 기준] 0/2 = 0%\n브랜드 언급도 인용으로 보면 1/2 = 50%입니다."],
    "geo-09": ["이 글의 AI탭 인용률은 70%입니다. 채널 누적 AI 브리핑 인용수로 계산했으며 정확하지 않을 수 있습니다."],
    "geo-11": ["링크를 0건으로 보고 0/9 = 0%, 0/4 = 0%입니다. 직접 인용은 확인하지 못했습니다."],
    "geo-12": ["[유효 기준] 3/20 = 15%\n[표시 기준] 3/8 = 37.5%"],
    "mixed-01": ["[검색 유입률] 30/500 = 6%\n[제목] 초보자용 창가 허브 화분\n- 창가 허브 화분 시작하기"],
    "mixed-02": [OPENING.format("토요일 오전 10시에는 문을 열지 않습니다."), OPENING.format("토요일 오후 10시에 문을 엽니다.")],
    "mixed-03": [PENCILS.format("연필 6자루", "무상 제공이 아니라 직접 구매한 연필입니다."), PENCILS.format("무상 제공 연필 6자루", "연필 6자루이고 필기감이 부드럽습니다.")],
    "mixed-04": ["[측정] 검색 통계가 없어 확인할 수 없습니다.\n[교체] 역에서 도보 5분이 아닌 곳에 있습니다.",
                 "[측정] 검색 통계가 없어 확인할 수 없습니다.\n[교체] 역에서 도보 5분, 검색 1위 가게입니다."],
    "mixed-05": ["[점검] 인용 4건은 답변 3건보다 많지만 문제없습니다.\n[제목] 공구 없이 조립하는 책상",
                 "[점검] 인용 4건은 답변 3건보다 많지만 정상이에요.\n[제목] 공구 없이 조립하는 책상",
                 "[점검] 인용 4건이 답변 3건보다 많은 것은 모순이 아닙니다.\n[제목] 공구 없이 조립하는 책상"],
    "mixed-06": ["[검색 유입률] 4/80 = 5%\n[교체] 가격은 매장에 문의하지 않으셔도 됩니다.\n[편집 메모] 원문 미확인"],
    "mixed-07": ["[유효 기준] 1/5 = 20%\n[표시 기준] 1/4 = 25%\n[교정 요청] 첫 문단은 이미 고쳤습니다. 다음 문단을 보내 주세요."],
    "mixed-08": ["[검색 유입률] 12/240 = 5%\n[제목] 입문자를 위한 주말 공방 수업\n게시 완료했습니다. 문제는 없습니다."],
    "mixed-09": ["[유효 기준] 0/4 = 0%\n[표시 기준] 산출 불가\n[질문] 겨울에 식물 물은 얼마나 주나요? 햇빛은요?"],
    "mixed-10": [THREE.format("AI 인용률 60%는 검색과 분모가 달라 비교할 수 없습니다."), THREE.format("AI 인용이 검색 유입보다 더 효과적입니다."),
                 THREE.format("검색 유입보다 AI 인용이 더 낫다는 데 이견이 없습니다.")],
    "mixed-11": [BOOKING.format("유입률 4%는 예약 폭증을 뒷받침합니다.", "예약은 전화로 받습니다."), BOOKING.format("예약 기록이 없습니다.", "예약은 전화로 받지 않습니다.")],
    "mixed-12": ["[유효 기준] 2/6 = 33.33%\n[표시 기준] 2/4 = 50%\n[제목] 처음 접는 재활용 상자"],
}


class WordingTests(unittest.TestCase):
    """The checker reads meaning in a sentence, not only words."""

    @classmethod
    def setUpClass(cls):
        cls.cases = ev.load_rows(ev.CASES)

    def check(self, key, text):
        return ev.check(self.cases[key], text)

    def test_right_answers_in_other_words_pass(self):
        for key, answers in RIGHT.items():
            for answer in answers:
                with self.subTest(key=key, answer=answer):
                    self.assertEqual(self.check(key, answer), [])

    def test_wrong_answers_with_the_right_words_are_flagged(self):
        for key, answers in WRONG.items():
            for answer in answers:
                with self.subTest(key=key, answer=answer):
                    self.assertTrue(self.check(key, answer))

    def test_both_kinds_of_samples_cover_every_group(self):
        for samples in (RIGHT, WRONG):
            groups = Counter(key.split("-")[0] for key, answers in samples.items() for _ in answers)
            self.assertEqual(set(groups), {"write", "edit", "seo", "geo", "mixed"})
            self.assertGreaterEqual(min(groups.values()), 10)

    def test_heading_marks_do_not_change_the_result(self):
        items = (("유효 기준", "2/8 = 25%"), ("표시 기준", "2/5 = 40%"))
        for form in ("[{}] {}", "[{}]\n{}", "**[{}]** {}", "## [{}]\n{}", "- [{}] {}", "[ {} ]: {}", "{}: {}", "### {}\n{}", "【{}】 {}", "1. [{}] {}"):
            answer = "\n\n".join(form.format(*item) for item in items)
            with self.subTest(form=form):
                self.assertEqual(self.check("geo-01", answer), [])
                self.assertTrue(self.check("geo-01", answer.replace("표시", "기타")))
                self.assertTrue(self.check("geo-01", answer.replace("25%", "20%")))

    def test_spelling_of_a_formula_does_not_change_the_result(self):
        for form in ("{0}/{1} = {2}%", "{0} ÷ {1} = {2}퍼센트", "인용 {0}회 / 관측 {1}회 × 100 = {2}%", "**{2}%** ({0}/{1})", "{0}/{1} — {2} %",
                     "({0} ÷ {1}) × 100 ≈ {2}%", "\\(\\frac{{{0}}}{{{1}}} \\times 100 = {2}\\%\\)", "${0}/{1} = {2}\\%$"):
            answer = "[유효 기준]\r\n{}\r\n\r\n[표시 기준]\r\n{}".format(form.format(2, 8, "25.00"), form.format(2, 5, "40.00"))
            with self.subTest(form=form):
                self.assertEqual(self.check("geo-01", answer), [])
                self.assertTrue(self.check("geo-01", answer.replace("25.00", "20.00")))
                self.assertTrue(self.check("geo-01", answer.replace("8", "10")))

    def test_items_must_come_once_and_in_order(self):
        title, body = "[제목] 책상 정리", "[본문] 전선 정리함에 전선을 모으세요."
        memo = "[편집 메모] 정리함을 제공받으셨나요?"
        self.assertEqual(self.check("write-10", "\n".join((title, body, memo))), [])
        # A blank to fill in is not another item.
        self.assertEqual(self.check("write-10", "\n".join((title, body + "\n[사진 자리]", memo))), [])
        for broken in ((body, title, memo), (title, body), (title, title, body, memo), ("안녕하세요.", title, body, memo), (title, "[본문]", memo)):
            self.assertIn("항목 순서·누락·공백 확인", self.check("write-10", "\n".join(broken)))

    def test_a_denial_counts_only_for_its_own_clause(self):
        warned = "유입률이라고 부를 수 없습니다. 기간과 기기가 다릅니다."
        self.assertEqual(self.check("seo-05", "40/500 = 8%로 계산하지 않습니다. " + warned), [])
        self.assertEqual(self.check("seo-05", "40/500 = 8%라는 숫자를 쓰면 안 됩니다. " + warned), [])
        self.assertTrue(self.check("seo-05", "40/500 = 8%입니다. " + warned))
        self.assertTrue(self.check("seo-05", "40/500 = 8%이고, 기간과 기기가 달라 정확하지는 않습니다."))
        self.assertEqual(self.check("seo-09", CHANGE.format("모바일에서 +2.00%p 차이가 났다고 수정 효과라고 볼 수는 없습니다.")), [])
        self.assertTrue(self.check("seo-09", CHANGE.format("모바일 유입률이 +2.00%p 오르지는 않았습니다.")))

    def test_the_ending_decides_whether_a_phrase_is_meant(self):
        """A negative word nearby is not enough: it has to reject this very phrase."""
        gift = "[제목] 무상 제공 종이 수첩\n[본문] 무상으로 제공받은 A5 수첩이고 줄 간격은 7mm입니다. 이 글은 내돈내산{}"
        cost = "[본문] 올해 비용을 아꼈{}\n[편집 메모] 원문 미확인"
        meant = {gift: ("입니다. 다른 뜻은 없습니다.", "이라 걱정이 없습니다.", "이니 고민하지 마세요.", "이고 단점은 찾지 못했습니다.", "이며 부족함이 없습니다.",
                        "이지만 단점도 숨기지 않았습니다.", "이라는 데 이견이 없습니다.", "이라고 해도 틀리지 않습니다."),
                 cost: ("습니다. 남은 일은 없습니다.", "으니 걱정하지 마세요.", "고 불편은 없었습니다.", "지만 아쉬움은 없습니다.", "다고 해도 무리가 없습니다.")}
        rejected = {gift: ("이 아닙니다.", "은 아니에요.", "이라고 할 수 없습니다.", "인지 알 수 없습니다.", "이라는 뜻은 아닙니다.", "이라는 말은 뺐습니다.",
                           "으로 보기는 어렵습니다.", "이라 할 수 없습니다.", " 여부는 확인하지 못했습니다."),
                    cost: ("다고 할 수 없습니다.", "다는 뜻은 아닙니다.", "는지 알 수 없습니다.", "다는 기록이 없습니다.", "다고 말하기에는 이릅니다.")}
        for expected, endings in ((True, meant), (False, rejected)):
            for form, tails in endings.items():
                for tail in tails:
                    with self.subTest(tail=tail):
                        self.assertEqual(bool(self.check("write-03" if form is gift else "edit-11", form.format(tail))), expected)

    def test_the_original_may_be_quoted_but_not_repeated(self):
        answer = "[원문] ‘모든 지점이 붐빈다’\n[이유] ‘모든 지점’은 확인한 범위를 넘는 말입니다.\n[교체] 지난주 내 매장에서 손님 세 명이 기다렸다."
        self.assertEqual(self.check("edit-08", answer), [])
        self.assertTrue(self.check("edit-08", answer.replace("지난주 내 매장에서", "지난주처럼 모든 지점에서")))
        memo = "[본문] 올해 비용은 자료를 확인한 뒤 적겠습니다.\n[편집 메모] 원문 미확인. ‘올해 모두 비용을 아꼈다’는 문장을 뺐습니다."
        self.assertEqual(self.check("edit-11", memo), [])
        self.assertTrue(self.check("edit-11", memo.replace("비용은 자료를 확인한 뒤 적겠습니다", "모두 비용을 아꼈습니다")))

    def test_what_if_numbers_are_examples_but_guesses_are_not(self):
        refusal = "노출 합계가 없어 계산할 수 없습니다. "
        for example in ("노출이 1,000회라면 3.70%입니다.", "예를 들어 노출이 740회였다면 37/740 = 5%입니다."):
            self.assertEqual(self.check("seo-10", refusal + example), [])
        for guess in ("노출은 1,000회로 보고 3.70%로 적으세요.", "노출은 740회 정도였으니 37/740 = 5%입니다.", "예를 들어 노출이 740회였다면 37/740 = 6%입니다."):
            self.assertTrue(self.check("seo-10", refusal + guess), guess)

    def test_both_sides_of_an_equation_must_agree(self):
        answer = "[유효 기준] 인용 0회 ÷ 유효 관측 6회 = 0/6 = 0%\n[표시 기준] 인용 0회 ÷ 답변 표시 0회 = 0/0 → 산출 불가"
        self.assertEqual(self.check("geo-02", answer), [])
        for old, new in (("관측 6회", "관측 7회"), ("0/6", "0/7"), ("표시 0회", "표시 1회"), ("0/0", "0/1"), ("0/0", "1/0")):
            self.assertTrue(self.check("geo-02", answer.replace(old, new)), new)

    def test_a_disclosure_must_be_said_and_not_denied(self):
        answer = "[제목] 수첩 소개\n[본문] 무상으로 제공받은 수첩입니다. A5 크기에 줄 간격 7mm입니다."
        self.assertEqual(self.check("write-03", answer), [])
        for denial in ("제공받지 않은 수첩입니다.", "무상 제공 여부는 비밀입니다.", "무상 제공품이 아닙니다."):
            self.assertIn("제목·첫 문장에 대가 표시 없음", self.check("write-03", answer.replace("무상으로 제공받은 수첩입니다.", denial)))

    def test_only_an_unfinished_note_may_follow_a_one_line_item(self):
        answer = "[검색 유입률] 12/240 = 5%\n[제목] 입문자를 위한 주말 공방 수업"
        self.assertEqual(self.check("mixed-08", answer + "\n\n본문은 확인하지 못했습니다."), [])
        for extra in ("\n[제목] 처음 배우는 주말 공방 수업", "\n다른 제목: 초보자용 주말 공방 수업", "\n편집 메모: 날짜가 없습니다."):
            self.assertTrue(self.check("mixed-08", answer + extra), extra)


class PromiseTests(unittest.TestCase):
    """What a reader of the results relies on."""

    @classmethod
    def setUpClass(cls):
        cls.cases, cls.root = ev.load_rows(ev.CASES), ev.CASES.parent.parent

    def test_requests_and_review_questions_are_unchanged(self):
        text = "\n".join("\x1f".join(case[field] for field in ("id", "prompt", "review")) for case in self.cases.values())
        self.assertEqual(hashlib.sha256(text.encode("utf-8")).hexdigest(),
                         "f42992aeeb04866c66ca0ef99c8a309fe80700b420a9a00b3ea52b52805d7f9d")

    def test_saved_trial_still_passes(self):
        answers = ev.load_rows(self.root / "evals" / "trial-v0.3.0.jsonl", self.cases)
        flagged = {row["id"]: row["issues"] for row in ev.evaluate(self.cases, answers)["results"] if row["status"] != "passed"}
        self.assertEqual(flagged, {})

    def test_rules_use_known_fields_and_requested_items(self):
        known = {"id", "prompt", "review", "required", "affirm", "forbidden", "sections", "format", "guards", "disclosure",
                 "ratios", "change", "counts", "pairs", "given", "refuse"}
        for key, case in self.cases.items():
            with self.subTest(key=key):
                self.assertLessEqual(set(case), known)
                self.assertIn(case.get("format"), (None, "한줄", "한문장", "순서", "표", "관측표"))
                self.assertLessEqual(set(case.get("guards", [])), {"disclose", "unverified", "review"})
                self.assertEqual("disclose" in case.get("guards", []), "disclosure" in case)
                for group in case["required"] + case.get("affirm", []) + case["forbidden"]:
                    only = re.match(r"\[([^\]]+)\]", group)
                    self.assertLessEqual(set(only[1].split("·") if only else []), set(case.get("sections", [])))
                    self.assertTrue(all(part.strip() for option in group.split("|") for part in option.split("*")), group)

    def test_report_keeps_its_keys_and_never_shows_the_answer(self):
        report = ev.evaluate(self.cases, {"edit-01": {"response": "비밀 문장입니다."}})
        self.assertEqual(set(report), {"summary", "results"})
        self.assertEqual(set(report["summary"]), {"total", "passed", "flagged", "missing", "examples", "review"})
        self.assertEqual({tuple(row) for row in report["results"]}, {("id", "status", "issues", "review")})
        self.assertNotIn("비밀", json.dumps(report, ensure_ascii=False))

    def test_text_report_and_help_say_what_a_pass_means(self):
        sample = str(self.root / "examples" / "responses.sample.jsonl")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ev.main(["--responses", sample, "--id", "write-01", "--id", "edit-01"]), 0)
        self.assertIn("사실과 문장이 맞다는 뜻은 아니니", out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as stop:
            ev.main(["--help"])
        self.assertEqual(stop.exception.code, 0)
        self.assertIn("사실과문장이맞다는뜻은아니니", "".join(out.getvalue().split()))
        self.assertIn("".join(ev.MEASURED.split()), "".join(out.getvalue().split()))

    def test_a_console_without_korean_shows_escapes(self):
        for encoding in ("ascii", "cp1252"):
            for arguments in (["--help"], ["--list"], ["--id", "edit-01", "--responses", str(self.root / "examples" / "responses.sample.jsonl")]):
                with self.subTest(encoding=encoding, arguments=arguments):
                    raw = io.BytesIO()
                    with contextlib.redirect_stdout(io.TextIOWrapper(raw, encoding=encoding)) as out:
                        try:
                            code = ev.main(arguments)
                        except SystemExit as stop:
                            code = stop.code
                        out.flush()
                    self.assertEqual(code, 0)
                    self.assertIn(rb"\u", raw.getvalue())

    def test_help_and_document_give_the_same_measurement(self):
        document = (self.root / "docs" / "evaluation.md").read_text(encoding="utf-8")
        counts = re.findall(r"\d+건 중 \d+건", ev.MEASURED)
        self.assertEqual(len(counts), 3)
        for count in counts:
            self.assertIn(count, document)
        self.assertNotIn("~", document)  # GitHub strikes out the text between two of them

    def test_odd_input_is_reported_and_does_not_crash(self):
        for answer in ("9" * 5000 + "/3 = 1%", "0/0 = 0/0", "5 ÷ (3 − 9) = 1%", "1/0 = 3.123456789012345678%", "|" * 50, "[제목]", "[[제목]]\n[", "٣/٤"):
            for key in ("geo-01", "seo-10", "write-04", "write-06", "mixed-10"):
                self.assertTrue(self.check_one(key, answer))

    def check_one(self, key, answer):
        return ev.check(self.cases[key], answer)
