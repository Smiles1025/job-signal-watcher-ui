import json
import os
import re
import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

import app


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        self.boards = [{"name": "First", "type": "rss", "url": "https://example.com/feed"},
                       {"name": "Second", "type": "rss", "url": "https://example.com/other"}]
        self.config = {"title_pattern": r"\b(Staff|Architect)\b", "boards": self.boards}

    def test_keywords_are_literal_and_sources_are_preserved(self):
        config = app.config_with_preferences(self.config, "Staff, C++", True, True,
                                             self.boards, [True, False])
        self.assertTrue(re.search(config["title_pattern"], "Staff Engineer", re.I))
        self.assertTrue(re.search(config["title_pattern"], "C++ Engineer", re.I))
        self.assertFalse(re.search(config["title_pattern"], "Staffing Engineer", re.I))
        self.assertEqual(config["boards"], [self.boards[0]])
        self.assertEqual(config["ui_disabled_boards"], [self.boards[1]])
        self.assertTrue(config["us_only"])
        self.assertEqual(self.config["boards"], self.boards)

    def test_requires_source_and_keeps_advanced_filter_when_blank(self):
        with self.assertRaisesRegex(ValueError, "at least one job source"):
            app.config_with_preferences(self.config, "", True, True, self.boards, [False, False])
        config = app.config_with_preferences(self.config, "", True, True, self.boards, [True, False])
        self.assertEqual(config["title_pattern"], self.config["title_pattern"])

    def test_all_titles_and_state_preserve_existing_keywords(self):
        config = app.config_with_preferences(self.config, "Nurse", False, True, self.boards,
                                             [True, False], all_titles=True, us_state="TX",
                                             us_city=" Austin ", us_county=" Travis ")
        self.assertTrue(config["all_titles"])
        self.assertEqual(config["us_state"], "TX")
        self.assertEqual((config["us_city"], config["us_county"]), ("Austin", "Travis"))
        self.assertEqual(config["title_pattern"], self.config["title_pattern"])
        with self.assertRaisesRegex(ValueError, "valid U.S. state"):
            app.config_with_preferences(self.config, "", False, True, self.boards,
                                        [True, False], us_state="ZZ")

    def test_job_result_parser_rejects_non_results(self):
        self.assertEqual(app.parse_result("- Acme | Architect | Remote, US | https://example.com\n"),
                         ("Acme", "Architect", "Remote, US", "https://example.com"))
        self.assertIsNone(app.parse_result("1 new match(es); 0 board(s) failed"))
        self.assertIsNone(app.parse_result("- malformed"))

    def test_schedule_time_requires_valid_24_hour_time(self):
        self.assertEqual(app.validate_daily_time("07:30"), "07:30")
        for value in ("7:30", "25:00", "12:60", "noon", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                app.validate_daily_time(value)

    def test_schedule_wont_replace_existing_task_without_confirmation(self):
        self.assertIn("-NoReplace", app.schedule_command("07:30"))
        self.assertNotIn("-NoReplace", app.schedule_command("07:30", replace=True))

    def test_save_config_is_local_and_round_trips(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            default = root / "config.example.json"
            default.write_text(json.dumps(self.config), encoding="utf-8")
            with mock.patch.object(app, "ROOT", root), mock.patch.object(app, "CONFIG", root / "config.json"), \
                    mock.patch.object(app, "DEFAULT_CONFIG", default):
                app.save_config(self.config)
                self.assertEqual(app.load_config(), self.config)
                self.assertEqual(sorted(p.name for p in root.iterdir()), ["config.example.json", "config.json"])

    def test_new_default_sources_are_added_without_reenabling_disabled_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            default = root / "config.example.json"
            config = root / "config.json"
            default.write_text(json.dumps({"boards": self.boards}), encoding="utf-8")
            config.write_text(json.dumps({"boards": [], "ui_disabled_boards": [self.boards[0]],
                                          "ui_keywords": "Nurse"}), encoding="utf-8")
            with mock.patch.object(app, "CONFIG", config), mock.patch.object(app, "DEFAULT_CONFIG", default):
                result = app.load_config()
            self.assertEqual(result["boards"], [self.boards[1]])
            self.assertEqual(result["ui_disabled_boards"], [self.boards[0]])
            self.assertEqual(result["ui_keywords"], "Nurse")

    def test_existing_gmail_recipient_enables_inbox_button_without_overwriting_choice(self):
        config = {}
        app.add_existing_gmail_account(config, {"ALERT_TO": "recipient@gmail.com", "SMTP_USER": "sender@gmail.com"})
        self.assertEqual(config["gmail_account"], "recipient@gmail.com")
        app.add_existing_gmail_account(config, {"ALERT_TO": "another@gmail.com"})
        self.assertEqual(config["gmail_account"], "recipient@gmail.com")
        other = {}
        app.add_existing_gmail_account(other, {"ALERT_TO": "person@example.com"})
        self.assertNotIn("gmail_account", other)

    @mock.patch.dict(os.environ, {}, clear=True)
    def test_gmail_setup_saves_expected_user_settings_without_network(self):
        registry = mock.MagicMock()
        registry.HKEY_CURRENT_USER = 1
        registry.KEY_SET_VALUE = 2
        registry.REG_SZ = 3
        with mock.patch.object(app.sys, "platform", "win32"), mock.patch.dict(sys.modules, {"winreg": registry}):
            app.save_gmail("person@gmail.com", "abcd efgh")
        self.assertEqual(os.environ["SMTP_USER"], "person@gmail.com")
        self.assertEqual(os.environ["SMTP_PASSWORD"], "abcdefgh")
        self.assertEqual(os.environ["ALERT_TO"], "person@gmail.com")
        self.assertEqual(registry.SetValueEx.call_count, 5)


class DesktopSmokeTests(unittest.TestCase):
    def test_preview_runs_without_real_network_or_alerts(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Desktop display unavailable: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            default = directory / "config.example.json"
            default.write_text(json.dumps({
                "title_pattern": r"\b(Staff|Architect)\b", "remote_only": True, "us_only": True,
                "boards": [{"name": "Example", "type": "rss", "url": "https://example.com/feed"}],
            }), encoding="utf-8")
            (directory / "watcher.py").write_text(
                "import sys\n"
                "assert '--dry-run' in sys.argv\n"
                "print('- Acme | Staff Engineer | Remote, United States | https://example.com/job')\n"
                "print('1 new match(es); 0 board(s) failed')\n", encoding="utf-8")
            with mock.patch.object(app, "ROOT", directory), mock.patch.object(app, "CONFIG", directory / "config.json"), \
                    mock.patch.object(app, "DEFAULT_CONFIG", default), mock.patch.object(app, "process_environment",
                                                                                      return_value=dict(os.environ)):
                window = app.JobWatcherApp(root)
                window.all_titles.set(True)
                self.assertEqual(str(window.terms_entry.cget("state")), "disabled")
                window.all_titles.set(False)
                self.assertEqual(str(window.terms_entry.cget("state")), "normal")
                self.assertEqual(window.state_frame.winfo_manager(), "")
                window.remote.set(False)
                root.update_idletasks()
                self.assertEqual(window.state_frame.winfo_manager(), "grid")
                window.state.set("Texas")
                window.city.set("Austin")
                window.county.set("Travis")
                self.assertEqual(window.selected_state(), "TX")
                window.us_only.set(False)
                self.assertEqual(window.state_frame.winfo_manager(), "")
                window.us_only.set(True)
                window.remote.set(True)
                window.start_search(True)
                deadline = time.monotonic() + 10
                while window.process is not None and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.02)
                self.assertIsNone(window.process)
                self.assertEqual(len(window.table.get_children()), 1)
                self.assertIn("No alerts were sent", window.status.get())
                self.assertFalse((directory / "seen.json").exists())
                (directory / "matches.md").write_text(
                    "\n## Earlier\n\n- Acme | Staff Engineer | Remote, United States | https://example.com/1\n"
                    "- Other | Architect | Remote, France | https://example.com/2\n", encoding="utf-8")
                window.show_saved()
                self.assertEqual(len(window.table.get_children()), 1)
                self.assertIn("1 saved", window.status.get())
                (directory / "matches.md").write_text(
                    "- One | Nurse | Austin, Travis County, TX | https://example.com/1\n"
                    "- Two | Nurse | New York, NY | https://example.com/2\n"
                    "- Three | Nurse | Perth, WA | https://example.com/3\n"
                    "- Four | Nurse | Austin, TX | https://example.com/4\n", encoding="utf-8")
                window.remote.set(False)
                window.show_saved()
                self.assertEqual(len(window.table.get_children()), 1)
                self.assertEqual(window.table.item(window.table.get_children()[0])["values"][0], "One")
                self.assertTrue(window.save_preferences())
                saved = json.loads((directory / "config.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["us_state"], "TX")
                self.assertEqual((saved["us_city"], saved["us_county"]), ("Austin", "Travis"))


if __name__ == "__main__":
    unittest.main()
