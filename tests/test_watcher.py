import contextlib
import io
import json
import logging
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import watcher

CONFIG = {
    "title_pattern": r"\b(Principal|Staff|Architect)\b",
    "location_pattern": "remote",
    "boards": [{"name": "Acme", "type": "greenhouse", "token": "acme"}],
}


def greenhouse(*jobs):
    payload = {"jobs": [{"id": i, "title": t, "absolute_url": f"https://x/{i}", "location": {"name": loc}}
                        for i, t, loc in jobs]}
    return lambda url, body=None: json.dumps(payload).encode()


class WatcherTests(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        patcher = mock.patch.object(watcher, "toast")
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_quietly(self, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return watcher.run(CONFIG, self.dir, **kwargs)

    def test_filters_on_whole_words_and_location(self):
        fetch = greenhouse((1, "Principal Engineer", "Remote - US"), (2, "Staffing Lead", "Remote"),
                           (3, "Staff Engineer", "Austin, TX"), (4, "Data Architect", ""))
        found, _ = watcher.collect(CONFIG, set(), fetch)
        self.assertEqual([p["id"] for p in found], ["1", "4"])

    def test_each_location_is_judged_separately(self):
        config = {**CONFIG, "exclude_location_pattern": "Canada|Toronto"}

        def check(location):
            return watcher.location_matches({"title": "Architect", "location": location}, config)

        self.assertFalse(check("Austin, TX - Hybrid; Toronto - Remote"))
        self.assertTrue(check("Toronto - Remote; Atlanta, GA - Remote"))

    def test_workday_detail_reveals_hidden_locations(self):
        config = {**CONFIG, "exclude_location_pattern": "New Zealand",
                  "boards": [{"name": "W", "type": "workday", "tenant": "t", "host": "wd5", "site": "s"}]}
        details = {"/job/nz": ("New Zealand, Auckland", "Flex"), "/job/us": ("USA, CA, Pleasanton", "Remote")}

        def fetch(url, body=None):
            if body:
                return json.dumps({"jobPostings": [
                    {"title": "Architect", "externalPath": path, "locationsText": "2 Locations"}
                    for path in details]}).encode()
            location, remote_type = details[url[url.index("/job/"):]]
            return json.dumps({"jobPostingInfo": {"location": location, "remoteType": remote_type}}).encode()

        found, _ = watcher.collect(config, set(), fetch)
        self.assertEqual([p["location"] for p in found], ["USA, CA, Pleasanton (remote)"])

    def test_alerts_once(self):
        alerts = []
        fetch = greenhouse((1, "Principal Engineer", "Remote"))
        for _ in range(2):
            self.run_quietly(fetch=fetch, notifier=lambda found, _: alerts.append(found))
        self.assertEqual(len(alerts), 1)

    def test_failed_alert_is_retried(self):
        fetch = greenhouse((1, "Principal Engineer", "Remote"))

        def broken(found, directory):
            raise OSError("smtp down")

        with self.assertRaises(OSError):
            self.run_quietly(fetch=fetch, notifier=broken)
        self.assertFalse((self.dir / "seen.json").exists())

    def test_dry_run_saves_nothing(self):
        self.run_quietly(fetch=greenhouse((1, "Principal Engineer", "Remote")), dry_run=True)
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_run_passes_gmail_account_to_notification(self):
        config = {**CONFIG, "gmail_account": "person@example.com"}
        with mock.patch.object(watcher, "notify") as notifier, contextlib.redirect_stdout(io.StringIO()):
            watcher.run(config, self.dir, fetch=greenhouse((1, "Principal Engineer", "Remote")))
        self.assertEqual(notifier.call_args.kwargs["gmail_account"], "person@example.com")

    @mock.patch.dict("os.environ", {"SMTP_HOST": "smtp.example.com"}, clear=True)
    @mock.patch.object(watcher, "send_email")
    def test_fresh_configuration_does_not_send_using_inherited_email(self, send_email):
        config = {**CONFIG, "email_enabled": False}
        with contextlib.redirect_stdout(io.StringIO()):
            watcher.run(config, self.dir, fetch=greenhouse((1, "Principal Engineer", "Remote")))
        send_email.assert_not_called()
        self.assertTrue((self.dir / "seen.json").exists())

    def test_one_broken_board_does_not_block_others(self):
        config = {**CONFIG, "boards": [{"name": "Bad", "type": "lever", "token": "bad"}, *CONFIG["boards"]]}
        good = greenhouse((1, "Principal Engineer", "Remote"))

        def fetch(url, body=None):
            if "lever" in url:
                raise OSError("404")
            return good(url)

        found, failed = watcher.collect(config, set(), fetch)
        self.assertEqual((len(found), failed), (1, ["Bad"]))

    def test_workday_paginates_and_handles_hidden_locations(self):
        def fetch(url, body=None):
            count = 20 if body["offset"] == 0 else 1
            return json.dumps({"jobPostings": [
                {"title": "Architect", "externalPath": f"/job/{body['offset'] + i}",
                 "locationsText": "3 Locations"} for i in range(count)]}).encode()

        board = {"tenant": "t", "host": "wd5", "site": "s"}
        jobs = watcher.fetch_workday(board, fetch)
        self.assertEqual(len(jobs), 21)
        self.assertEqual(jobs[0]["location"], "")

    def test_parses_rss_and_atom(self):
        rss = b"<rss><channel><item><title>A</title><link>https://a</link></item></channel></rss>"
        atom = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>2</id><title>B</title>'
                b'<link href="https://b"/></entry></feed>')
        for feed, expected in ((rss, ("A", "https://a")), (atom, ("B", "https://b"))):
            [result] = watcher.fetch_rss({"url": "u"}, lambda url, body=None: feed)
            self.assertEqual((result["title"], result["url"]), expected)

    def test_feed_locations_and_link_variants(self):
        rss = (b'<rss xmlns:j="urn:jobs"><channel>'
               b'<item><title>A</title><link>/a</link><j:location>Austin, TX</j:location>'
               b'<region>Remote</region></item>'
               b'<item><title>B</title><guid> g </guid></item>'
               b'<item><link>/untitled</link></item></channel></rss>')
        board = {"url": "https://x/feed"}
        first, second = watcher.fetch_rss(board, lambda url, body=None: rss)
        self.assertEqual((first["url"], first["location"]), ("https://x/a", "Austin, TX; Remote"))
        self.assertEqual((second["id"], second["url"], second["location"]), ("g", "", ""))

        atom = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>C</title>'
                b'<link rel="self" href="https://x/self"/><link rel="alternate" href="https://x/c"/>'
                b'</entry></feed>')
        rdf = (b'<r:RDF xmlns:r="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/">'
               b'<item><title>D</title><link>https://x/d</link></item></r:RDF>')
        for feed, url in ((atom, "https://x/c"), (rdf, "https://x/d")):
            [result] = watcher.fetch_rss({"url": "https://x/feed"}, lambda u, body=None: feed)
            self.assertEqual(result["url"], url)

    def test_remote_only_requires_evidence(self):
        rules = {"remote_only": True, "exclude_location_pattern": "Canada"}
        cases = [
            ("Architect", "Remote (United States)", True),
            ("Architect", "Austin, TX; Work from Home", True),
            ("Architect (Remote)", "", True),
            ("Architect (Remote - Canada)", "", False),
            ("Architect (Remote)", "Remote - Canada", False),
            ("Architect", "Austin, TX", False),
            ("Architect", "", False),
            ("Remote Sensing Architect", "Austin, TX", False),
            ("Architect", "Austin, TX (not remote)", False),
            ("Architect", "Non-Remote", False),
        ]
        for title, location, expected in cases:
            with self.subTest(title=title, location=location):
                posting = {"title": title, "location": location}
                self.assertEqual(watcher.location_matches(posting, rules), expected)

    def test_rss_locations_and_per_board_overrides(self):
        feed = (b'<rss xmlns:j="urn:j"><channel>'
                b'<item><guid>1</guid><title>Architect</title><j:location>USA, Canada</j:location>'
                b'<j:company>Acme</j:company></item>'
                b'<item><guid>2</guid><title>Architect</title><region>EMEA Only</region></item>'
                b'</channel></rss>')
        board = {"name": "Feed", "type": "rss", "url": "u", "all_remote": True,
                 "location_pattern": "USA", "exclude_location_pattern": ""}
        config = {**CONFIG, "remote_only": True, "exclude_location_pattern": "Canada", "boards": [board]}
        found, _ = watcher.collect(config, set(), lambda url, body=None: feed)
        self.assertEqual([(p["company"], p["location"]) for p in found], [("Acme", "USA, Canada")])

    def test_us_only_requires_unambiguous_country_location(self):
        cases = {
            "Remote, United States": True,
            "USA Only": True,
            "Remote - US (remote)": True,
            "U.S.": True,
            "United States; Remote - USA": True,
            "Remote": False,
            "": False,
            "Anywhere in the World": False,
            "North America": False,
            "Austin, TX": False,
            "USA, CA, Pleasanton": False,
            "Remote, France": False,
            "Remote, United States; Remote, Canada": False,
            "United States, Canada": False,
            "United States except US residents": False,
        }
        for location, expected in cases.items():
            with self.subTest(location=location):
                self.assertEqual(watcher.is_us_location(location), expected)

    def test_us_only_cannot_be_overridden_by_board(self):
        config = {**CONFIG, "us_only": True, "boards": [{**CONFIG["boards"][0], "us_only": False}]}
        fetch = greenhouse((1, "Staff Engineer", "Remote, United States"),
                           (2, "Staff Engineer", "Remote, France"),
                           (3, "Staff Engineer", "Remote"))
        found, failed = watcher.collect(config, set(), fetch)
        self.assertEqual([posting["id"] for posting in found], ["1"])
        self.assertEqual(failed, [])

    def test_us_state_filter_matches_only_unambiguous_locations(self):
        cases = [
            ("Austin, TX", "TX", True),
            ("Austin, TX - Hybrid", "TX", True),
            ("New York, NY", "NY", True),
            ("California, United States", "CA", True),
            ("San Francisco, CA, USA", "CA", True),
            ("USA, CA, Pleasanton", "CA", True),
            ("USA, CA, Canada", "CA", False),
            ("Toronto, CA", "CA", False),
            ("Perth, WA", "WA", False),
            ("Seattle, WA, USA", "WA", True),
            ("Macau, MO", "MO", False),
            ("Atlanta, Georgia", "GA", False),
            ("Atlanta, Georgia, USA", "GA", True),
            ("Austin, TX; New York, NY", "TX", True),
            ("Austin, TX; Toronto, Canada", "TX", False),
            ("Remote, United States", "TX", False),
            ("Remote, United States", "", True),
            ("Austin, TX", "NY", False),
            ("Worldwide", "", False),
        ]
        for location, state, expected in cases:
            with self.subTest(location=location, state=state):
                self.assertEqual(watcher.is_us_location(location, state), expected)
        with self.assertRaises(ValueError):
            watcher.is_us_location("Austin, TX", "ZZ")

    def test_all_titles_and_state_are_enforced_during_collection(self):
        config = {**CONFIG, "all_titles": True, "remote_only": False, "us_only": True, "us_state": "TX",
                  "location_pattern": "", "exclude_title_pattern": "Intern",
                  "boards": [{**CONFIG["boards"][0], "us_state": "NY"}]}
        fetch = greenhouse((1, "Nurse", "Austin, TX"), (2, "Intern", "Dallas, TX"),
                           (3, "Architect", "New York, NY"), (4, "Engineer", "Toronto, Canada"))
        found, failed = watcher.collect(config, set(), fetch)
        self.assertEqual([posting["id"] for posting in found], ["1", "2"])
        self.assertEqual(failed, [])

    def test_city_and_county_must_match_the_same_us_location(self):
        cases = [
            ("Austin, Travis County, TX", "TX", "austin", "Travis", True),
            ("USA, TX, Austin, Travis County", "TX", "Austin", "travis county", True),
            ("Travis County, TX", "TX", "", "Travis", True),
            ("Austin, TX", "TX", "Austin", "Travis", False),
            ("Austin, Travis County, TX", "TX", "Aus", "", False),
            ("Austin, Travis County, TX", "NY", "Austin", "Travis", False),
            ("Austin, TX", None, "Austin", "", True),
            ("New Orleans, Orleans Parish, LA, USA", "LA", "New Orleans", "Orleans Parish", True),
            ("Anchorage Municipality, AK", "AK", "", "Anchorage Municipality", True),
            ("Washington, DC", "DC", "Washington", "District of Columbia", True),
            ("Baltimore city, MD, USA", "MD", "Baltimore", "Baltimore city", True),
            ("Oklahoma City, OK", "OK", "Oklahoma City", "", True),
            ("New York City, NY", "NY", "New York", "", True),
            ("Austin, TX; Dallas, Travis County, TX", "TX", "Austin", "Travis", False),
            ("Austin, Travis County, TX; Toronto, Canada", "TX", "Austin", "Travis", False),
            ("United States", "", "Austin", "", False),
            ("Austin, Texas, Canada, USA", "TX", "Austin", "", False),
        ]
        for location, state, city, county, expected in cases:
            with self.subTest(location=location, city=city, county=county):
                self.assertEqual(watcher.is_us_location(location, state, city, county), expected)

    def test_collection_applies_local_filters_and_ignores_board_overrides(self):
        config = {**CONFIG, "all_titles": True, "remote_only": False, "us_only": True, "us_state": "TX",
                  "us_city": "Austin", "us_county": "Travis", "location_pattern": "",
                  "boards": [{**CONFIG["boards"][0], "us_city": "Dallas", "us_county": ""}]}
        fetch = greenhouse((1, "Nurse", "Austin, Travis County, TX"),
                           (2, "Nurse", "Austin, TX"),
                           (3, "Nurse", "Dallas, Travis County, TX"))
        found, failed = watcher.collect(config, set(), fetch)
        self.assertEqual([posting["id"] for posting in found], ["1"])
        self.assertEqual(failed, [])
        config["exclude_location_pattern"] = "Austin"
        found, _ = watcher.collect(config, set(), greenhouse(
            (4, "Nurse", "Austin, Travis County, TX; Dallas, TX")))
        self.assertEqual(found, [])
        config["remote_only"] = True
        self.assertEqual(watcher.us_location_filters(config), {"state": None, "city": "", "county": ""})

    def test_all_titles_searches_workday_without_fixed_terms(self):
        config = {**CONFIG, "all_titles": True, "boards": [{
            "name": "W", "type": "workday", "tenant": "t", "host": "wd5", "site": "s",
            "searches": ["architect", "migration"]}]}
        queries = []

        def fetch(url, body=None):
            queries.append(body["searchText"])
            return b'{"jobPostings":[]}'

        self.assertEqual(watcher.collect(config, set(), fetch), ([], []))
        self.assertEqual(queries, [""])

    @mock.patch.dict("os.environ", {"SMTP_HOST": "smtp.example.com", "SMTP_USER": "sender@example.com",
                                   "SMTP_PASSWORD": "test", "ALERT_TO": "recipient@example.com"}, clear=True)
    @mock.patch.object(watcher.smtplib, "SMTP")
    def test_email_rechecks_us_locations(self, smtp):
        postings = [
            {"company": "A", "title": "Architect", "location": "USA Only", "url": "https://x/1"},
            {"company": "B", "title": "Architect", "location": "United States, Canada", "url": "https://x/2"},
            {"company": "C", "title": "Architect", "location": "", "url": "https://x/3"},
        ]
        watcher.send_email(postings, us_only=True)
        message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
        self.assertEqual(message["Subject"], "1 new job match(es)")
        self.assertIn("https://x/1", message.get_content())
        self.assertNotIn("https://x/2", message.get_content())
        self.assertNotIn("https://x/3", message.get_content())

        smtp.reset_mock()
        watcher.send_email(postings[1:], us_only=True)
        smtp.assert_not_called()

    @mock.patch.dict("os.environ", {"SMTP_HOST": "smtp.example.com"}, clear=True)
    @mock.patch.object(watcher, "send_email")
    def test_notify_passes_us_only_to_email(self, send_email):
        postings = [{"company": "A", "title": "Architect", "location": "United States", "url": "https://x/1"}]
        watcher.notify(postings, self.dir, us_only=True)
        send_email.assert_called_once_with(postings, us_only=True, state=None, city="", county="")

    @mock.patch.dict("os.environ", {"SMTP_HOST": "smtp.example.com", "SMTP_USER": "sender@example.com",
                                   "SMTP_PASSWORD": "test", "ALERT_TO": "recipient@example.com"}, clear=True)
    @mock.patch.object(watcher.smtplib, "SMTP")
    def test_email_rechecks_selected_state(self, smtp):
        postings = [
            {"company": "A", "title": "Nurse", "location": "Austin, TX", "url": "https://x/1"},
            {"company": "B", "title": "Nurse", "location": "New York, NY", "url": "https://x/2"},
            {"company": "C", "title": "Nurse", "location": "Toronto, CA", "url": "https://x/3"},
        ]
        watcher.send_email(postings, us_only=True, state="TX")
        message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
        self.assertEqual(message["Subject"], "1 new job match(es)")
        self.assertIn("https://x/1", message.get_content())
        self.assertNotIn("https://x/2", message.get_content())
        self.assertNotIn("https://x/3", message.get_content())

    @mock.patch.dict("os.environ", {"SMTP_HOST": "smtp.example.com", "SMTP_USER": "sender@example.com",
                                   "SMTP_PASSWORD": "test", "ALERT_TO": "recipient@example.com"}, clear=True)
    @mock.patch.object(watcher.smtplib, "SMTP")
    def test_email_rechecks_city_and_county(self, smtp):
        postings = [
            {"company": "A", "title": "Nurse", "location": "Austin, Travis County, TX", "url": "https://x/1"},
            {"company": "B", "title": "Nurse", "location": "Austin, TX", "url": "https://x/2"},
            {"company": "C", "title": "Nurse", "location": "Dallas, Travis County, TX", "url": "https://x/3"},
        ]
        watcher.send_email(postings, us_only=True, state="TX", city="Austin", county="Travis")
        message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
        self.assertEqual(message["Subject"], "1 new job match(es)")
        self.assertIn("https://x/1", message.get_content())
        self.assertNotIn("https://x/2", message.get_content())
        self.assertNotIn("https://x/3", message.get_content())
        smtp.reset_mock()
        watcher.send_email(postings[1:], us_only=True, state="TX", city="Austin", county="Travis")
        smtp.assert_not_called()


