"""Offline regression tests using only synthetic observations."""
import ast
import csv
from contextlib import redirect_stdout, redirect_stderr
from fractions import Fraction
import io
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import measure

SAMPLE = ROOT / "examples" / "observations.csv"
FORM = ROOT / "examples" / "record-form.csv"
PAGE = ROOT / "docs" / "measurement.md"
TARGET = "https://blog.naver.com/example_herb/123"
MOBILE = "https://m.blog.naver.com/Example_Herb/123/?x=1#note"
POSTVIEW = "http://blog.naver.com/PostView.naver?blogId=example_herb&logNo=123"
OTHER = "https://example.org/herb"
SHORT = "https://naver.me/abcd1234"
# One good row with the English names of v0.3.0.
ROW = dict(target_url=TARGET, period="before", service="서비스", question="질문, 하나",
           device="mobile", login="out", status="ok", shown="1", source_urls=TARGET)
# The record table that the skill hands out, and one check in it: an answer without the post.
HEADER = ["일시", "글 주소", "기간", "서비스", "질문", "기기", "로그인", "정상·실패", "답변 표시", "출처 주소", "내용 일치"]
CHECK = dict(zip(HEADER, ["", TARGET, "전", "AI 브리핑", "질문 하나", "모바일", "로그아웃", "정상", "예", "", ""]))
CITED = {"출처 주소": TARGET}
AFTER = {"기간": "후"}
SILENT = {"답변 표시": "아니오"}
FAILED = {"정상·실패": "실패", "답변 표시": ""}


def table(header, rows, mark=","):
    stream = io.StringIO()
    csv.writer(stream, delimiter=mark).writerows([header, *rows])
    return stream.getvalue()


def groups(*changes):
    """Count rows that differ from ROW and return the groups of --json."""
    columns = list(ROW) + [k for k in ("observed_at", "match") if any(k in c for c in changes)]
    rows = [[{**ROW, **change}.get(name, "") for name in columns] for change in changes]
    return measure.ledger(io.StringIO(table(columns, rows)))["groups"]


def korean(*changes, drop=()):
    """Write rows that differ from CHECK. New names become extra columns."""
    header = [name for name in dict.fromkeys([*HEADER, *(n for c in changes for n in c)]) if name not in drop]
    return table(header, [[{**CHECK, **change}.get(name, "") for name in header] for change in changes])


def record(*changes, drop=()):
    return measure.ledger(io.StringIO(korean(*changes, drop=drop)))


def only_post(*changes):
    (post,) = record(*changes)["posts"]
    return post


def numbers(result):
    return tuple(result[name] for name in ("attempts", "failures", "valid", "shown", "cited"))


def run_cli(*args):
    with redirect_stdout(io.StringIO()) as output:
        if measure.main(list(args)) != 0:
            raise AssertionError("unexpected CLI failure")
    return output.getvalue()


def fail_cli(*args):
    """Return the message of a command that has to end with code 2 and without a traceback."""
    with redirect_stderr(io.StringIO()) as error, redirect_stdout(io.StringIO()) as output:
        try:
            measure.main(list(args))
        except SystemExit as stop:
            if stop.code == 2 and not output.getvalue() and "Traceback" not in error.getvalue():
                return error.getvalue()
    raise AssertionError(f"no clean input error: {args}")


