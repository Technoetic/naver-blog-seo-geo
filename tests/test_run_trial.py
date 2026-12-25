"""scripts/run_trial.py asks real AIs, so these tests put a small fake one in their place."""
import contextlib
import io
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_trial as trial

GOOD, PLAIN = "소금 두 숟갈", "소금 약간"


def pick(a, b, winner):
    scores = [{name: score for name in trial.QUESTIONS} for score in (a, b)]
    return json.dumps({"A": scores[0], "B": scores[1], "winner": winner, "why": "양이 나온다"}, ensure_ascii=False)


class FakeAI:
    """Writes a better answer when it is given a skill. As a judge it knows the better answer by its words."""

    def __init__(self, broken=()):
        self.asked, self.broken = [], broken

    def __call__(self, command, prompt, seconds):
        self.asked.append((command, prompt))
        if any(words in prompt for words in self.broken):
            raise OSError("모델이 답하지 않음")
        if command == "write":
            return GOOD if "<skill" in prompt else PLAIN
        first = prompt.index(GOOD) < prompt.index(PLAIN)
        if "right|minor|wrong" in prompt:
            verdicts = [{"verdict": verdict, "why": "양이 없다"} for verdict in ("right", "wrong")]
            return "판정: " + json.dumps(dict(zip("AB" if first else "BA", verdicts)), ensure_ascii=False)
        return pick(5, 4, "A") if first else pick(4, 5, "B")


class RunTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.out = self.base / "out"
        pause = patch.object(trial, "PAUSE", 0)
        pause.start()
        self.addCleanup(pause.stop)
        self.requests = self.save("requests.jsonl", [{"id": f"a{n}", "kind": "새 글" if n < 4 else "숫자", "request": f"김치 담그기 {n}"} for n in range(6)])

    def save(self, name, rows):
        path = self.base / name
        path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
        return path

    def run_tool(self, ai, *options):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(trial, "ask", ai), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = trial.main([str(self.out), "--answer", "write", "--judge", "read", "--requests", str(self.requests), *map(str, options)])
        return code, out.getvalue(), err.getvalue()

    def test_every_pair_is_judged_in_both_orders_without_names(self):
        ai = FakeAI()
        code, report, _ = self.run_tool(ai)
        self.assertEqual(code, 0)
        written, judged = ([prompt for command, prompt in ai.asked if command == name] for name in ("write", "read"))
        self.assertEqual((len(written), len(judged)), (6 * 2 * 2, 6 * 2 * 2))
        self.assertEqual(sum(prompt.index(GOOD) < prompt.index(PLAIN) for prompt in judged), 12)
        for prompt in judged:
            self.assertNotRegex(prompt, "스킬|skill|without")
        for line in ("부탁 6건, 판정 24번", "고른 비율: 새 본문 100%, 스킬 없음 0%, 비슷 0%", "  종합: +1.00 (+1.00 ~ +1.00)", "  종합, 숫자 2건: +1.00 (+1.00 ~ +1.00)"):
            self.assertIn(line, report.splitlines())
        self.assertIn("30건보다 적으면", report)

    def test_a_stopped_run_goes_on(self):
        self.run_tool(FakeAI())
        log = self.out / "judgements.jsonl"
        lines = log.read_text(encoding="utf-8").splitlines(keepends=True)
        log.write_text("".join(lines[:20]) + lines[20][:30], encoding="utf-8")  # The computer stopped while writing.
        ai = FakeAI()
        code, report, _ = self.run_tool(ai)
        self.assertEqual((code, len(ai.asked)), (0, 4))
        self.assertIn("판정 24번", report)
        self.assertEqual(self.run_tool(ai)[1], report)
        self.assertEqual(len(ai.asked), 4)

    def test_a_line_that_ends_inside_a_letter(self):
        report = self.run_tool(FakeAI())[1]
        for name in ("answers.jsonl", "judgements.jsonl"):
            log = self.out / name
            data = log.read_bytes().rstrip(b"\n")
            letter = max(at for at, byte in enumerate(data) if byte >= 0xe0)  # The first of the three bytes of the last Korean letter.
            log.write_bytes(data[:letter + 1])
            ai = FakeAI()
            with self.subTest(file=name):
                self.assertEqual(self.run_tool(ai)[:2], (0, report))
                self.assertEqual(len(ai.asked), 1)

    def test_a_command_that_never_works_is_given_up_early(self):
        """Without this, a missing login costs three calls for each of 1,200 answers before anybody hears of it."""
        for options, calls in (((), 12), (("--workers", 1), 6)):
            with self.subTest(options=options):
                ai = FakeAI(broken=["김치"])
                code, report, problems = self.run_tool(ai, *options)
                self.assertEqual((code, report), (1, ""))
                self.assertLessEqual(len(ai.asked), calls)
                self.assertIn("답 24개를 받지 못했습니다. 연달아", problems)
                self.assertIn("로그인", problems)
                self.assertIn("with: OSError 모델이 답하지 않음", problems)
                self.assertNotRegex(problems, r"답 \d+/24")
        self.assertEqual(self.run_tool(FakeAI())[0], 0)

    def test_an_interrupted_run_asks_nothing_more(self):
        class Slow(FakeAI):
            def __call__(self, *given):
                time.sleep(0.3)
                return super().__call__(*given)

        for broken in ((), ["김치"]):
            with self.subTest(broken=broken), patch.object(trial, "wait", side_effect=KeyboardInterrupt):
                ai = Slow(broken)
                code, report, problems = self.run_tool(ai, "--workers", 2)
            self.assertEqual((code, report), (1, ""))
            self.assertLessEqual(len(ai.asked), 2)
            self.assertIn("묻고 있던 것까지만", problems)
            self.assertIn("이어서 합니다", problems)
        self.assertEqual(self.run_tool(FakeAI())[0], 0)

    def test_one_run_at_a_time_in_a_folder(self):
        self.out.mkdir()
        with trial.alone(self.out):
            ai = FakeAI()
            code, report, problems = self.run_tool(ai)
        self.assertEqual((code, report, ai.asked), (1, "", []))
        self.assertIn("다른 시험이 돌고 있습니다", problems)
        self.assertEqual(self.run_tool(FakeAI())[0], 0)

    def test_no_score_before_everything_is_there(self):
        # Six failures stay under the limit of eight in a row, whatever the order in which the threads run.
        code, report, problems = self.run_tool(FakeAI(broken=["김치 담그기 3"]), "--draws", 1)
        self.assertEqual((code, report), (1, ""))
        self.assertIn("답 10/12, 실패 2", problems.splitlines())
        self.assertIn("답 2개를 받지 못했습니다. 같은 명령을", problems)
        self.assertIn("a3/1/with: OSError 모델이 답하지 않음", problems)
        self.assertNotRegex(problems, r"[+−-]\d|판정 \d+/")
        self.assertEqual(self.run_tool(FakeAI(), "--draws", 1)[0], 0)

    def test_results_of_other_conditions_are_not_mixed(self):
        self.run_tool(FakeAI())
        other = self.base / "other.md"
        other.write_text("다른 본문", encoding="utf-8")
        for options in (("--skill", other), ("--against", other), ("--limit", 3), ("--draws", 1), ("--judge", "second")):
            with self.subTest(options=options):
                ai = FakeAI()
                code, report, problems = self.run_tool(ai, *options)
                self.assertEqual((code, report, ai.asked), (1, "", []))
                self.assertIn("새 폴더 이름", problems)
        self.assertNotIn("write", (self.out / "setup.json").read_text(encoding="utf-8").replace('"answer"', ""))

    def test_two_texts_against_each_other(self):
        old = self.base / "old.md"
        old.write_text("옛 본문", encoding="utf-8")
        ai = FakeAI()
        with patch.object(trial, "SKILL", "{skill}"):  # The fake AI writes the same plain answer for both texts.
            code, _, problems = self.run_tool(ai, "--against", old, "--draws", 1)
        self.assertEqual(sum("옛 본문" in prompt for _, prompt in ai.asked), 6)
        self.assertEqual(code, 1)  # It finds no better answer and gives up: no judgement, no score.
        self.assertIn("판정 12개를 받지 못했습니다. 연달아", problems)

    def test_requests_with_a_question_for_review_are_right_or_wrong(self):
        self.requests = self.save("cases.jsonl", [{"id": f"c{n}", "prompt": f"김치 {n}", "review": f"양이 있는가 {n}?"} for n in range(3)])
        ai = FakeAI()
        code, report, _ = self.run_tool(ai, "--judge", "second")
        self.assertEqual(code, 0)
        self.assertEqual(len(ai.asked), 3 * 2 + 3 * 2 * 2)
        self.assertIn("새 본문: 모두 맞음 3건, 모두 틀림 0건", report)
        self.assertIn("스킬 없음: 모두 맞음 0건, 모두 틀림 3건", report)

    def test_a_reply_in_another_shape_is_no_judgement(self):
        good = json.loads(pick(5, 4, "A"))
        self.assertEqual(trial.read_pick("앞말 " + json.dumps(good) + " 뒷말")[1]["winner"], "A")
        for change in ({"winner": "with"}, {"A": {}}, {"B": {**good["B"], "overall": 6}}, {"B": {**good["B"], "truth": "4"}}):
            with self.subTest(change=change), self.assertRaises((ValueError, KeyError, TypeError)):
                trial.read_pick(json.dumps({**good, **change}))
        for reply in ('{"A": {"verdict": "ok"}, "B": {"verdict": "right"}}', '{"A": {"verdict": "right"}}', "모르겠습니다"):
            with self.subTest(reply=reply), self.assertRaises((ValueError, KeyError, TypeError)):
                trial.read_check(reply)

    def test_the_published_requests(self):
        for name, test in (("trial-v0.5.0.jsonl", 1), ("trial-v0.4.0.jsonl", 3)):
            with self.subTest(file=name):
                path = ROOT / "evals" / name
                rows, short = trial.read_requests(path, test, None), trial.read_requests(path, test, 10)
                self.assertEqual(len(rows), 300)
                self.assertEqual({row["kind"] for row in short}, {row["kind"] for row in rows})
                self.assertEqual(short, trial.read_requests(path, test, 10))
        self.assertEqual(len(trial.read_requests(ROOT / "evals" / "trial-v0.5.0.jsonl", None, None)), 400)
        self.assertEqual(len(trial.read_requests(ROOT / "evals" / "cases.jsonl", None, 1000)), 60)
        self.assertTrue(all("review" in row for row in trial.read_requests(ROOT / "evals" / "cases.jsonl", None, None)))
        with self.assertRaises(trial.TrialError):
            trial.read_requests(ROOT / "evals" / "trial-v0.4.0.jsonl", None, None)  # The three tests use the same ids.

    def test_the_default_is_the_newest_trial(self):
        """Without a file of requests the tool takes the 300 mixed ones of the last trial, as its help says."""
        ai, out = FakeAI(), io.StringIO()
        with patch.object(trial, "ask", ai), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = trial.main([str(self.out), "--answer", "write", "--judge", "read", "--limit", "4", "--draws", "1"])
        self.assertEqual((code, len(ai.asked)), (0, 4 * 2 + 4 * 2))
        self.assertIn("부탁 4건, 판정 8번", out.getvalue().splitlines())
        newest = max((ROOT / "evals").glob("trial-v*.jsonl"), key=lambda path: [int(part) for part in re.findall(r"\d+", path.name)])
        wanted = [row["request"] for row in trial.read_requests(newest.with_name(re.match(r"trial-v\d+\.\d+\.\d+", newest.name)[0] + ".jsonl"), 1, 4)]
        for request in wanted:
            self.assertEqual(sum(request in prompt for _, prompt in ai.asked), 4)

    def test_the_interval_is_the_one_of_the_record(self):
        for name, test, printed in (("trial-v0.5.0.jsonl", 1, "+0.08 (+0.03 ~ +0.13)"), ("trial-v0.4.0.jsonl", 3, "+0.10 (+0.04 ~ +0.15)")):
            with (ROOT / "evals" / name).open(encoding="utf-8") as lines:
                rows = [row for row in map(json.loads, lines) if row["test"] == test]
            self.assertEqual(trial.gap([row["with"]["overall"] - row["without"]["overall"] for row in rows]), printed)

    def test_a_file_of_requests_with_a_mistake(self):
        path = self.base / "mine.jsonl"
        good = '{"id": "a", "request": "김치"}\n'
        path.write_bytes(b"\xef\xbb\xbf" + (good + "\n" + good.replace('"a"', "2")).encode())  # Some editors put a mark in front.
        self.assertEqual([row["id"] for row in trial.read_requests(path, None, None)], ["a", 2])
        for bad in ('{"request": "김치"}', '{"id": "b"}', "[1]", '"김치"', "김치", '{"id": ["b"], "request": "김치"}', '{"id": "b", "request": 3}',
                    '{"id": "b", "prompt": "김치", "review": null}'):
            path.write_text(good + "\n" + bad, encoding="utf-8")
            with self.subTest(bad=bad), self.assertRaisesRegex(trial.TrialError, "mine.jsonl의 3번째 줄"):
                trial.read_requests(path, None, None)
        for text in ("", good + good):
            path.write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaisesRegex(trial.TrialError, "같은 id가 두 번"):
                trial.read_requests(path, None, None)
        path.write_bytes(good.encode("cp949"))
        for read in (lambda: trial.read_requests(path, None, None), lambda: trial.read_text(path)):
            with self.assertRaisesRegex(trial.TrialError, "UTF-8로 저장"):
                read()