class ToastTests(unittest.TestCase):
    def setUp(self):
        self.platform = mock.patch.object(watcher.sys, "platform", "win32")
        self.platform.start()
        self.addCleanup(self.platform.stop)
        self.no_window = mock.patch.object(watcher.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True)
        self.no_window.start()
        self.addCleanup(self.no_window.stop)

    @mock.patch.object(watcher.subprocess, "run")
    def test_loudtoast_receives_text_without_command_interpolation(self, run):
        watcher.toast("Title ' &", "Body $()")
        run.assert_called_once()
        args, kwargs = run.call_args
        self.assertIn("BreakThrough = 'Auto'", args[0][-1])
        self.assertEqual(kwargs["env"]["TOAST_TITLE"], "Title ' &")
        self.assertEqual(kwargs["env"]["TOAST_BODY"], "Body $()")
        self.assertEqual(kwargs["env"]["TOAST_GMAIL_URL"], "")
        self.assertTrue(kwargs["check"])

    @mock.patch.object(watcher.subprocess, "run")
    def test_gmail_button_targets_configured_account(self, run):
        watcher.toast("Title", "Body", "person+alerts@example.com")
        args, kwargs = run.call_args
        self.assertEqual(kwargs["env"]["TOAST_GMAIL_URL"],
                         "https://mail.google.com/mail/?authuser=person%2Balerts%40example.com#inbox")
        self.assertIn("New-ToastButton", args[0][-1])
        self.assertIn("-ActivationType Protocol", args[0][-1])

    @mock.patch.object(watcher.subprocess, "run")
    def test_missing_loudtoast_falls_back(self, run):
        run.side_effect = [subprocess.CalledProcessError(3, "powershell"), None]
        with self.assertLogs("watcher", level="WARNING") as logs:
            watcher.toast("Title", "Body")
        self.assertIn("not installed", logs.output[0])
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0][-1], watcher.TOAST_SCRIPT)

    @mock.patch.object(watcher.subprocess, "run")
    def test_loudtoast_error_is_logged_without_fallback(self, run):
        run.side_effect = subprocess.CalledProcessError(1, "powershell", stderr=b"module failed")
        with self.assertLogs("watcher", level="WARNING") as logs:
            watcher.toast("Title", "Body")
        self.assertIn("module failed", logs.output[0])
        run.assert_called_once()

    @mock.patch.object(watcher.subprocess, "run")
    def test_non_windows_does_not_run_powershell(self, run):
        with mock.patch.object(watcher.sys, "platform", "linux"):
            watcher.toast("Title", "Body")
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