class FileCase(unittest.TestCase):
    """Work in an empty folder so that commands can use short file names."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)

    def save(self, data, name="기록.csv"):
        Path(name).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return name

    def show(self, *changes, drop=()):
        return run_cli(self.save(korean(*changes, drop=drop)))


class CountTests(unittest.TestCase):
    def test_geo_counts(self):
        report = json.loads(run_cli("--attempts", "10", "--failures", "2", "--shown", "5",
                                    "--cited", "2", "--json"))
        self.assertEqual(report["mode"], "geo")
        self.assertEqual(report["failure_rate"], dict(numerator=2, denominator=10, percent=20))
        self.assertEqual(report["valid_rate"], dict(numerator=2, denominator=8, percent=25))
        self.assertEqual(report["shown_rate"], dict(numerator=2, denominator=5, percent=40))

    def test_zero_denominators_are_not_zero_rates(self):
        for n in (0, 10):
            report = measure.geo(n, n, 0, 0)
            self.assertIsNone(report["valid_rate"]["percent"])
            self.assertIsNone(report["shown_rate"]["percent"])
            self.assertIsNone(report["one_check_pp"])
        report = measure.geo(10, 0, 0, 0)
        self.assertEqual(report["valid_rate"]["percent"], 0)
        self.assertIsNone(report["shown_rate"]["percent"])
        self.assertIn("산출 불가", run_cli("--visits", "0", "--impressions", "0"))

    def test_seo(self):
        self.assertIn("12/100 = 12%", run_cli("--impressions", "100", "--visits", "12"))
        self.assertIsNone(measure.seo(0, 0)["visit_rate"]["percent"])
        with self.assertRaises(ValueError):
            measure.seo(0, 1)

    def test_invalid_counts(self):
        for counts in [(1, 2, 0, 0), (5, 3, 3, 1), (5, 0, 2, 3), (5, 0, 2, -1),
                       (1, -1, 0, 0), (2, 1.5, 0, 0), (1, False, 0, 0)]:
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                measure.geo(*counts)

    def test_a_half_is_rounded_as_excel_rounds_it(self):
        for cited, valid, percent in ((1, 32, 3.13), (5, 32, 15.63), (1, 160, 0.63), (2, 3, 66.67), (1, 3, 33.33)):
            with self.subTest(cited=cited, valid=valid):
                self.assertEqual(measure.geo(valid, 0, cited, cited)["valid_rate"]["percent"], percent)
        # The same half as a loss of percentage points.
        self.assertEqual(measure._changes(measure.geo(32, 0, 1, 1), measure.geo(32, 0, 1, 0))["valid"], -3.13)

    def test_a_rare_citation_does_not_look_like_zero(self):
        self.assertIn("1/100000 = 0.01%보다 작음", run_cli("--impressions", "100000", "--visits", "1"))
        self.assertIn("0/100000 = 0%", run_cli("--impressions", "100000", "--visits", "0"))

    def test_small_records_say_what_one_check_moves(self):
        for valid, step in ((1, 100), (8, 12.5), (29, 3.45), (30, None), (300, None)):
            with self.subTest(valid=valid):
                self.assertEqual(measure.geo(valid + 2, 2, 0, 0)["one_check_pp"], step)
        few = run_cli("--attempts", "31", "--failures", "2", "--shown", "5", "--cited", "2")
        enough = run_cli("--attempts", "32", "--failures", "2", "--shown", "5", "--cited", "2")
        self.assertIn("30회보다 적어", few)
        self.assertIn("움직이는 폭: 3.45%p", few)
        self.assertNotIn("움직이는 폭", enough)


class CommandLineTests(FileCase):
    def test_invalid_cli_fails_cleanly(self):
        sample = str(SAMPLE)
        for args in [[], ["--attempts", "3"], ["--impressions", "0", "--visits", "1"],
                     ["--impressions", "1", "--visits", "1", "--cited", "0"],
                     ["--csv", sample, "--visits", "0"], [sample, "--visits", "0"], [sample, "--csv", sample],
                     ["--csv", str(SAMPLE.parent)], [str(SAMPLE.parent)], ["없는파일.csv"], [sample, sample],
                     ["--attempts", "ten"], ["--attempts", "-1"], ["--visits"], ["--wrong"],
                     ["--impression", "1", "--visit", "1"]]:
            with self.subTest(args=args):
                message = fail_cli(*args)
                self.assertRegex(message, "[가-힣]")
                self.assertNotIn("usage", message)

    def test_messages_name_what_is_missing(self):
        self.assertIn(measure.START + " 기록.csv", fail_cli())
        self.assertIn("'없는파일.csv' 파일을 찾지 못했습니다", fail_cli("없는파일.csv"))
        message = fail_cli("--attempts", "10", "--shown", "5")
        self.assertIn("--failures, --cited", message)
        self.assertIn("노출 수보다 많습니다", fail_cli("--impressions", "1", "--visits", "2"))

    def test_the_file_can_stand_alone_or_behind_csv(self):
        name = self.save(korean(CITED), "내 기록.csv")
        self.assertEqual(run_cli(name), run_cli("--csv", name))
        self.assertEqual(json.loads(run_cli("--json", name)), json.loads(run_cli("--csv", name, "--json")))
        self.assertIn("1/1 = 100%", run_cli(name))

    def test_the_shown_command_starts_python_here(self):
        for system, launcher, name in (("nt", "C:/Windows/py.exe", "py -3"), ("nt", None, "python"),
                                       ("posix", None, "python3"), ("posix", "/usr/bin/py", "python3")):
            with self.subTest(system=system, launcher=launcher), mock.patch.object(measure.os, "name", system), \
                    mock.patch.object(measure.shutil, "which", return_value=launcher):
                self.assertEqual(measure.python_name(), name)
        self.assertEqual(measure.START, measure.python_name() + " measure.py")

    def test_help_is_korean(self):
        with redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit) as stop:
            measure.main(["--help"])
        self.assertEqual(stop.exception.code, 0)
        self.assertIn(measure.START + " 기록.csv", output.getvalue())
        self.assertNotIn("show this help", output.getvalue())

    def test_json_keeps_groups_and_adds_the_rest(self):
        report = json.loads(run_cli("--json", self.save(korean(CITED, {**AFTER, "출처 주소": SHORT}))))
        self.assertEqual(set(report), {"mode", "groups", "posts", "warnings", "notes", "notice"})
        (group,), (post,) = report["groups"], report["posts"]
        self.assertLessEqual({"target_url", "service", "question", "device", "login", "before", "after",
                              "change_pp"}, set(group))
        self.assertEqual([group[name] for name in ("target_url", "question", "device", "login")],
                         [TARGET, "질문 하나", "mobile", "out"])
        self.assertEqual(numbers(group["before"]), (1, 0, 1, 1, 1))
        self.assertEqual(group["change_pp"], dict(valid=-100, shown=-100))
        self.assertEqual(post["unread_addresses"], 1)
        self.assertEqual(report["warnings"][0]["rows"], [3])

    def test_both_rates_have_one_name_and_one_order(self):
        name = self.save(korean({**CITED, "기간": ""}))
        for text in (run_cli(name), run_cli("--attempts", "1", "--failures", "0", "--shown", "1", "--cited", "1")):
            shown = text.index("AI 답변이 나왔을 때 내 글이 걸린 비율(표시 기준): 1/1 = 100%")
            valid = text.index("확인할 때마다 내 글이 걸린 비율(유효 기준): 1/1 = 100%")
            self.assertLess(shown, valid)
        # The guide has to use the same two names.
        page = PAGE.read_text(encoding="utf-8")
        self.assertIn(measure.SHOWN_RATE, page)
        self.assertIn(measure.VALID_RATE, page)


class Console(io.BytesIO):
    def isatty(self):
        return True


class OutputTests(FileCase):
    """Old consoles cannot show Korean. The tool must neither stop there nor write unreadable files."""

    def print_as(self, encoding, *args, raw=None, error=False, wanted=None):
        raw = io.BytesIO() if raw is None else raw
        stream = io.TextIOWrapper(raw, encoding=encoding)
        with mock.patch.dict(os.environ), (redirect_stderr if error else redirect_stdout)(stream):
            os.environ.pop("PYTHONIOENCODING", None)
            if wanted:
                os.environ["PYTHONIOENCODING"] = wanted
            try:
                measure.main(list(args))
            except SystemExit:
                pass
        stream.flush()
        return raw.getvalue()

    def setUp(self):
        super().setUp()
        self.name = self.save(korean({**CITED, "질문": "허브 질문 🌿"}))
        self.text = run_cli(self.name)

    def test_consoles_without_korean_show_escapes(self):
        for encoding in ("ascii", "cp1252", "latin-1"):
            with self.subTest(encoding=encoding):
                text = self.print_as(encoding, self.name, raw=Console()).decode(encoding)
                self.assertIn("\\uae00", text)
                self.assertIn("1/1 = 100%", text)
                self.assertIn("\\uae30", self.print_as(encoding, raw=Console(), error=True).decode(encoding))

    def test_redirected_output_is_readable(self):
        for encoding in ("ascii", "cp1252", "latin-1", "utf-8"):
            with self.subTest(encoding=encoding):
                self.assertEqual(self.print_as(encoding, self.name).decode("utf-8").replace("\r\n", "\n"), self.text)
                self.assertIn("기록 파일", self.print_as(encoding, error=True).decode("utf-8"))

    def test_korean_windows_keeps_its_own_encoding(self):
        for raw in (io.BytesIO(), Console()):
            text = self.print_as("cp949", self.name, raw=raw).decode("cp949").replace("\r\n", "\n")
            self.assertEqual(text, self.text.replace("🌿", "\\U0001f33f"))

    def test_an_encoding_that_the_user_chose_stays(self):
        self.assertIn(b"\\uae00", self.print_as("ascii", self.name, wanted="ascii"))

    def test_json_stays_valid_where_a_character_is_missing(self):
        for encoding in ("cp949", "ascii", "cp1252", "utf-8"):
            for raw in (io.BytesIO(), Console()):
                with self.subTest(encoding=encoding, terminal=raw.isatty()):
                    data = self.print_as(encoding, self.name, "--json", raw=raw)
                    report = json.loads(data.decode("utf-8"))
                    self.assertEqual(report["groups"][0]["question"], "허브 질문 🌿")

    def test_a_real_process_reads_a_korean_file_name(self):
        env = {name: value for name, value in os.environ.items() if name not in ("PYTHONIOENCODING", "PYTHONUTF8")}
        done = subprocess.run([sys.executable, str(ROOT / "measure.py"), self.name], env=env,
                              capture_output=True, timeout=120)
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertTrue(any("확인할 때마다 내 글이 걸린 비율(유효 기준): 전 1/1 = 100%" in done.stdout.decode(encoding, "replace")
                            for encoding in ("utf-8", "cp949")), done.stdout)


class AddressTests(FileCase):
    SAME = [
        TARGET, MOBILE, POSTVIEW, POSTVIEW.replace(".naver?", ".nhn?"),
        "https://m.blog.naver.com/PostView.naver?logNo=123&blogId=Example_Herb&proxyReferer=x",
        "https://m.blog.naver.com/PostView.nhn?blogId=example_herb&logNo=123#top",
        "https://blog.naver.com/PostView.naver?blogId=example_herb&amp;logNo=123",
        "https://blog.naver.com/PostList.naver?blogId=example_herb&logNo=123&categoryNo=0",
        "https://m.blog.naver.com/PostList.nhn?blogId=example_herb&logNo=123",
        "https://blog.naver.com/example_herb?Redirect=Log&logNo=123",
        "https://m.blog.naver.com/EXAMPLE_HERB?redirect=log&logNo=123",
        "blog.naver.com/example_herb/123", "m.blog.naver.com/example_herb/123?x=1",
        "HTTPS://BLOG.NAVER.COM/Example_Herb/123", "https://blog.naver.com:443/example_herb/123/",
        "https://blog.naver.com/%65xample_herb/123", "https://blog.naver.com/example_herb%2F123",
        "https://blog.naver.com/PostView.naver%3FblogId=example_herb%26logNo=123",
        "https://blog.naver.com/example_herb/123?q=%ED%97%88%EB%B8%8C#%EA%B0%80",
    ]
    OTHERS = [
        OTHER, TARGET + "4", TARGET.replace("example_", "other_"), "https://blog.naver.com/other_herb",
        TARGET.replace(".com/", ".com.example.org/"), "https://notblog.naver.com/example_herb/123",
        "https://news.naver.com/article/123", "https://cafe.naver.com/example_herb/123",
        "https://in.naver.com.example.org/x", "https://example.org/?q=naver.me", POSTVIEW + "4",
        "https://search.naver.com/search.naver?query=herb", "https://www.google.com/search?q=url",
        "https://cr.naver.com/r?u=https%3A%2F%2Fblog.naver.com%2Fother_herb%2F9",
        "https://example.org/blog.naver.com/other_herb/9", "https://example.org/a,b.example.org/c",
        "https://example.org/?q=blog.naver.com", "https://example.org/about.co/x", "https://search.app.example.org/x",
        # The address names a post, and it is another one.
        f"https://example.org/go?to={TARGET}4", f"{TARGET}4?ref={TARGET}", f"{TARGET}4?Redirect=Log&logNo=123",
    ]
    UNREAD = {
        "짧은 주소": [SHORT, "naver.me/abcd1234", "http://me2.do/x", "https://bit.ly/x", "https://share.google/x",
                  "https://goo.gl/x", "https://g.co/kgs/x", "https://buly.kr/x", "https://search.app/x", "https://kko.to/x"],
        "인플루언서 홈": ["https://in.naver.com/example_herb", "https://in.naver.com/x/contents/internal/1",
                    "https://m.in.naver.com/example_herb"],
        "중간 주소": ["https://ader.naver.com/v1/abcd", "https://cr.shopping.naver.com/adcr.naver?x=1",
                  "https://cr.naver.com/r?u=https%253A%252F%252Fblog.naver.com%252Fexample_herb%252F123",
                  "https://link.naver.com/bridge?x=1", "https://m.search.naver.com/p/crd/rd?x=1",
                  "https://openapi.naver.com/l?x", "https://www.google.co.kr/url?q=x"],
        "글 번호": ["https://blog.naver.com/example_herb", "https://m.blog.naver.com/example_herb?tab=1",
                 "https://blog.naver.com/PostList.naver?blogId=example_herb", "https://blog.naver.com/",
                 "https://blog.naver.com/example_herb/abc", "https://blog.naver.com/PostView.naver?logNo=123",
                 POSTVIEW + "&logNo=124", "https://blog.naver.com/example_herb/0",
                 "https://example-herb.blog.me/123"],
        "다른 주소 안에": ["https://example.org/?url=https%3A%2F%2Fblog.naver.com%2Fexample_herb%2F123",
                     "https://example.org/" + TARGET, "example.org/share?u=" + TARGET,
                     f"https://example.org/?a={TARGET}&b={TARGET}4", "https://" + TARGET,
                     "https://example.org/a/blog.naver.com/example_herb/123",
                     "https://www.google.com/amp/s/m.blog.naver.com/example_herb/123",
                     "https://example.org/#" + TARGET, "https://example.org/?" + TARGET,
                     "https://example.org/share?u=" + SHORT, "https://example.org/?q=a+" + TARGET,
                     *(f"https://example.org/?q=a%{mark}" + TARGET for mark in ("09", "0A", "20", "23", "26", "2B", "2c", "2F", "3D", "3f")),
                     "https://blog.naver.com/openapi/share?url=" + TARGET],
        "올바르지 않습니다": ["https://x@blog.naver.com/example_herb/123", "https://blog.naver.com:99999/example_herb/123",
                      "https://[blog.naver.com/example_herb/123"],
    }

    def test_every_form_of_the_address_is_the_same_post(self):
        for link in self.SAME:
            with self.subTest(link=link):
                self.assertEqual(measure.locate(link), ("example_herb", "123", None))
                report = record({"출처 주소": link}, {"글 주소": link, "출처 주소": TARGET, "질문": "둘"})
                (post,) = report["posts"]
                self.assertEqual((post["target_url"], post["before"]["cited"]), (TARGET, 2))
                self.assertEqual(report["warnings"], [])

    def test_other_sites_and_other_posts_need_no_warning(self):
        for link in self.OTHERS:
            with self.subTest(link=link):
                report = record({"출처 주소": link})
                self.assertEqual(numbers(report["posts"][0]["before"]), (1, 0, 1, 1, 0))
                self.assertEqual((report["warnings"], report["posts"][0]["unread_addresses"]), ([], 0))

    def test_an_address_that_may_be_the_post_is_named_with_its_row(self):
        for reason, links in self.UNREAD.items():
            for link in links:
                with self.subTest(link=link):
                    report = record(CITED, {"출처 주소": f"{OTHER} {link}"})
                    (warning,), (post,) = report["warnings"], report["posts"]
                    self.assertEqual((warning["rows"], warning["address"]), ([3], link))
                    self.assertIn(reason, warning["reason"])
                    self.assertIn("내 글이면", warning["action"])
                    self.assertEqual((post["before"]["cited"], post["unread_addresses"]), (1, 1))

    def test_the_report_counts_and_lists_unread_addresses(self):
        text = self.show(CITED, {}, {"출처 주소": f"{SHORT}\nhttps://in.naver.com/herb"}, {"출처 주소": "허브 농장"}, {})
        total, rest = text.split("[질문별 결과]")
        self.assertIn("읽지 못한 주소 3개는 세지 않았습니다", total)
        self.assertIn("[확인할 것]\n읽지 못한 주소 3개. 출처를 직접 열어 보고", rest)
        self.assertRegex(rest, rf"(?m)^  4행 {SHORT}: 짧은 주소")
        self.assertRegex(rest, r"(?m)^  4행 https://in\.naver\.com/herb: 인플루언서")
        self.assertRegex(rest, r"(?m)^  5행 허브 농장: 주소 없이")

    def test_an_answer_that_links_the_post_needs_no_second_look(self):
        report = record({"출처 주소": f"{SHORT}|{TARGET}|https://blog.naver.com/example_herb"})
        self.assertEqual((report["posts"][0]["before"]["cited"], report["warnings"]), (1, []))
        # The same unread address twice in one answer is one thing to look at.
        self.assertEqual(only_post({"출처 주소": f"{SHORT} {SHORT}"})["unread_addresses"], 1)

    def test_no_source_can_be_written_down(self):
        for word in ("", "없음", "출처 없음", "-", "X"):
            with self.subTest(word=word):
                self.assertEqual(record({"출처 주소": word})["warnings"], [])

    def test_a_counting_link_is_read_without_opening_it(self):
        inner = "https%3A%2F%2Fm.blog.naver.com%2FPostView.naver%3FblogId%3Dexample_herb%26logNo%3D123"
        for link in (f"https://cr.naver.com/r?a=1&u={inner}&b=2", f"https://www.google.com/url?q={inner}"):
            with self.subTest(link=link):
                self.assertEqual(only_post({"출처 주소": link})["before"]["cited"], 1)
        two = f"https://cr.naver.com/r?u={inner}&v=https%3A%2F%2Fblog.naver.com%2Fexample_herb%2F124"
        self.assertEqual(only_post({"출처 주소": two})["unread_addresses"], 1)

    def test_nothing_can_reach_the_network(self):
        names = set()
        for node in ast.walk(ast.parse((ROOT / "measure.py").read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names.update(name.name for name in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.add(node.module)
        self.assertLessEqual(names, {"argparse", "codecs", "collections", "csv", "datetime", "fractions", "io",
                                     "itertools", "json", "os", "pathlib", "re", "shutil", "sys", "unicodedata",
                                     "urllib.parse"})

    def test_several_addresses_in_one_cell(self):
        links = [OTHER, "https://example.org/a,b", TARGET, POSTVIEW]
        for mark in ("|", "\n", "\r\n", " ", "  ", ",", ", ", " | ", ";", "\t"):
            with self.subTest(mark=mark):
                report = record({"출처 주소": mark.join(links)}, {"출처 주소": mark.join(links[:2])})
                self.assertEqual(report["posts"][0]["before"]["cited"], 1)
                self.assertEqual(report["warnings"], [])

    def test_a_title_beside_an_address_is_not_another_source(self):
        for cell in (f"내 허브 글 {TARGET}", f"내 허브 글({TARGET})", f"[내 글] <{TARGET}>.", f"{TARGET}|",
                     f"내 글「{TARGET}」", f"《{TARGET}》", f"{TARGET}!", f"{TARGET}，{OTHER}", f"{TARGET}、{OTHER}",
                     f"1. {OTHER}\n2. {TARGET}"):
            with self.subTest(cell=cell):
                report = record({"출처 주소": cell})
                self.assertEqual((report["posts"][0]["before"]["cited"], report["warnings"]), (1, []))

    def test_nothing_that_can_be_the_post_is_dropped_beside_another_address(self):
        """Words and marks can touch an address. Such a piece is read or named, never left out in silence."""
        bare = TARGET.partition("://")[2]
        for piece in (f" 내글:{bare}", f" 내글{bare}", f" 내글:www.{bare}", f" 1/{TARGET}", f" (2/3){TARGET}",
                      f" 글={TARGET}", f" 내글:{TARGET}", f" ttps://{bare}", f" http:/{bare}", f" ({bare})",
                      f" -{bare}", f" 2.{bare}", f" ②{bare}", f" - 2){bare}", f" 2.{TARGET}",
                      f",{bare}", f";{TARGET}", f",{MOBILE}", TARGET, f"·{TARGET}", f"({TARGET})",
                      f"，{bare}", f"、{bare}", f"，{TARGET}", f"?utm_source=chatgpt.com{TARGET}",
                      f"_(식물){TARGET}", f"_%28{TARGET}", f"%29{TARGET}", f"%22{TARGET}", f"%ED%97%88{TARGET}"):
            with self.subTest(piece=piece):
                report = record({"출처 주소": OTHER + piece})
                self.assertEqual((report["posts"][0]["before"]["cited"], report["warnings"]), (1, []))
        for piece, address, reason in (
                (",naver.me/abcd1234", "naver.me/abcd1234", "짧은 주소"),
                (";in.naver.com/example_herb", "in.naver.com/example_herb", "인플루언서"),
                (" 내글:naver.me/abcd1234", "naver.me/abcd1234", "짧은 주소"),
                (" (출처:https://naver.me/abcd1234)", SHORT, "짧은 주소"),
                (" 블로그(blog.naver.com)", "blog.naver.com", "글 번호"),
                (f"/{bare}", f"{OTHER}/{bare}", "다른 주소 안에"), (f"/{TARGET}", f"{OTHER}/{TARGET}", "다른 주소 안에"),
                (f"+{bare}", f"{OTHER}+{bare}", "다른 주소 안에"), (f"+{TARGET}", f"{OTHER}+{TARGET}", "다른 주소 안에"),
                (f"·{bare}", f"{OTHER}·{bare}", "다른 주소 안에"),
                ("(naver.me/abcd1234)", f"{OTHER}(naver.me/abcd1234", "다른 주소 안에")):
            with self.subTest(piece=piece):
                report = record({"출처 주소": OTHER + piece})
                ((warning,), (post,)) = report["warnings"], report["posts"]
                self.assertEqual((post["before"]["cited"], warning["address"]), (0, address))
                self.assertIn(reason, warning["reason"])

    def test_the_post_itself_has_to_be_clear(self):
        for cell in (SHORT, "https://blog.naver.com/example_herb", OTHER, "내 글", f"{TARGET} {TARGET}4",
                     f"https://cr.naver.com/r?u={SHORT}", "https://x@blog.naver.com/example_herb/123",
                     "https://example.org/" + TARGET, "https://example-herb.blog.me/123"):
            with self.subTest(cell=cell), self.assertRaisesRegex(ValueError, "3행: 글 주소 칸"):
                record({}, {"글 주소": cell})


class FileTests(FileCase):
    ROWS = [{**CITED, "일시": "2026-12-01 9:00", "메모": "첫 확인, 아침"}, {"질문": "바질, 물 주기", "메모": '"그대로"'},
            {**SILENT, **AFTER, "일시": "2026-12-10 오후 3:05"}, {**FAILED, **AFTER}]

    def test_every_file_that_excel_saves(self):
        text = korean(*self.ROWS)
        expected = measure.ledger(io.StringIO(text))
        self.assertEqual(numbers(expected["posts"][0]["before"]), (2, 0, 2, 2, 1))
        header, *rows = csv.reader(io.StringIO(text, newline=""))
        for mark in ",\t;":
            for encoding in ("utf-8", "utf-8-sig", "cp949", "utf-16", "utf-16-be"):
                data = table(header, rows, mark).encode(encoding)
                data = b"\xfe\xff" + data if encoding == "utf-16-be" else data
                with self.subTest(mark=mark, encoding=encoding):
                    report = json.loads(run_cli(self.save(data), "--json"))
                    self.assertEqual({name: report[name] for name in expected}, expected)

    def test_line_ends_of_every_system(self):
        text = korean(*self.ROWS)
        for end in ("\n", "\r\n", "\r"):
            with self.subTest(end=end):
                self.assertIn("전 1/2 = 50%", run_cli(self.save(text.replace("\r\n", end))))

    def test_files_that_are_no_table_get_a_way_out(self):
        for data in (b"PK\x03\x04rest", b"\xd0\xcf\x11\xe0rest", b"\xff\xff\x81"):
            with self.subTest(data=data):
                self.assertIn("CSV UTF-8(쉼표로 분리)", fail_cli(self.save(data)))

    def test_empty_rows_keep_the_row_numbers_of_excel(self):
        lines = korean(CITED, {"출처 주소": SHORT}, {"출처 주소": f"{OTHER}\n{SHORT}"},
                       {"출처 주소": SHORT, "질문": "둘"}).split("\r\n")
        blank = "," * (len(HEADER) - 1)
        text = "\r\n".join([lines[0], blank, lines[1], "", lines[2], " , ,", *lines[3:], blank, blank])
        report = measure.ledger(io.StringIO(text, newline=""))
        # A line break inside a cell does not start a new row.
        self.assertEqual([warning["rows"] for warning in report["warnings"]], [[5], [7], [8]])
        self.assertEqual(report["posts"][0]["before"]["attempts"], 4)

    def test_a_title_above_the_header(self):
        for title in ("허브 글 기록,,", "서비스,AI 브리핑"):
            with self.subTest(title=title):
                report = measure.ledger(io.StringIO(title + "\n\n" + korean({}, {"출처 주소": SHORT})))
                self.assertEqual(report["warnings"][0]["rows"], [5])

    def test_spaces_after_the_separator(self):
        text = korean(CITED).replace(",", ", ").replace("질문 하나", '"질문, ""하나"""')
        self.assertEqual(measure.ledger(io.StringIO(text))["posts"][0]["questions"][0]["question"], '질문, "하나"')

    def test_unknown_columns_are_named_once(self):
        report = record({"번호": "1", "메모": "가"}, {"번호": "2", "메모": "나"})
        self.assertEqual(report["notes"], ["계산에 쓰지 않은 열: 번호, 메모"])
        self.assertEqual(report["posts"][0]["before"]["attempts"], 2)
        # Excel can write empty columns beside the table. Only one with something in it is worth a word.
        self.assertEqual(record({"": ""})["notes"], [])
        self.assertEqual(record({"": "?"})["notes"], ["계산에 쓰지 않은 열: 이름 없는 열"])

    def test_header_and_record_width(self):
        header = ",".join(ROW) + "\n"
        for data in ("", header, "period,device\n", header.rstrip() + ",device\n",
                     header.rstrip() + ",기기\n", header + "a,b\n", header + "a," * 10 + "\n"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                measure.ledger(io.StringIO(data))
        # Excel leaves out empty cells at the end and may add empty ones.
        short = korean(CITED).replace("\r\n", "\n").rstrip(",\n")
        for data in (short, short + ",,,,\n"):
            with self.subTest(data=data):
                self.assertEqual(measure.ledger(io.StringIO(data))["posts"][0]["before"]["cited"], 1)
        with self.assertRaisesRegex(ValueError, "2행: 칸이 첫 줄의 열보다 많습니다"):
            measure.ledger(io.StringIO(short + ",,,남은 칸\n"))

    def test_missing_columns_are_listed_by_their_names(self):
        for drop, names in ((["서비스", "출처 주소"], "서비스, 출처 주소"), (["글 주소", "질문"], "글 주소, 질문"),
                            (["정상·실패", "답변 표시"], "답변 표시(또는 정상·실패)")):
            with self.subTest(drop=drop), self.assertRaisesRegex(ValueError, re.escape(f"없습니다: {names}.")):
                record({}, drop=drop)
        for name in ("일시", "기간", "기기", "로그인", "정상·실패", "답변 표시", "내용 일치"):
            with self.subTest(name=name):
                self.assertEqual(len(record({}, drop=[name])["posts"]), 1)

    def test_a_doubled_column_is_named(self):
        for extra in ("글주소", "target_url", "목표 글 URL"):
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, f"글 주소, {extra}"):
                record({extra: TARGET})
        with self.assertRaisesRegex(ValueError, "기기·로그인, 기기, 로그인"):
            record({"기기·로그인": "PC·로그인"})

    def test_a_broken_quote_names_its_row(self):
        text = korean({}, {"질문": "둘"}).replace("질문 하나", '"질문" 하나')
        self.assertIn("2행의 큰따옴표", fail_cli(self.save(text)))

    def test_a_whole_answer_pasted_into_one_cell(self):
        # The csv module stops at 131,072 characters. That is not a broken quote.
        message = fail_cli(self.save(korean({}, {"질문": "가" * 131_073})))
        self.assertIn("3행의 한 칸에 글이 너무 많습니다", message)
        self.assertNotIn("큰따옴표", message)

    def test_the_blank_form_asks_for_the_first_row(self):
        self.assertIn("첫 줄 아래에 기록이 없습니다", fail_cli(str(FORM)))


