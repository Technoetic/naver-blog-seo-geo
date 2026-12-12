"""Offline regression tests using only synthetic observations."""
import csv
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import measure

SAMPLE = ROOT / "examples" / "observations.csv"
TARGET = "https://blog.naver.com/example_herb/123"
MOBILE = "https://m.blog.naver.com/Example_Herb/123/?x=1#note"
POSTVIEW = "http://blog.naver.com/PostView.naver?blogId=example_herb&logNo=123"
ROW = dict(target_url=TARGET, period="before", service="서비스", question="질문, 하나",
           device="mobile", login="out", status="ok", shown="1", source_urls=TARGET)


def groups(*changes):
    stream = io.StringIO()
    columns = list(ROW) + [k for k in ("observed_at", "match") if any(k in c for c in changes)]
    writer = csv.DictWriter(stream, fieldnames=columns)
    writer.writeheader()
    for change in changes:
        writer.writerow({**ROW, **change})
    stream.seek(0)
    return measure.ledger(stream)["groups"]


def run_cli(*args):
    with redirect_stdout(io.StringIO()) as output:
        if measure.main(list(args)) != 0:
            raise AssertionError("unexpected CLI failure")
    return output.getvalue()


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

    def test_invalid_cli_fails_cleanly(self):
        for args in [[], ["--attempts", "3"], ["--impressions", "0", "--visits", "1"],
                     ["--impressions", "1", "--visits", "1", "--cited", "0"],
                     ["--csv", str(SAMPLE), "--visits", "0"], ["--csv", str(SAMPLE.parent)]]:
            with self.subTest(args=args), redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as result:
                    measure.main(args)
                self.assertEqual(result.exception.code, 2)
                self.assertNotIn("Traceback", err.getvalue())


class ObservationTests(unittest.TestCase):
    def test_example(self):
        report = json.loads(run_cli("--csv", str(SAMPLE), "--json"))
        self.assertEqual(report["mode"], "csv")
        (pair,) = report["groups"]
        self.assertEqual(pair["before"]["attempts"], 10)
        self.assertEqual(pair["before"]["failures"], 2)
        self.assertEqual(pair["before"]["shown"], 5)
        self.assertEqual(pair["before"]["cited"], 2)
        self.assertEqual(pair["after"]["cited"], 3)
        self.assertEqual(pair["change_pp"], dict(valid=12.5, shown=10))
        self.assertIn("+12.5%p", run_cli("--csv", str(SAMPLE)))

    def test_same_post_links_count_once_per_observation(self):
        links = "|".join((TARGET, MOBILE, POSTVIEW, POSTVIEW.replace(".naver?", ".nhn?")))
        for source in links.split("|"):
            self.assertEqual(measure.post_url(source), TARGET)
        (pair,) = groups({"target_url": MOBILE, "source_urls": links}, {"target_url": POSTVIEW})
        self.assertEqual(pair["target_url"], TARGET)
        self.assertEqual(pair["before"]["cited"], 2)
        self.assertNotIn("post_period", pair["before"])
        self.assertNotIn("match", pair["before"])
        self.assertIsNone(pair["after"])
        self.assertIsNone(pair["change_pp"])

    def test_profiles_other_posts_and_external_links_are_not_citations(self):
        for link in (TARGET + "4", TARGET.rsplit("/", 1)[0], TARGET.replace("example_", "other_"),
                     TARGET.replace(".com/", ".com.example.org/"), "https://example.org/" + TARGET):
            with self.subTest(link=link):
                (pair,) = groups({"source_urls": link})
                self.assertEqual(pair["before"]["cited"], 0)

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

    def test_bad_records(self):
        invalid = [{key: ""} for key in ROW if key != "source_urls"]
        invalid.extend([{"question": "\x1b[2J"}, {"status": "error"}, {"shown": "0"},
                        {"shown": "yes"}, {"login": "yes"},
                        {"period": "later"}, {"device": "all"}, {"match": "maybe"},
                        {"match": "no", "source_urls": ""}, {"target_url": "https://example.org/"},
                        {"source_urls": POSTVIEW + "&logNo=124"}, {"source_urls": TARGET + "|"},
                        {"source_urls": "invalid"}, {"source_urls": "https://x@blog.naver.com/a/1"}])
        for row in invalid:
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "CSV 2행"):
                groups(row)

    def test_header_and_record_width(self):
        header = ",".join(ROW) + "\n"
        for data in ("", header, "period,device\n", header.rstrip() + ",device\n",
                     header.rstrip() + ",extra\n", header + "a,b\n", header + "a," * 10 + "\n"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                measure.ledger(io.StringIO(data))

    def test_periods_use_absolute_time_independent_of_csv_order(self):
        (pair,) = groups({"period": "after", "observed_at": "2026-11-01T01:00:00Z"},
                         {"observed_at": "2026-11-01T09:00:00+09:00"})
        self.assertEqual(pair["before"]["post_period"][0], "2026-11-01T09:00:00+09:00")
        for stamp in ("2026-11-01T00:00Z", "2026-10-31T23:00Z", "2026-11-02T01:00",
                      "2026-11-31T00:00Z", "", "2026-11-02T01:00+08:70"):
            with self.subTest(stamp=stamp), self.assertRaisesRegex(ValueError, "CSV 3행"):
                groups({"observed_at": "2026-11-01T09:00:00+09:00"},
                       {"period": "after", "device": "pc", "observed_at": stamp})

    def test_timestamp_precision_and_each_posts_own_date_window(self):
        pairs = groups({"observed_at": "2026-11-30T09:00:00.8Z"},
                       {"period": "after", "target_url": TARGET + "1",
                        "observed_at": "2026-11-01T09:00:00.88Z"})
        self.assertEqual(len(pairs), 2)
        self.assertEqual(pairs[0]["before"]["post_period"][0], "2026-11-30T09:00:00.800000+00:00")


if __name__ == "__main__":
    unittest.main()