class DocumentTest(unittest.TestCase):
    def test_the_documents_show_what_the_ais_are_given(self):
        shown = {name: re.findall(r"^```text\n(.*?)\n```$", (ROOT / "docs" / name).read_text(encoding="utf-8"), re.M | re.S)
                 for name in ("trial-v0.4.0.md", "evaluation.md")}
        given = {"request": "(부탁)", "review": "(확인할 점)", "a": "(답 A)", "b": "(답 B)"}
        self.assertIn(trial.answer_prompt("(부탁)", "(스킬 본문 전체)"), shown["trial-v0.4.0.md"])
        self.assertIn(trial.PICK.format(**given), shown["trial-v0.4.0.md"])
        self.assertIn(trial.CHECK.format(**given), shown["evaluation.md"])


class CommandTest(unittest.TestCase):
    """Real processes, because every system starts and stops them in its own way."""

    def command(self, code):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "fake.py"
        path.write_text("import subprocess, sys, time\n" + code, encoding="utf-8")
        return subprocess.list2cmdline([sys.executable, str(path)]) if sys.platform == "win32" else f"'{sys.executable}' '{path}'"

    def test_text_goes_in_and_comes_out_unchanged(self):
        text = "여러 줄\n\"따옴표\" 'a' $HOME %PATH% `x` 😀\n" * 2000
        echo = self.command("import os\ntext = sys.stdin.buffer.read()\nassert not os.listdir()\nsys.stdout.buffer.write(text)")
        self.assertEqual(trial.ask(echo, text, 60), text.strip())

    def test_failures_say_why(self):
        for code, words in (("sys.exit('로그인이 필요합니다')", "로그인이 필요합니다"), ("", "답이 비어 있습니다"), ("sys.stdout.buffer.write('한글'.encode('cp949'))", "UTF-8")):
            with self.subTest(words=words), self.assertRaisesRegex(OSError, words):
                trial.ask(self.command(code), "부탁", 60)

    def test_the_time_limit_ends_the_whole_command(self):
        slow = self.command("subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\ntime.sleep(60)")
        start = time.monotonic()
        with self.assertRaisesRegex(OSError, "2초 안에 답이 없었습니다"):
            trial.ask(slow, "부탁", 2)
        self.assertLess(time.monotonic() - start, 40)


if __name__ == "__main__":
    unittest.main()