class RowTests(unittest.TestCase):
    """Headers, answers and dates as people write them in Excel."""

    def test_header_names(self):
        self.assertEqual(list(measure.COLUMNS.values()), HEADER)
        old = {"목표 글 URL": "글 주소", "서비스·검색면": "서비스", "출처 URL": "출처 주소", "원문 일치": "내용 일치"}
        change = {**CITED, "일시": "2026-12-24", "내용 일치": "예"}
        expected = record(change)
        header, row = list(csv.reader(io.StringIO(korean(change))))
        spellings = [list(measure.COLUMNS), [name.upper() for name in measure.COLUMNS],
                     [{new: name for name, new in old.items()}.get(name, name) for name in HEADER],
                     ["일 시", "글주소", " 기간 ", "서비스", "질 문", "기기", "로그인", "정상/실패", "답변표시", "출처/주소", "내용·일치"],
                     ["일시", "글_주소", "기간", "서비스/검색면", "질문", "기기", "로그인", "정상 ㆍ 실패", "답변-표시", "출처url", "원문일치"]]
        for names in spellings:
            with self.subTest(names=names):
                self.assertEqual(measure.ledger(io.StringIO(table(names, [row]))), expected)

    def test_the_old_table_with_device_and_sign_in_in_one_cell(self):
        for cell, device, login in (("모바일·로그아웃", "mobile", "out"), ("PC / 로그인", "pc", "in"),
                                    ("로그아웃, 휴대폰", "mobile", "out"), ("컴퓨터(로그인)", "pc", "in"),
                                    ("모바일", "mobile", "미기록"), ("로그아웃", "미기록", "out"), ("", "미기록", "미기록")):
            with self.subTest(cell=cell):
                (group,) = record({"기기·로그인": cell}, drop=["기기", "로그인"])["groups"]
                self.assertEqual((group["device"], group["login"]), (device, login))
        for cell in ("태블릿·로그인", "PC·모바일"):
            with self.subTest(cell=cell), self.assertRaisesRegex(ValueError, f"2행: 기기·로그인 칸의 '{cell}'"):
                record({"기기·로그인": cell}, drop=["기기", "로그인"])

    def test_the_whole_table_of_the_last_version(self):
        header = "일시 | 목표 글 URL | 기간 | 서비스·검색면 | 질문 | 기기·로그인 | 정상·실패 | 답변 표시 | 출처 URL | 원문 일치".split(" | ")
        day = "2026-12-24 15:05"
        rows = [[day, TARGET, "수정 전", "AI 브리핑", "질문 하나", "모바일·로그아웃", "정상", "표시", MOBILE, "일치"],
                [day, TARGET, "수정 전", "AI 브리핑", "질문 둘", "PC·로그인", "정상", "미표시", "", ""],
                [day, TARGET, "수정 전", "AI 브리핑", "질문 셋", "PC·로그인", "실패", "", "", ""]]
        expected = record({**CITED, "일시": day, "내용 일치": "예"},
                          {**SILENT, "일시": day, "질문": "질문 둘", "기기": "PC", "로그인": "로그인"},
                          {**FAILED, "일시": day, "질문": "질문 셋", "기기": "PC", "로그인": "로그인"})
        self.assertEqual(measure.ledger(io.StringIO(table(header, rows))), expected)
        self.assertEqual(numbers(expected["posts"][0]["before"]), (3, 1, 2, 1, 1))

    def test_periods(self):
        for period, words in {"before": "전|수정 전|수정전|변경 전|before|Before", "after": "후|수정 후|변경 후|변경후|after",
                              "single": "|-| "}.items():
            for word in words.split("|"):
                with self.subTest(word=word):
                    post = only_post({"기간": word})
                    self.assertEqual([name for name in ("before", "after", "single") if post[name]], [period])
        with self.assertRaisesRegex(ValueError, "2행: 기간 칸의 '1주차' → '전' 또는 '후'로 .+ 비워 주세요"):
            record({"기간": "1주차"})

    def test_devices_and_sign_in(self):
        for name, key, answers in (("기기", "device", {"pc": "PC|pc|컴퓨터|ＰＣ", "mobile": "모바일|휴대폰|mobile|Mobile"}),
                                   ("로그인", "login", {"in": "로그인|in|IN", "out": "로그아웃|out"})):
            for code, words in answers.items():
                for word in words.split("|"):
                    with self.subTest(word=word):
                        self.assertEqual(record({name: word})["groups"][0][key], code)

    def test_states_of_an_answer(self):
        yes, no = "예|O|o|1|TRUE|있음", "아니오|X|x|0|FALSE|없음"
        for status in "정상|ok|OK|".split("|"):
            for shown, words in ((1, yes), (0, no)):
                for word in words.split("|"):
                    with self.subTest(status=status, word=word):
                        report = record({"정상·실패": status, "답변 표시": word})
                        self.assertEqual(numbers(report["posts"][0]["before"]), (1, 0, 1, shown, 0))
                        self.assertEqual(report["warnings"], [])
        for status in "실패|오류|error|ERROR".split("|"):
            with self.subTest(status=status):
                self.assertEqual(numbers(only_post({"정상·실패": status, "답변 표시": ""})["before"]), (1, 1, 0, 0, 0))

    def test_content_match_words(self):
        for answer, words in {"yes": "예|yes|YES|O", "no": "아니오|no|X", "unknown": "모름|unknown||-"}.items():
            for word in words.split("|"):
                with self.subTest(word=word):
                    match = only_post({**CITED, "내용 일치": word})["before"]["match"]
                    self.assertEqual(match, {**dict(yes=0, no=0, unknown=0), answer: 1})

    def test_empty_conditions_are_named_once(self):
        report = record({"기기": ""}, {"기기": "", "로그인": ""}, {}, {"로그인": "-"}, {"기기": "", **AFTER})
        self.assertEqual([(g["device"], g["login"]) for g in report["groups"]],
                         [("mobile", "out"), ("mobile", "미기록"), ("미기록", "out"), ("미기록", "미기록")])
        (note,) = report["notes"]
        self.assertIn("'미기록'으로 둔 칸: 기기 2~3행, 6행 · 로그인 3행, 5행.", note)

    def test_an_unclear_answer_is_counted_and_named(self):
        report = record({"답변 표시": ""}, {**CITED, "답변 표시": ""}, {"정상·실패": "실패", "답변 표시": "아니오"},
                        {"내용 일치": "예"})
        self.assertEqual(numbers(report["posts"][0]["before"]), (4, 1, 3, 2, 1))
        self.assertEqual([(w["rows"], w["reason"][:7]) for w in report["warnings"]],
                         [([2], "답변 표시가 "), ([4], "'실패'로 적"), ([5], "내 글 주소가")])
        self.assertTrue(all(warning["action"] for warning in report["warnings"]))

    def test_invisible_differences_do_not_split_a_question(self):
        question = "바질은 물을 자주 줘야 하나요?"
        spellings = [question, question.replace(" ", "  "), f" {question}\n", question.replace("은", "은\u200b"),
                     unicodedata.normalize("NFD", question)]
        report = record(*({"질문": text, "출처 주소": TARGET + "\u200b"} for text in spellings))
        self.assertEqual([(g["question"], g["before"]["cited"]) for g in report["groups"]], [(question, 5)])
        self.assertEqual(len(record({"질문": question}, {"질문": question.replace("줘야 하나요", "줘야하나요")})["groups"]), 2)

    def test_bad_records(self):
        invalid = [{key: ""} for key in ("target_url", "service", "question")]
        invalid.extend([{"question": "\x1b[2J"}, {"status": "error"}, {"shown": "0"}, {"status": "", "shown": "",
                         "source_urls": ""}, {"shown": "yes"}, {"login": "yes"}, {"status": "maybe"},
                        {"period": "later"}, {"device": "all"}, {"match": "maybe"},
                        {"target_url": "https://example.org/"}, {"status": "error", "source_urls": ""},
                        {"status": "error", "shown": "", "source_urls": TARGET}])
        for row in invalid:
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "\n  3행: "):
                groups({}, row)

    def test_links_spread_over_rows_belong_to_the_row_above(self):
        spread = {**dict.fromkeys(HEADER, ""), "출처 주소": OTHER}
        with self.assertRaisesRegex(ValueError, "3행: 출처 주소만 적혀 있습니다.+\n  4행: 출처 주소만"):
            record(CITED, spread, spread)

    def test_all_errors_come_at_once(self):
        with self.assertRaises(ValueError) as few:
            record({}, {"기기": "태블릿"}, {}, {"서비스": ""})
        self.assertRegex(str(few.exception), r"(?s)3행: 기기 칸의 '태블릿' → 'PC' 또는 '모바일'로.+5행: 서비스 칸이 비어")
        self.assertNotIn("그 밖에", str(few.exception))
        with self.assertRaises(ValueError) as many:
            record(*[{"기기": "태블릿"}] * 13)
        self.assertEqual(len(re.findall(r"\d+행: ", str(many.exception))), 10)
        self.assertIn("그 밖에 3개", str(many.exception))

    def test_dates_that_excel_writes(self):
        for text, expected in {
            "2026-12-24": "2026-12-24", "2026. 12. 24.": "2026-12-24", "2026-12-24 9:00": "2026-12-24T09:00:00+09:00",
            "2026-12-24 오전 9:00": "2026-12-24T09:00:00+09:00", "2026-12-24 오후 9:00:30": "2026-12-24T21:00:30+09:00",
            "2026. 12. 24. 오후 3:05": "2026-12-24T15:05:00+09:00", "2026/12/24 15:05": "2026-12-24T15:05:00+09:00",
            "2026-12-24 오전 12:05": "2026-12-24T00:05:00+09:00", "2026-12-24 오후 12:05": "2026-12-24T12:05:00+09:00",
            "2026-12-24 3:05 PM": "2026-12-24T15:05:00+09:00", "2026년 12월 24일 15:05": "2026-12-24T15:05:00+09:00",
            "2026-12-24T01:00:00Z": "2026-12-24T01:00:00+00:00", "2026-12-24T01:00-05:30": "2026-12-24T01:00:00-05:30",
        }.items():
            with self.subTest(text=text):
                report = record({"일시": text})
                self.assertEqual(report["posts"][0]["before"]["post_period"], [expected, expected])
                self.assertEqual(report["warnings"], [])

    def test_dates_that_cannot_be_read_do_not_stop_the_count(self):
        report = record({"일시": "12월 24일"}, {"일시": "어제"}, {"일시": "2026-12-24"}, {"일시": ""})
        (warning,) = report["warnings"]
        self.assertEqual((warning["rows"], report["posts"][0]["before"]["attempts"]), ([2, 3], 4))
        self.assertIn("일시를 읽지 못해", warning["reason"])
        for text in ("2026-11-31", "2026-13-01", "2026-12-24 25:00", "2026-12-24 오후 13:00", "2026-12-24T01:00+08:70"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "2행: 일시 칸의"):
                record({"일시": text})


class ResultTests(FileCase):
    def test_example(self):
        report = json.loads(run_cli("--csv", str(SAMPLE), "--json"))
        self.assertEqual(report["mode"], "csv")
        (post,) = report["posts"]
        self.assertEqual(numbers(post["before"]), (10, 2, 8, 5, 2))
        self.assertEqual(numbers(post["after"]), (10, 2, 8, 6, 3))
        self.assertEqual([post[period][rate]["percent"] for period in ("before", "after")
                          for rate in ("valid_rate", "shown_rate")], [25, 40, 37.5, 50])
        self.assertEqual(post["change_pp"], dict(valid=12.5, shown=10))
        self.assertEqual((post["mean_change_pp"], post["uneven_counts"]),
                         (dict(valid=20, shown=12.5), dict(valid=True, shown=True)))
        self.assertEqual((report["warnings"], report["notes"], post["left_out"]), ([], [], []))
        # Five questions, each checked twice before and twice after the edit.
        self.assertEqual([g[period]["attempts"] for g in report["groups"] for period in ("before", "after")], [2] * 10)
        self.assertEqual(len({group["question"] for group in report["groups"]}), 5)
        self.assertIn("+12.5%p", run_cli("--csv", str(SAMPLE)))

    def test_example_files_open_in_excel(self):
        for path, rows in ((SAMPLE, 20), (FORM, 0)):
            data = path.read_bytes()
            self.assertTrue(data.startswith(b"\xef\xbb\xbf"))  # Without the mark Excel garbles Korean.
            header, *records = csv.reader(io.StringIO(data.decode("utf-8-sig")))
            self.assertEqual((header, len(records)), (HEADER, rows))

    def test_ten_questions_give_one_line(self):
        rows = [{"질문": f"질문 {n}", **(CITED if n < 3 else {} if n < 7 else SILENT)} for n in range(10)]
        post = only_post(*rows)
        self.assertEqual(numbers(post["before"]), (10, 0, 10, 7, 3))
        text = self.show(*({**row, "기간": ""} for row in rows))
        self.assertEqual(text.count("[글 합계]"), 1)
        self.assertIn("(표시 기준): 3/7 = 42.86%\n", text)
        self.assertIn("(유효 기준): 3/10 = 30%\n", text)
        self.assertNotIn("전후 변화", text)
        self.assertNotIn("100%", text)
        self.assertIn("  1/1/1 | 질문 0\n", text)
        self.assertIn("  0/1/1 | 질문 3 ← 한 번도 안 걸림\n", text)
        self.assertIn("  0/0/1 | 질문 7 ← 한 번도 안 걸림(AI 답변이 안 나옴)\n", text)
        self.assertIn("한 번도 안 걸린 질문: 10개 중 7개", text)
        self.assertEqual(post["never_cited"], [f"질문 {n}" for n in range(3, 10)])

    def test_services_and_posts_are_never_added_up(self):
        report = record(CITED, {"서비스": "ChatGPT"}, {"서비스": "ai  브리핑"}, {**CITED, "글 주소": TARGET + "4"})
        self.assertEqual([(p["target_url"], p["service"], *numbers(p["before"])) for p in report["posts"]],
                         [(TARGET, "AI 브리핑", 2, 0, 2, 2, 1), (TARGET, "ChatGPT", 1, 0, 1, 1, 0),
                          (TARGET + "4", "AI 브리핑", 1, 0, 1, 1, 0)])

    def test_every_total_stands_under_its_own_name(self):
        text = self.show(CITED, {**CITED, "질문": "둘"}, {"서비스": "ChatGPT"}, {**SILENT, "글 주소": TARGET + "4"})
        totals, questions = text.split("[질문별 결과]")
        self.assertEqual(re.findall(r"\[글 합계\] (\S+) · (.+)\n.+: 전 (\S+) = .+\n.+: 전 (\S+) = ", totals),
                         [(TARGET, "AI 브리핑", "2/2", "2/2"), (TARGET, "ChatGPT", "0/1", "0/1"),
                          (TARGET + "4", "AI 브리핑", "0/0", "0/1")])
        self.assertIn(f"\n{TARGET} · ChatGPT\n  전 0/1/1 | 질문 하나 ←", questions)

    def test_same_post_links_count_once_per_observation(self):
        links = "|".join((TARGET, MOBILE, POSTVIEW, POSTVIEW.replace(".naver?", ".nhn?")))
        (pair,) = groups({"target_url": MOBILE, "source_urls": links}, {"target_url": POSTVIEW})
        self.assertEqual(pair["target_url"], TARGET)
        self.assertEqual(pair["before"]["cited"], 2)
        self.assertNotIn("post_period", pair["before"])
        self.assertNotIn("match", pair["before"])
        self.assertIsNone(pair["after"])
        self.assertIsNone(pair["change_pp"])

    def test_different_conditions_do_not_pair(self):
        for key, value in dict(target_url=TARGET + "4", service="다른 서비스", question="다른 질문",
                               device="pc", login="in").items():
            with self.subTest(key=key):
                report = groups({}, {"period": "after", key: value})
                self.assertEqual(len(report), 2)
                self.assertTrue(all(pair["change_pp"] is None for pair in report))

    def test_exact_difference_before_rounding(self):
        after = {"period": "after"}
        (pair,) = groups({}, {"source_urls": ""}, {"source_urls": ""}, after, after,
                         {**after, "source_urls": ""})
        self.assertEqual(pair["change_pp"], dict(valid=33.33, shown=33.33))

    def test_error_excluded_but_absent_answer_is_valid(self):
        (pair,) = groups({"status": "error", "shown": "", "source_urls": ""},
                         {"shown": "0", "source_urls": ""}, {"period": "after"})
        self.assertEqual(pair["before"]["valid"], 1)
        self.assertEqual(pair["before"]["shown"], 0)
        self.assertEqual(pair["change_pp"], dict(valid=100, shown=None))

    def test_content_match_is_separate_from_direct_link(self):
        (pair,) = groups({"match": "yes"}, {"match": "no"}, {}, {"source_urls": ""})
        self.assertEqual(pair["before"]["cited"], 3)
        self.assertEqual(pair["before"]["match"], dict(yes=1, no=1, unknown=1))
        text = self.show({**CITED, "내용 일치": "예"}, {**CITED, **AFTER}, AFTER)
        self.assertIn("내용 일치: 전 예 1, 아니오 0, 모름 0 · 후 예 0, 아니오 0, 모름 1\n", text)
        self.assertNotIn("내용 일치:", self.show({}, AFTER))

    def test_the_change_uses_only_questions_checked_in_both_periods(self):
        # An easy third question came only after the edit. It lifts the total and must not lift the change.
        rows = [{"질문": "하나", **CITED}, {"질문": "하나"}, {"질문": "둘"}, {"질문": "둘", "기기": "PC", **CITED},
                {"질문": "하나", **CITED, **AFTER}, {"질문": "둘", **AFTER}, {"질문": "셋", **CITED, **AFTER},
                {"질문": "셋", **CITED, **AFTER}, {"질문": "넷", **FAILED}, {"질문": "넷", **CITED, **AFTER}]
        post = only_post(*rows)
        self.assertEqual(numbers(post["before"]), (5, 1, 4, 4, 2))
        self.assertEqual(numbers(post["after"]), (5, 0, 5, 5, 4))
        self.assertEqual(post["compared"], {"conditions": 2, "before": dict(cited=1, shown=3, valid=3),
                                            "after": dict(cited=1, shown=2, valid=2)})
        self.assertEqual(post["change_pp"], dict(valid=16.67, shown=16.67))
        self.assertEqual([(item["question"], item["device"], item["valid_in"]) for item in post["left_out"]],
                         [("둘", "pc", "before"), ("셋", "mobile", "after"), ("넷", "mobile", "after")])
        text = self.show(*rows)
        self.assertIn("전후 변화: 표시 기준 +16.67%p(1/3 → 1/2) · 유효 기준 +16.67%p(1/3 → 1/2)\n", text)
        self.assertIn("정상 확인한 2가지만 비교했습니다", text)
        self.assertIn("움직이는 폭: 전 25%p · 후 20%p\n", text)
        self.assertIn("비교에서 뺌 · 전에만 정상 확인: 둘 (PC·로그아웃)\n", text)
        self.assertIn("비교에서 뺌 · 후에만 정상 확인: 셋 (모바일·로그아웃)\n", text)

    def test_other_numbers_of_checks_can_turn_the_change_around(self):
        """The total then says more about how often each question was checked than about the answers."""
        def rows(*questions):
            """question: (cited, shown and valid) before and after the edit"""
            return [{"질문": name, "메모": str(n), **(AFTER if late else {}), **(CITED if n < cited else {})}
                    for name, *both in questions for late, (cited, valid) in enumerate(both) for n in range(valid)]

        for questions, change, mean, uneven in (
                # Both questions fell, and the total rises.
                ((("하나", (2, 2), (8, 10)), ("둘", (1, 10), (0, 2))), 41.67, -15, True),
                # No question has changed at all.
                ((("하나", (1, 1), (9, 9)), ("둘", (0, 9), (0, 1))), 80, 0, True),
                # Twice as many checks of everything do no harm.
                ((("하나", (1, 2), (2, 4)), ("둘", (0, 1), (1, 2))), 16.67, 25, False),
                ((("하나", (1, 2), (2, 2)), ("둘", (0, 2), (1, 2))), 50, 50, False),
                ((("하나", (1, 2), (3, 4)),), 25, 25, False)):
            with self.subTest(questions=questions):
                post = only_post(*rows(*questions))
                self.assertEqual(post["change_pp"], dict(valid=change, shown=change))
                self.assertEqual(post["mean_change_pp"], dict(valid=mean, shown=mean))
                self.assertEqual(post["uneven_counts"], dict(valid=uneven, shown=uneven))
                text = self.show(*rows(*questions))
                self.assertEqual("질문마다 정상 확인 횟수가 전과 후에 달라서, 위의 변화에는" in text, uneven)
                self.assertEqual("평균하면" in text, uneven)
        text = self.show(*rows(("하나", (2, 2), (8, 10)), ("둘", (1, 10), (0, 2))))
        self.assertIn("전후 변화: 표시 기준 +41.67%p(3/12 → 8/12) · 유효 기준 +41.67%p(3/12 → 8/12)\n", text)
        self.assertIn("평균하면 표시 기준 -15%p · 유효 기준 -15%p입니다.", text)

    def test_answers_that_appear_elsewhere_can_turn_the_change_around(self):
        # Every question was checked once in each period, but the AI answered other questions after the edit.
        rows = [{"질문": "하나", **CITED}, {"질문": "하나", **SILENT, **AFTER}, {"질문": "둘", **SILENT}, {"질문": "둘", **AFTER}]
        post = only_post(*rows)
        self.assertEqual(post["change_pp"], dict(valid=-50, shown=-100))
        self.assertEqual((post["mean_change_pp"], post["uneven_counts"]),
                         (dict(valid=-50, shown=None), dict(valid=False, shown=True)))
        text = self.show(*rows)
        self.assertIn("질문마다 AI 답변이 나온 횟수가 전과 후에 달라서, 표시 기준의 변화에는 그 차이도 섞여 있습니다.\n", text)
        self.assertIn("평균하면 표시 기준 산출 불가입니다. 유효 기준은 그대로 보셔도 됩니다.\n", text)

    def test_nobody_who_checked_evenly_is_told_to_check_more(self):
        """The advice belongs to the checks. How often the AI answers is not in the hands of the reader."""
        def show(*counts):
            """valid checks and shown answers of two questions before and after the edit"""
            return self.show(*({"질문": name, "메모": str(n), **(AFTER if late else {}), **({} if n < shown else SILENT)}
                               for name, both in zip(("하나", "둘"), counts) for late, (valid, shown) in enumerate(both)
                               for n in range(valid)))
        advice = "횟수를 맞춰 더 확인하세요"
        self.assertNotIn("평균하면", show(((3, 2), (3, 2)), ((3, 1), (3, 1))))
        text = show(((3, 2), (3, 1)), ((3, 1), (3, 3)))
        self.assertIn("표시 기준의 변화에는", text)
        self.assertNotIn(advice, text)
        text = show(((2, 1), (4, 1)), ((2, 1), (2, 1)))  # Only the checks differ.
        self.assertIn("질문마다 정상 확인 횟수가 전과 후에 달라서, 유효 기준의 변화에는", text)
        self.assertRegex(text, rf"평균하면 유효 기준 \S+입니다\. .+{advice}")

    def test_services_and_posts_are_not_compared_with_each_other(self):
        report = record(CITED, {**AFTER, "서비스": "ChatGPT"}, {**AFTER, "글 주소": TARGET + "4"})
        for post in report["posts"]:
            self.assertEqual([post[name] for name in ("change_pp", "mean_change_pp", "uneven_counts", "compared")],
                             [None, None, None, None])

    def test_nothing_in_common_gives_no_change(self):
        rows = [CITED, {**AFTER, "질문": "다른 질문"}, {**FAILED, "질문": "셋"}, {**FAILED, **AFTER, "질문": "셋"}]
        post = only_post(*rows)
        self.assertEqual((post["change_pp"], post["mean_change_pp"], post["uneven_counts"], post["compared"]),
                         (None, None, None, {"conditions": 0}))
        self.assertEqual([item["valid_in"] for item in post["left_out"]], ["before", "after", None])
        text = self.show(*rows)
        self.assertIn("정상 확인한 것이 없어 비교하지 않았습니다", text)
        self.assertIn("비교에서 뺌 · 정상 확인 없음: 셋 (모바일·로그아웃)", text)

    def test_one_period_alone(self):
        self.assertIn("전후 변화: '후' 기록이 없어", self.show(CITED))
        self.assertIn("전후 변화: '전' 기록이 없어", self.show({**CITED, **AFTER}))
        text = self.show(CITED, AFTER, {**CITED, "기간": ""})
        self.assertIn("(유효 기준): 전 1/1 = 100% · 후 0/1 = 0% · 기간 없음 1/1 = 100%\n", text)
        self.assertIn("전후 변화: 표시 기준 -100%p(1/1 → 0/1)", text)
        self.assertIn("기간이 비어 있어 전후 변화에서 뺀 행: 4행\n", text)

    def test_no_answer_is_not_a_zero_rate(self):
        text = self.show(SILENT, {**SILENT, **AFTER})
        self.assertIn("(표시 기준): 전 0/0 = 산출 불가(나눌 횟수가 0) · 후 0/0 = 산출 불가(나눌 횟수가 0)\n", text)
        self.assertIn("표시 기준 산출 불가(0/0 → 0/0) · 유효 기준 0%p(0/1 → 0/1)\n", text)

    def test_never_cited_leaves_out_what_is_not_known(self):
        rows = [{"질문": "가", **CITED}, {"질문": "가"}, {"질문": "나"}, {"질문": "다", "출처 주소": SHORT},
                {"질문": "라", **FAILED}, {"질문": "마"}, {"질문": "마", **CITED, **AFTER}]
        self.assertEqual(only_post(*rows)["never_cited"], ["나"])
        text = self.show(*rows)
        self.assertIn("  전 1/2/2 | 가\n", text)
        self.assertIn("  전 0/1/1 | 다 ← 읽지 못한 주소가 있어 알 수 없음\n", text)
        self.assertIn("  전 0/0/0 | 라 ← 정상 확인 없음\n", text)
        self.assertIn("  전 0/1/1 · 후 1/1/1 | 마\n", text)

    def test_identical_rows_are_counted_and_named(self):
        report = record(CITED, {}, CITED, {**CITED, "메모": "다름"}, CITED)
        self.assertEqual(numbers(report["posts"][0]["before"]), (5, 0, 5, 5, 4))
        (warning,) = report["warnings"]
        self.assertEqual(warning["rows"], [2, 4, 6])
        self.assertIn("내용이 똑같은 행", warning["reason"])
        self.assertIn("2행, 4행, 6행: 내용이 똑같은 행입니다. 모두 셌습니다.", self.show(CITED, {}, CITED, SILENT, CITED))
        self.assertEqual([w["rows"] for w in record(CITED, {}, SILENT, CITED, {})["warnings"]], [[2, 5], [3, 6]])

    def test_periods_use_absolute_time_independent_of_csv_order(self):
        (pair,) = groups({"period": "after", "observed_at": "2026-11-01T01:00:00Z"},
                         {"observed_at": "2026-11-01T09:00:00+09:00"})
        self.assertEqual(pair["before"]["post_period"][0], "2026-11-01T09:00:00+09:00")
        for stamp in ("2026-11-01T00:00Z", "2026-10-31T23:00Z", "2026-11-01 08:59", "2026-10-31"):
            with self.subTest(stamp=stamp), self.assertRaisesRegex(ValueError, "2행과 3행"):
                groups({"observed_at": "2026-11-01T09:00:00+09:00"},
                       {"period": "after", "device": "pc", "observed_at": stamp})
        # One check on the wrong side is enough, wherever it stands in the file.
        for before, after, rows in ((["2026-11-01", "2026-11-06", "2026-11-02"], ["2026-11-05"], "3행과 5행"),
                                    (["2026-11-03"], ["2026-11-05", "2026-11-02", "2026-11-06"], "2행과 4행")):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, rows):
                record(*({"일시": day} for day in before), *({"일시": day, **AFTER} for day in after),
                       {"일시": "2026-11-04", "기간": ""})
        # A day without a time can hold a check before and one after the edit.
        for stamp in ("2026-11-01", "2026-11-01 09:01", ""):
            with self.subTest(stamp=stamp):
                pair = groups({"observed_at": "2026-11-01"}, {"period": "after", "observed_at": stamp})
                self.assertEqual(len(pair), 1)

    def test_timestamp_precision_and_each_posts_own_date_window(self):
        pairs = groups({"observed_at": "2026-11-30T09:00:00.8Z"},
                       {"period": "after", "target_url": TARGET + "1",
                        "observed_at": "2026-11-01T09:00:00.88Z"})
        self.assertEqual(len(pairs), 2)
        self.assertEqual(pairs[0]["before"]["post_period"][0], "2026-11-30T09:00:00.800000+00:00")

    def test_the_total_shows_its_own_days_in_korean_time(self):
        rows = [{"일시": "2026-12-03"}, {"일시": "2026-12-01T20:00:00Z"}, {"일시": "2026-12-09", "서비스": "ChatGPT"},
                {"일시": "2026-12-20 9:00", **AFTER}]
        self.assertIn("확인한 날: 전 2026-12-02 ~ 2026-12-03 · 후 2026-12-20\n", self.show(*rows))


class CrossCheckTests(unittest.TestCase):
    """Count random records again from what every row means, not from what it says."""

    WORDS = {
        "기간": {"before": ["전", "수정 전", "before"], "after": ["후", "변경 후", "after"], "single": [""]},
        "기기": {"pc": ["PC", "pc", "컴퓨터"], "mobile": ["모바일", "휴대폰", "mobile"], "미기록": [""]},
        "로그인": {"in": ["로그인", "in"], "out": ["로그아웃", "out"]},
    }
    SOURCES = {
        "other": ["", OTHER, "https://blog.naver.com/example_herb/125", f"{OTHER}\n{OTHER}/2"],
        "unread": [SHORT, "https://in.naver.com/x", f"{OTHER} {SHORT}", "https://blog.naver.com/example_herb"],
        "cited": ["https://blog.naver.com/example_herb/{0}", "https://m.blog.naver.com/Example_Herb/{0}?a=1",
                  OTHER + "|blog.naver.com/PostView.nhn?blogId=example_herb&logNo={0}",
                  SHORT + "\nhttps://blog.naver.com/example_herb/{0}"],
    }

    def write(self, rng, row):
        """Spell one check in one of the many ways that mean the same."""
        kind, day = row["kind"], rng.randrange(1, 9) + (10 if row["period"] == "after" else 0)
        status = rng.choice(["실패", "오류", "error"] if kind == "failed" else ["정상", "ok", ""])
        shown = "" if kind == "failed" else rng.choice(["아니오", "X", "0"] if kind == "silent" else ["예", "O", "TRUE"])
        source = rng.choice(self.SOURCES.get(kind, [""])).format(row["post"])
        date = rng.choice(["2026-11-{:02}", "2026. 11. {}.", "2026/11/{} 15:05", "2026-11-{:02} 오전 9:00", ""])
        words = [rng.choice(self.WORDS[name][row[key]])
                 for name, key in (("기간", "period"), ("기기", "device"), ("로그인", "login"))]
        post = f"https://blog.naver.com/example_herb/{row['post']}"
        return [date.format(day), post, words[0], row["service"], row["question"], *words[1:],
                status, shown, source, ""]

    def make(self, rng):
        """Return a file and the meaning of its rows by row number, with empty rows in between."""
        rows, meaning = [], {}
        for number in range(2, rng.randrange(3, 70)):
            if rng.random() < 0.1:
                rows.append([""] * len(HEADER))
                continue
            meaning[number] = row = dict(
                post=rng.choice(["123", "124"]), service=rng.choice(["AI 브리핑", "ChatGPT"]),
                question=rng.choice("가나다라"), device=rng.choice(["pc", "mobile", "미기록"]),
                login=rng.choice(["in", "out"]), period=rng.choice(["before", "after", "before", "after", "single"]),
                kind=rng.choice(["failed", "silent", "other", "unread", "cited", "cited"]))
            rows.append(self.write(rng, row))
        text = table(HEADER, rows, rng.choice(",\t;"))
        return text.encode(rng.choice(["utf-8", "utf-8-sig", "cp949", "utf-16"])), meaning

    @staticmethod
    def count(rows):
        """attempts, failures, valid, shown, cited"""
        kinds = [row["kind"] for row in rows]
        failed, silent = kinds.count("failed"), kinds.count("silent")
        return len(kinds), failed, len(kinds) - failed, len(kinds) - failed - silent, kinds.count("cited")

    @staticmethod
    def percent(top, bottom):
        """Two decimals with whole numbers only. A half goes away from zero."""
        if not bottom:
            return None
        size = (abs(top) * 20000 + bottom) // (2 * bottom) / 100
        return -size if top < 0 else size

    def check_result(self, result, rows):
        if not rows:
            return self.assertIsNone(result)
        attempts, failures, valid, shown, cited = self.count(rows)
        self.assertEqual(numbers(result), (attempts, failures, valid, shown, cited))
        self.assertEqual(result["valid_rate"]["percent"], self.percent(cited, valid))
        self.assertEqual(result["shown_rate"]["percent"], self.percent(cited, shown))
        self.assertEqual(result["one_check_pp"], self.percent(1, valid) if valid < 30 else None)

    def check_change(self, post, rows):
        def condition(row):
            return row["question"], row["device"], row["login"]
        good = {period: {condition(row) for row in rows if row["period"] == period and row["kind"] != "failed"}
                for period in ("before", "after")}
        both = good["before"] & good["after"]
        used = {condition(row) for row in rows if row["period"] != "single"}
        if len({row["period"] for row in rows} - {"single"}) < 2:
            return self.assertEqual((post["change_pp"], post["mean_change_pp"], post["compared"], post["left_out"]),
                                    (None, None, None, []))
        self.assertEqual({(i["question"], i["device"], i["login"]): i["valid_in"] for i in post["left_out"]},
                         {key: next((p for p in good if key in good[p]), None) for key in used - both})
        self.assertEqual(post["compared"]["conditions"], len(both))
        if not both:
            return self.assertIsNone(post["change_pp"])
        old, new = (self.count([row for row in rows if row["period"] == period and condition(row) in both])
                    for period in ("before", "after"))
        pairs = [[self.count([row for row in rows if row["period"] == period and condition(row) == key])
                  for period in ("before", "after")] for key in both]
        uneven = {}
        for name, place in (("valid", 2), ("shown", 3)):
            top = new[4] * old[place] - old[4] * new[place]
            self.assertEqual(post["change_pp"][name], self.percent(top, old[place] * new[place]))
            top, bottom = 0, 1  # The sum of all single changes as one fraction, in whole numbers.
            known = [pair for pair in pairs if pair[0][place] and pair[1][place]]
            for first, last in known:
                size = first[place] * last[place]
                top, bottom = top * size + (last[4] * first[place] - first[4] * last[place]) * bottom, bottom * size
            self.assertEqual(post["mean_change_pp"][name], self.percent(top, bottom * len(known)))
            uneven[name] = bool(old[place] and new[place]) and any(
                Fraction(first[place], old[place]) != Fraction(last[place], new[place]) for first, last in pairs)
        self.assertEqual(post["uneven_counts"], uneven)

    def check_text(self, report):
        """The printed totals have to show the numbers of --json, period by period."""
        text = "\n".join(measure._report_lines({"mode": "csv", **report}))
        printed = re.findall(r"\[글 합계\] (\S+) · (.+)\n.+표시 기준\): (.+)\n.+유효 기준\): (.+)", text)
        self.assertEqual([line[:2] for line in printed], [(p["target_url"], p["service"]) for p in report["posts"]])
        for post, (_, _, *lines) in zip(report["posts"], printed):
            used = [post[period] for period in ("before", "after", "single") if post[period]]
            for line, name in zip(lines, ("shown", "valid")):
                self.assertEqual(re.findall(r"(\d+)/(\d+) = ", line), [(str(r["cited"]), str(r[name])) for r in used])
        uneven = [post["uneven_counts"] or {"valid": False, "shown": False} for post in report["posts"]]
        self.assertEqual(text.count("평균하면"), sum(any(found.values()) for found in uneven))
        self.assertEqual(text.count("횟수를 맞춰 더 확인하세요"), sum(found["valid"] for found in uneven))

    def test_random_records(self):
        rng = random.Random(20261224)
        for number in range(150):
            data, meaning = self.make(rng)
            if not meaning:
                continue
            with self.subTest(number=number):
                report = measure.ledger(io.StringIO(measure.decode(data), newline=""))
                rows = list(meaning.values())
                self.assertEqual({(p["target_url"][-3:], p["service"]) for p in report["posts"]},
                                 {(row["post"], row["service"]) for row in rows})
                for post in report["posts"]:
                    own = [r for r in rows if (r["post"], r["service"]) == (post["target_url"][-3:], post["service"])]
                    for period in ("before", "after", "single"):
                        self.check_result(post[period], [row for row in own if row["period"] == period])
                    self.check_change(post, own)
                    asked = {}
                    for row in own:
                        asked.setdefault(row["question"], set()).add(row["kind"])
                    # Checked at least once, and no answer that links the post or might link it.
                    self.assertEqual(post["never_cited"], [question for question, kinds in asked.items()
                                                           if kinds - {"failed"} and not kinds & {"cited", "unread"}])
                self.assertEqual([w["rows"][0] for w in report["warnings"] if "address" in w],
                                 [row for row, check in meaning.items() if check["kind"] == "unread"])
                self.check_text(report)


class GuideTests(FileCase):
    """The guide for bloggers may only show commands, numbers and rules that are true."""

    @classmethod
    def setUpClass(cls):
        cls.page = PAGE.read_text(encoding="utf-8")
        cls.blocks = re.findall(r"^```(\w+)\n(.*?)^```$", cls.page, re.M | re.S)
        cls.prose = re.sub(r"^```\w+\n.*?^```$", "", cls.page, flags=re.M | re.S)

    def setUp(self):
        super().setUp()
        shutil.copyfile(SAMPLE, "기록.csv")

    def rows(self, *header):
        """Read the table that has this header."""
        lines = self.page.split("| " + " | ".join(header) + " |\n", 1)[1].splitlines()[1:]
        end = next((n for n, line in enumerate(lines) if not line.startswith("|")), len(lines))
        return [[cell.strip() for cell in line.strip("|").split(" | ")] for line in lines[:end]]

    def outputs(self):
        lines = [line for kind, text in self.blocks if kind == "sh" for line in text.splitlines()]
        return {line: run_cli(*line.split()[2:]) for line in lines}

    def test_commands_print_what_the_page_shows(self):
        outputs = self.outputs()
        self.assertIn("python measure.py 기록.csv", outputs)
        self.assertTrue(all(line.startswith("python measure.py ") for line in outputs))
        shown = [text for kind, text in self.blocks if kind == "text" and measure.NOTICE in text]
        self.assertEqual(sorted(shown), sorted(text for line, text in outputs.items() if "--json" not in line))
        for line, text in outputs.items():
            if "--json" in line:
                self.assertEqual(json.loads(text)["posts"][0]["change_pp"], dict(valid=12.5, shown=10))
        inline = re.findall(r"`(?:py -3|python3|python) (measure\.py [^`]+)`", self.prose)
        self.assertGreater(len(inline), 1)
        for command in inline:
            self.assertIn("python " + command, outputs)

    def test_numbers_in_the_text(self):
        outputs = "\n".join(self.outputs().values())
        unknown = "나눌 횟수가 0이면 0%가 아니라 `산출 불가`"
        self.assertIn(unknown, self.prose)
        self.assertIn("0/0 = 산출 불가", run_cli("--attempts", "3", "--failures", "0", "--shown", "0", "--cited", "0"))
        shown = re.findall(r"\d+/\d+ = [\d.]+%|\+[\d.]+%p|[\d.]+%p?", self.prose.replace(unknown, ""))
        self.assertGreater(len(shown), 5)
        for number in shown:
            with self.subTest(number=number):
                self.assertTrue(re.search(r"(?<![\d.])" + re.escape(number), outputs))
        (post,) = json.loads(run_cli("기록.csv", "--json"))["posts"]
        story = re.search(r"(\d+)번 확인해 (\d+)번 실패했고, 제대로 본 (\d+)번 가운데 AI 답변이 (\d+)번 나왔으며, 그중 (\d+)번에", self.prose)
        self.assertEqual(tuple(map(int, story.groups())), numbers(post["before"]))
        cited, shown, valid, *words = re.search(
            r"`전 (\d)/(\d)/(\d)`는 고치기 전에 내 글이 (\d)번 걸렸고, AI 답변이 (\d)번 나왔고, (\d)번을 제대로 확인", self.prose).groups()
        self.assertEqual([cited, shown, valid], words)
        self.assertIn(f"  전 {cited}/{shown}/{valid} · ", outputs)
        checks, step = re.search(r"횟수가 (\d+)번이면 .+? ([\d.]+)%p", self.prose).groups()
        self.assertEqual(measure.geo(int(checks), 0, 0, 0)["one_check_pp"], float(step))
        self.assertIn("노출 200회에 유입 16회", self.prose)

    def test_the_record_table(self):
        rows = self.rows("열", "무엇을 적나요", "예")
        self.assertEqual([row[0] for row in rows], HEADER)
        report = measure.ledger(io.StringIO(table(HEADER, [[row[2] for row in rows]])))
        self.assertEqual((report["warnings"], report["notes"]), ([], []))
        before = report["posts"][0]["before"]
        self.assertEqual((numbers(before), before["match"]["yes"]), ((1, 0, 1, 1, 1), 1))
        # Every word that the table tells people to write has to be understood.
        for name, advice, _ in rows:
            for word in re.findall(r"`([^`]+)`", advice):
                with self.subTest(name=name, word=word):
                    record({**(FAILED if word == "실패" else {}), name: word})

    def test_other_names_of_the_columns(self):
        expected = record({**CITED, "내용 일치": "예"})
        for name, others in self.rows("열", "함께 읽는 이름"):
            for other in re.findall(r"`([^`]+)`", others):
                with self.subTest(other=other):
                    text = korean({**CITED, "내용 일치": "예"}).replace(name, other, 1)
                    self.assertEqual(measure.ledger(io.StringIO(text)), expected)
        names = {name for row in self.rows("열", "함께 읽는 이름") for name in re.findall(r"`([^`]+)`", row[1])}
        self.assertEqual(names, {*measure.COLUMNS, *measure.OLD_NAMES} - {"기기·로그인"})

    def test_words_with_the_same_meaning(self):
        rows = self.rows("열", "같은 뜻으로 읽는 값", "비워 두면")
        self.assertEqual([row[0] for row in rows], ["기간", "기기", "로그인", "정상·실패", "답변 표시", "내용 일치"])
        for name, meanings, _ in rows:
            seen = []
            for meaning in meanings.split(" / "):
                results = [record({"출처 주소": TARGET if name == "내용 일치" else "", "답변 표시": "" if name == "정상·실패" else "예",
                                   name: word})["groups"] for word in re.findall(r"`([^`]+)`", meaning)]
                with self.subTest(meaning=meaning):
                    self.assertGreater(len(results), 1)
                    self.assertTrue(all(result == results[0] for result in results))
                    self.assertNotIn(results[0], seen)
                    seen.append(results[0])

    def test_dates_and_addresses(self):
        lists = [text.split("\n")[:-1] for kind, text in self.blocks if kind == "text" and measure.NOTICE not in text]
        dates, links = lists
        self.assertEqual(record(*({"일시": date, "질문": date} for date in dates))["warnings"], [])
        post = "https://blog.naver.com/example_herb/220000000001"
        report = record(*({"글 주소": post, "출처 주소": link} for link in links))
        self.assertEqual((report["posts"][0]["before"]["cited"], report["warnings"]), (len(links), []))
        for source, reason in self.rows("출처 칸에 적힌 것", "이유"):
            with self.subTest(source=source):
                (warning,) = record({"글 주소": post, "출처 주소": source.strip("`")})["warnings"]
                self.assertEqual(warning["address"], source.strip("`"))
                words = set(re.findall(r"짧은|인플루언서|글 번호|중간 주소|다른 주소 안|주소 없이", reason))
                self.assertTrue(words and all(word in warning["reason"] for word in words), warning["reason"])

    def test_names_in_the_json_output(self):
        names = {row[0].strip("`"): set(re.findall(r"`(\w+)`", row[1])) for row in self.rows("이름", "내용")}
        self.save(korean(CITED, {**AFTER, "출처 주소": SHORT}, {"기기": ""}))
        report = json.loads(run_cli("기록.csv", "--json"))
        self.assertEqual(set(names), {"posts", "groups", "warnings", "notes"})
        for name in ("posts", "groups", "warnings"):
            with self.subTest(name=name):
                self.assertLessEqual(names[name], set(report[name][0]))
                self.assertEqual(set(report[name][0]) - names[name],
                                 {"posts": {"target_url", "service"}, "warnings": set(),
                                  "groups": {"target_url", "service", "question", "device", "login"}}[name])
        self.assertIn("종료 코드 0, 입력에 고칠 곳이 있으면 2", self.prose)
        # The keys of one period and of one rate, in a record with dates and the match column.
        (post,) = json.loads(run_cli(str(SAMPLE), "--json"))["posts"]
        listed = set(re.findall(r"`(\w+)`", re.search(r"^기간마다 .+$", self.prose, re.M).group()))
        self.assertEqual(listed, {*post["before"], *post["before"]["valid_rate"], "null"})

    def test_links_and_bold_marks(self):
        for path, anchor in re.findall(r"\]\((?!https://)([^)#]+)(?:#([\w-]+))?\)", self.page):
            with self.subTest(path=path, anchor=anchor):
                text = (PAGE.parent / path).read_text(encoding="utf-8")
                self.assertIn(f'name="{anchor}"' if anchor else "", text)
        # GitHub shows the marks when bold text ends with a bracket right before a Korean letter.
        self.assertEqual(re.findall(r"[^\w\s*]\*\*\w", self.page), [])


if __name__ == "__main__":
    unittest.main()
